import re
from datetime import datetime, timedelta

import numpy as np

import module.config.server as server
from module.base.button import ButtonGrid
from module.base.decorator import cached_property
from module.base.timer import Timer
from module.base.utils import color_similarity_2d, crop
from module.config.utils import server_time_offset
from module.exception import GameStuckError
from module.logger import logger
from module.meowfficer.assets import MEOWFFICER_CONFIRM, MEOWFFICER_GET_CHECK, MEOWFFICER_TRAIN_CLICK_SAFE_AREA
from module.meowfficer.collect import SWITCH_LOCK
from module.ocr.ocr import Digit, Ocr
from module.shop.assets import NAV_EVENT, NAV_GENERAL, SHOP_OCR_BALANCE, SHOP_OCR_OIL, SHOP_OCR_OIL_CHECK
from module.shop.shop_medal import ShopScroll
from module.shop.ui import ShopUI
from module.shop_event.assets import *
from module.ui.navbar import Navbar


class EventShopScroll(ShopScroll):
    # The last price can still be off screen at 95% in long shops.
    edge_threshold = 0.02

    def match_color(self, main):
        mask = super().match_color(main)
        rows = np.flatnonzero(mask)
        if not rows.size:
            return mask

        # The painting can hide up to 15 rows of the thumb and leave isolated dots.
        groups = np.split(rows, np.flatnonzero(np.diff(rows) > 17) + 1)
        thumb = max(groups, key=np.ptp)
        mask[:] = False
        mask[thumb[0]:thumb[-1] + 1] = True
        self.length = thumb[-1] - thumb[0] + 1
        return mask

    def set(self, position, main, **kwargs):
        if min(position, 1 - position) <= self.edge_threshold:
            position = round(position)
            self.drag_threshold = self.edge_threshold
        else:
            # Device.swipe drops corrections shorter than 10 px.
            self.drag_threshold = 10 / max(self.total - self.length, 10)
        return super().set(position, main=main, **kwargs)

    def position_to_screen(self, position, random_range=(-0.01, 0.01)):
        # Keep short drags precise, but allow overshoot at the ends.
        if random_range[0] < 0 < random_range[1]:
            random_range = (-0.01, 0.01)
        return super().position_to_screen(position, random_range)


EVENT_SHOP_SCROLL = EventShopScroll(
    EVENT_SHOP_SCROLL_AREA,
    color=(44, 48, 56),
    name="EVENT_SHOP_SCROLL"
)


class CatchupShopScroll(EventShopScroll):
    def match_color(self, main):
        # Only the left edge of the scrollbar stays clear of the painting.
        x, top, _, bottom = self.area
        panel, edge = main.device.image[top:bottom, x - 1:x + 1].mean(axis=2).T
        mask = edge < panel * 0.5 + 55
        self.length = np.count_nonzero(mask)
        return mask


EVENT_SHOP_CATCHUP_SCROLL = CatchupShopScroll(
    (1081, 201, 1082, 623),
    color=EVENT_SHOP_SCROLL.color,
    name="EVENT_SHOP_CATCHUP_SCROLL"
)


if server.server == 'tw':
    EVENT_SHOP_DEADLINE_COLOR = (102, 204, 255)
else:
    EVENT_SHOP_DEADLINE_COLOR = (96, 162, 62)
OCR_EVENT_SHOP_DEADLINE = Ocr(SHOP_EVENT_DEADLINE, lang='cnocr', letter=EVENT_SHOP_DEADLINE_COLOR,
                              alphabet='0123456789.:~-', name="OCR_EVENT_SHOP_DEADLINE")

EVENT_SHOP_BALANCE_COLOR = (98, 112, 123)
OCR_EVENT_SHOP_PT = Digit(SHOP_OCR_BALANCE, letter=EVENT_SHOP_BALANCE_COLOR, name='OCR_EVENT_SHOP_PT')
OCR_EVENT_SHOP_URPT = Digit(SHOP_OCR_BALANCE_SECOND, letter=EVENT_SHOP_BALANCE_COLOR, name='OCR_EVENT_SHOP_URPT')


class EventShopUI(ShopUI):
    @property
    def event_shop_scroll(self):
        if server.server == 'tw' and EVENT_SHOP_CATCHUP_SCROLL.appear(main=self):
            return EVENT_SHOP_CATCHUP_SCROLL
        return EVENT_SHOP_SCROLL

    @cached_property
    def is_npc_shop(self):
        return self.ui_process_check_button([SHOP_EVENT_20261216], offset=(10, 10))

    @cached_property
    def event_shop_tab_count_and_navbar(self):
        gap_x = 33
        area = (206, 92, 1092, 134)
        for _ in self.loop(timeout=3):
            image = crop(self.device.image, area)
            tab = color_similarity_2d(image, color=(232, 238, 240))
            width = np.count_nonzero(np.mean(tab > 221, axis=0) > 0.5)
            if width:
                break
        else:
            logger.error('No active event shop tab found')
            return 0, None
        count = (area[2] - area[0] + gap_x) // (width + gap_x)
        logger.info(f"Event shop tab count: {count}")
        delta_x = (area[2] - area[0] + gap_x) // count - gap_x
        grid = ButtonGrid((206, 92), (delta_x + gap_x, 44),
                          (delta_x, 44), (count, 1),
                          "EVENT_SHOP_TAB_GRID")
        navbar = Navbar(grids=grid,
                        active_color=(232, 238, 240), inactive_color=(127, 141, 151),
                        active_count=delta_x * (area[3] - area[1]) // 2,
                        inactive_count=delta_x * (area[3] - area[1]) // 2)
        return count, navbar

    def event_shop_reenter(self, index):
        count, navbar = self.event_shop_tab_count_and_navbar
        if not count:
            return False
        if count == 1:
            self.shop_nav_250814.set(NAV_GENERAL, main=self)
            self.shop_nav_250814.set(NAV_EVENT, main=self)
            return True
        return navbar.set(main=self, left=index % count + 1) and navbar.set(main=self, left=index)

    @cached_property
    def event_shop_has_urpt(self):
        # Match even a single zero without picking up the painting behind the balance.
        if self.image_color_count(SHOP_OCR_BALANCE_SECOND, OCR_EVENT_SHOP_URPT.letter, threshold=7, count=5):
            logger.info("Event shop has urpt.")
            return True
        else:
            logger.info("Event shop has no urpt.")
            return False

    def _get_event_deadline(self):
        """
        Get event deadline in server timezone

        Returns:
            datetime | None:
        """
        raw = OCR_EVENT_SHOP_DEADLINE.ocr(self.device.image)
        # OCR may lose the range separator before YYYY.M.D. Yearless reruns need it.
        # The space before HH:MM:SS may disappear or become a dot.
        match = re.search(
            r'\b\d{1,2}\.\d{1,2}(?:[~-]*(\d{4})\.|[~-]+)'
            r'(\d{1,2})\.(\d{1,2})[.\s]?'
            r'(\d{2}):(\d{2}):(\d{2})[.\s]*$', raw)
        if not match:
            logger.warning(f"Failed to read event deadline: {raw}")
            return None
        year = match[1]
        month, day, hour, minute, second = map(int, match.groups()[1:])

        server_now = datetime.now() - server_time_offset()
        if year:
            years = [int(year)]
        else:
            years = [server_now.year - 1, server_now.year, server_now.year + 1]
            logger.warning(f"Event deadline has no year, guessing around {server_now.year}: {raw}")

        candidates = []
        for y in years:
            try:
                candidates.append(datetime(y, month, day, hour, minute, second))
            except ValueError:
                pass
        if not candidates:
            logger.warning(f"Invalid event deadline: {raw}")
            return None
        # Without a year, take the candidate closest to now
        deadline = min(candidates, key=lambda t: abs(t - server_now))
        # if guess is not within 90 days, use current year
        if not year and abs(deadline - server_now) > timedelta(days=90):
            logger.warning(f"Guessed event deadline {deadline} is more than 90 days from now, "
                           f"using current year {server_now.year}")
            try:
                deadline = datetime(server_now.year, month, day, hour, minute, second)
            except ValueError:
                logger.warning(f"Invalid event deadline: {raw}")
                return None
        return deadline + timedelta(seconds=1)

    @cached_property
    def is_event_ended(self):
        if self.config.EVENT_SHOP_IGNORE_DEADLINE:
            return True

        for _ in self.loop(timeout=2):
            deadline = self._get_event_deadline()
            if deadline is not None:
                break
        else:
            logger.error('Failed to get event deadline')
            return False

        server_now = datetime.now() - server_time_offset()
        entry_close_date = deadline.date() - timedelta(days=7)
        return server_now.date() > entry_close_date

    def event_shop_load_ensure(self):
        ensure_timeout = Timer(3, count=6).start()
        for _ in self.loop():
            if self.image_color_count(SHOP_OCR_BALANCE, OCR_EVENT_SHOP_PT.letter, threshold=7, count=5):
                logger.info("Event shop loaded.")
                break
            if ensure_timeout.reached():
                raise GameStuckError('Waiting too long for EventShop to appear.')
        return True

    @cached_property
    def is_pt_reversed(self):
        # URpt normally appears on the left. Match its icon in the right balance slot.
        return self.ui_process_check_button([
            SHOP_EVENT_20240521, SHOP_EVENT_20241219, SHOP_EVENT_20250912, SHOP_EVENT_20251218,
        ])

    def event_shop_get_pt(self):
        if self.is_pt_reversed:
            pt = OCR_EVENT_SHOP_URPT.ocr(self.device.image)
        else:
            pt = OCR_EVENT_SHOP_PT.ocr(self.device.image)
        return pt

    def event_shop_get_urpt(self):
        if self.is_pt_reversed:
            urpt = OCR_EVENT_SHOP_PT.ocr(self.device.image)
        else:
            urpt = OCR_EVENT_SHOP_URPT.ocr(self.device.image)
        return urpt

    def get_oil(self, skip_first_screenshot=True):
        """
        Returns:
            int: Oil amount
        """
        amount = 0
        timeout = Timer(1, count=2).start()
        while 1:
            if skip_first_screenshot:
                skip_first_screenshot = False
            else:
                self.device.screenshot()

            if timeout.reached():
                logger.warning('Get oil timeout')
                break

            if not self.appear(SHOP_OCR_OIL_CHECK, offset=(10, 2)):
                logger.info('No oil icon')
                continue
            ocr = Digit(SHOP_OCR_OIL, name='OCR_OIL', letter=(247, 247, 247), threshold=128)
            amount = ocr.ocr(self.device.image)
            if amount >= 100:
                break

        return amount

    def handle_get_meowfficer(self):
        # The share button stays visible behind the SSR lock prompt.
        if self.appear(MEOWFFICER_CONFIRM, offset=(40, 20)) and SWITCH_LOCK.get(main=self) == 'lock':
            self.device.click(MEOWFFICER_CONFIRM)
            return True
        if self.appear(MEOWFFICER_GET_CHECK, offset=(40, 40), interval=3):
            logger.info(f'Getting Meowfficer rewards.')
            SWITCH_LOCK.set('lock', main=self)
            # Wait until info bar disappears
            self.ensure_no_info_bar(timeout=1)
            self.device.click(MEOWFFICER_TRAIN_CLICK_SAFE_AREA)
            return True
        return False
