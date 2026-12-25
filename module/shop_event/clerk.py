from itertools import groupby

import cv2

from module.base.button import ButtonGrid
from module.base.decorator import cached_property
from module.base.timer import Timer
from module.base.utils import color_mask, crop
from module.combat.assets import GET_SHIP, GET_ITEMS_1, GET_ITEMS_3
from module.logger import logger
from module.map_detection.utils import Points
from module.shop.assets import AMOUNT_PLUS, AMOUNT_MINUS, AMOUNT_MAX, SHOP_BUY_CONFIRM_AMOUNT, SHOP_BUY_CONFIRM, \
    SHOP_CLICK_SAFE_AREA
from module.shop.clerk import OCR_SHOP_AMOUNT
from module.shop_event.assets import *
from module.shop_event.item import ITEM_SHAPE, EventShopItemGrid, DELTA_PRICE_BACKGROUND, DELTA_ITEM, \
    PRICE_BACKGROUND_COLOR, PRICE_BACKGROUND_SIMILARITY
from module.shop_event.ui import EVENT_SHOP_CATCHUP_SCROLL, EventShopUI
from module.ui_white.assets import BACK_ARROW_WHITE

DETECT_AREA = (221, 194, 1049, 632)
SHOP_COLUMNS = 5
SHOP_COLUMN_SPACING = 169


class ItemNotFoundError(Exception):
    pass


class EventShopClerk(EventShopUI):
    shop_template_folder = './assets/shop/event'

    @property
    def shop_grid(self):
        mask = color_mask(self.device.image, PRICE_BACKGROUND_COLOR, threshold=255 - PRICE_BACKGROUND_SIMILARITY)
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3))
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel, iterations=8)
        mask = crop(mask,
                    (DETECT_AREA[0], DETECT_AREA[1] + DELTA_PRICE_BACKGROUND[1], DETECT_AREA[2], DETECT_AREA[3]),
                    copy=False)
        buttons = TEMPLATE_COST_PRICE_BACKGROUND.match_multi(mask, similarity=0.6)
        points = Points([(0., p.area[1]) for p in buttons]).group(threshold=5)

        row = len(points)
        if row == 2:
            y = min(points[0][1], points[1][1]) + DETECT_AREA[1]
            delta_y = abs(points[0][1] - points[1][1])
        elif row == 1:
            y = points[0][1] + DETECT_AREA[1]
            delta_y = 215
        else:
            logger.warning(f"Unexpected number of rows: {row}, assuming scroll at top.")
            y = 1 + DETECT_AREA[1]  # Start position is 1 pixel lower than detect area
            delta_y = 215

        return ButtonGrid(
            origin=(DETECT_AREA[0] + DELTA_ITEM[0], y + DELTA_ITEM[1]),
            delta=(SHOP_COLUMN_SPACING, delta_y),
            button_shape=ITEM_SHAPE,
            grid_shape=(SHOP_COLUMNS, row),
            name="EVENT_SHOP_GRID",
        )

    @cached_property
    def shop_event_items(self):
        shop_event_items = EventShopItemGrid(grids=None, templates={})
        shop_event_items.load_template_folder(self.shop_template_folder)
        return shop_event_items

    def shop_get_items(self, y=None, column=None):
        """Read a full page or only the target slot at checkout."""
        self.ensure_no_info_bar()
        shop_items = self.shop_event_items
        for attempt in range(3):
            grid = self.shop_grid
            shop_items.grids = grid
            button = None
            if y is not None:
                buttons = grid.buttons[column::SHOP_COLUMNS]
                button = min(buttons, key=lambda b: abs(b.area[1] - y), default=None)
                if not button or abs(button.area[1] - y) >= 100:
                    raise ItemNotFoundError(f'Cannot locate event shop row at y={y}')
            elif self.config.SHOP_EXTRACT_TEMPLATE:
                shop_items.extract_template(self.device.image, self.shop_template_folder)

            items = shop_items.predict(self.device.image, has_urpt=self.event_shop_has_urpt, button=button)
            # The cached grid only needs its templates between scans.
            shop_items.items = []
            if items and all(item.total_count and item.price for item in items):
                return items
            if attempt < 2:
                logger.warning('Unreadable event shop price or counter, retrying')
                self.device.screenshot()
        raise ItemNotFoundError('Failed to read event shop items')

    @staticmethod
    def _same_row(previous, row):
        if len(previous) != len(row):
            return False
        for left, right in zip(previous, row):
            if (left.price, left.count, left.total_count) != (right.price, right.count, right.total_count):
                return False
            # Sold-out and locked overlays can change while scrolling.
            if left.is_locked_meta != right.is_locked_meta:
                return False
            if left.count and not left.is_locked_meta and not left.same_icon(right):
                return False
        return True

    def shop_scan_pages(self):
        self.device.click_record_clear()
        logger.hr('Event Shop Scan', level=2)
        scroll = self.event_shop_scroll
        scroll.set_top(main=self)
        pos = 0.
        while 1:
            items = self.shop_get_items()
            price_y = items[-1].button[1] - DELTA_ITEM[1] + DELTA_PRICE_BACKGROUND[1]
            yield pos, items
            if not 0 < scroll.length < scroll.total or pos >= 1 - scroll.edge_threshold:
                logger.info('Event shop reached bottom')
                return

            distance = price_y - DETECT_AREA[1] - TEMPLATE_COST_PRICE_BACKGROUND.image.shape[0]
            scroll.next_page(main=self, page=distance / (DETECT_AREA[3] - DETECT_AREA[1]))
            current = float(scroll.cal_position(main=self))
            if current <= pos:
                raise ItemNotFoundError('Event shop scroll did not advance')
            pos = current

    def scan_all(self):
        """
        Returns:
            list[tuple]: Each section holds (goods, rows). Each row is (scroll position, screen y).
        """
        catchup = self.event_shop_scroll is EVENT_SHOP_CATCHUP_SCROLL
        sections = []
        previous = []
        for position, items in self.shop_scan_pages():
            page_rows = groupby(items, key=lambda item: item.button[1])
            for y, group in page_rows:
                row = list(group)
                if row[0] is items[0] and self._same_row(previous, row):
                    continue
                # The catch-up offers occupy the first row above the regular section.
                if not sections or (catchup and len(sections) == 1):
                    sections.append(([], []))
                goods, rows = sections[-1]
                last_x = DETECT_AREA[0] + DELTA_ITEM[0] + (len(row) - 1) * SHOP_COLUMN_SPACING
                if row[-1].button[0] != last_x or len(goods) % SHOP_COLUMNS:
                    raise ItemNotFoundError('Missing slot in event shop row')
                rows.append((position, y))
                goods.extend(row)
                logger.info(f'Shop row {position:.3f} y={y}: {[str(item) for item in row]}')
                previous = row
            for item in items:
                item.release_scan()
        return sections

    def shop_buy_execute(self, item, row, column):
        position, y = row
        self.event_shop_scroll.set(position, main=self)
        actual = self.shop_get_items(y, column)[0]
        if not item.matches(actual):
            raise ItemNotFoundError(f'Expected {item} at {row}, column {column}, got {actual}')
        self.shop_buy_confirm(actual, amount=item.buy_amount)

    def shop_buy_confirm(self, item, amount):
        timer = Timer(1, count=2)
        if self.shop_obstruct_handle():
            timer.start()
        executed = False
        amount_handled = False
        for _ in self.loop():
            if self.appear(AMOUNT_MAX, offset=(20, 20)):
                button = SHOP_BUY_CONFIRM_AMOUNT
            elif self.appear(SHOP_BUY_CONFIRM, offset=(20, 40)):
                button = SHOP_BUY_CONFIRM
            elif self.appear(SHOP_EVENT_BUY_CONFIRM, offset=(20, 40)):
                button = SHOP_EVENT_BUY_CONFIRM
            else:
                button = None

            if button:
                # The EN purchase dialog also matches the generic confirmation popup.
                if executed:
                    continue
                if button == SHOP_BUY_CONFIRM_AMOUNT and not amount_handled:
                    self.device.click(AMOUNT_MAX)
                    if amount is not None:
                        self.ui_ensure_index(amount, letter=OCR_SHOP_AMOUNT, prev_button=AMOUNT_MINUS,
                                             next_button=AMOUNT_PLUS, skip_first_screenshot=False)
                    amount_handled = True
                else:
                    self.device.click(button)
                    executed = True
                timer.reset()
                continue
            if self.handle_popup_confirm('meta_buy_confirm'):
                timer.reset()
            elif self.appear(BACK_ARROW_WHITE, offset=(20, 20)):
                if not timer.reached():
                    continue
                if not executed:
                    self.device.click(item)
                    timer.reset()
                elif not self.info_bar_count():
                    return
            elif timer.reached():
                if self.shop_obstruct_handle():
                    timer.reset()
                elif executed and item.name == 'ShipUR':
                    # Skip the optional ship acquisition animation.
                    self.device.click(SHOP_CLICK_SAFE_AREA)
                    timer.reset()

    def shop_obstruct_handle(self):
        if self.handle_info_bar():
            return True
        if self.handle_get_meowfficer():
            return True
        for button in (GET_SHIP, GET_ITEMS_1, GET_ITEMS_3):
            if self.appear(button, offset=(20, 20)):
                logger.info(f'Shop obstruct: {button} -> {SHOP_CLICK_SAFE_AREA}')
                self.device.click(SHOP_CLICK_SAFE_AREA)
                return True
        return False
