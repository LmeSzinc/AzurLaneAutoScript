import cv2
import numpy as np
from yaml import safe_load

import module.config.server as server
from module.base.button import Button, ButtonGrid
from module.base.decorator import cached_property
from module.base.timer import Timer
from module.base.utils import area_offset, color_mask, color_similar
from module.island.assets import ISLAND_CLICK_SAFE_AREA
from module.island.data import (
    DIC_ISLAND_ITEM,
    DIC_ISLAND_RECIPE,
    DIC_ISLAND_RESTAURANT_MENU_TO_RECIPE,
)
from module.island.utils import (
    get_task_target_items,
    item_name_with_id,
    load_hard_floor_items,
    load_item_mapping,
    normalize_item_keys,
    production_place_name_with_id,
)
from module.island_handler.assets import *
from module.island_handler.dock import DOCK_GRADES, IslandDock, dock_grade_key, dock_identity_set
from module.island_handler.restaurant_config import (
    RESTAURANT_IDS,
    WAITRESS_BUSINESS_GRADE,
    WAITRESS_NONE,
    get_config_key,
    get_menu_reserve_items,
    get_restaurant_capacity,
    get_restaurant_config,
    get_selected_named_waitresses,
    get_waitress_slots,
)
from module.logger import logger
from module.ocr.ocr import Digit
from module.statistics.item import Item, ItemGrid

# The track darkens after input. Compare its centre column with the panel on both sides.
RESTAURANT_SCROLL_AREA = (1037, 207, 1046, 407)
RESTAURANT_EVENT_OFFSET = 150
_RESTAURANT_ITEM_IDS = {
    item_id
    for menu in DIC_ISLAND_RESTAURANT_MENU_TO_RECIPE.values()
    for item_id in menu.keys()
}
# Include dishes from past seasons using the recipe's restaurant category.
# Influence affects sales quantity and is also nonzero for some factory products.
_RESTAURANT_ITEM_IDS.update(
    item_id
    for recipe in DIC_ISLAND_RECIPE.values()
    if recipe['attribute'] == 4
    for item_id in recipe.get('commission_product', {})
)
ISLAND_RESTAURANT_ITEM_ORDER_PRICE = {
    DIC_ISLAND_ITEM[item_id]['name']['en'].replace(' ', '_'): {
        'id': item_id,
        'order_price': DIC_ISLAND_ITEM[item_id]['order_price'],
    }
    for item_id in _RESTAURANT_ITEM_IDS
}


def restaurant_item_log_text(item, sell_amount=None):
    name = item_name_with_id(item.id) if item.id and item.id in DIC_ISLAND_ITEM else item.name
    detail = f'stock {item.amount}'
    if sell_amount is not None:
        detail += f', sell {sell_amount}'
    if getattr(item, 'tag', None) == 'bonus':
        detail += ', event bonus'
    return f'{name} ({detail})'


def waitress_requests_match(requests, identities, blacklist=()):
    """Check whether zero, one, or two distinct identities fit the requests."""
    requests = [request for request in requests if request != WAITRESS_NONE]
    identities = list(identities)
    blacklist = set(blacklist)
    if len(requests) > 2 or len(identities) > len(requests):
        return False
    if len(identities) != len(set(identities)):
        return False
    if any(identity in blacklist or identity in (None, '', 'unknown') for identity in identities):
        return False
    if not identities:
        return True

    def match(request, identity):
        allowed = None if request == WAITRESS_BUSINESS_GRADE else dock_identity_set(request)
        return identity != 'Workerjuu' if allowed is None else identity in allowed

    if len(identities) == 1:
        return any(match(request, identities[0]) for request in requests)
    if len(requests) != 2:
        return False
    return (
        match(requests[0], identities[0]) and match(requests[1], identities[1])
    ) or (
        match(requests[0], identities[1]) and match(requests[1], identities[0])
    )


class RestaurantItem(Item):
    IMAGE_SHAPE = (83, 87)

    def predict_valid(self):
        # Mask pixels that are not similar to the background
        mask = color_mask(self.image, (207, 209, 211), threshold=50)
        cv2.bitwise_not(mask, dst=mask)
        sum_ = cv2.countNonZero(mask)
        return sum_ > 400


class RestaurantItemAmount(Digit):
    def pre_process(self, image):
        image = super().pre_process(image)
        image = cv2.copyMakeBorder(image, 4, 2, 0, 0, cv2.BORDER_CONSTANT, value=(255, 255, 255))
        return image


class RestaurantItemGrid(ItemGrid):
    item_class = RestaurantItem
    similarity = 0.75

    def __init__(self, grid: ButtonGrid):
        super().__init__(
            grid,
            templates={},
            template_area=(12, 21, 72, 67),
            amount_area=(42, 67, 77, 85),
            tag_area=(66, 2, 72, 5)
        )
        if server.server == 'jp':
            self.amount_ocr = RestaurantItemAmount([], letter=(220, 220, 220), lang='azur_lane', threshold=128, name='Amount_ocr')
        else:
            self.amount_ocr = Digit([], lang='cnocr', threshold=160, name='Amount_ocr')
        self.load_template_folder('./assets/island/restaurant')

    @staticmethod
    def predict_tag(image):
        color = cv2.mean(np.array(image))[:3]
        if color_similar(color, (79, 201, 108), threshold=30):
            return 'bonus'
        return None

    def predict(self, image, name=True, amount=True, cost=False, price=True, tag=True):
        super().predict(image, name=True, amount=True, cost=False, price=False, tag=True)
        for item in self.items:
            item.id = ISLAND_RESTAURANT_ITEM_ORDER_PRICE.get(item.name, {}).get('id', 0)
            item.price = ISLAND_RESTAURANT_ITEM_ORDER_PRICE.get(item.name, {}).get('order_price', 0)
        items = self.items
        grids = self.grids
        if len(items):
            min_row = grids[0, 0].area[1]
            row = [restaurant_item_log_text(item) for item in items if item.button[1] == min_row]
            logger.info(f'Item row 1: {row}')
            row = [restaurant_item_log_text(item) for item in items if item.button[1] != min_row]
            logger.info(f'Item row 2: {row}')
            return items


class IslandRestaurant(IslandDock):
    working_restaurant_id = None

    @cached_property
    def restaurant_capacity(self):
        return {
            restaurant_id: get_restaurant_capacity(self.config, restaurant_id)
            for restaurant_id in RESTAURANT_IDS
        }

    @staticmethod
    def get_quantity_from_grade(grade):
        if grade in ['bronze', 'silver']:
            return 2
        elif grade == 'gold':
            return 3
        elif grade == 'diamond':
            return 4
        else:
            raise ValueError(f"Invalid grade: {grade}")

    @cached_property
    def restaurant_quantity(self):
        quantity = {}
        for restaurant_id in RESTAURANT_IDS:
            config_data = get_restaurant_config(restaurant_id)
            grade = self.config.cross_get(
                get_config_key(restaurant_id, config_data['grade_key'])
            )
            quantity[restaurant_id] = self.get_quantity_from_grade(grade)
        return quantity

    def is_in_island_restaurant(self):
        return self.appear(ISLAND_RESTAURANT_CHECK, offset=(0, 20))

    def restaurant_layout_ready(self):
        # The revenue coin becomes readable as the dock overlay fades out.
        if not self.appear(ISLAND_RESTAURANT_ANIMATION_CHECK, offset=(-170, -20, 20, 20)):
            return False
        # The rounded left edge of the revenue field moves with the menu.
        marker = ISLAND_RESTAURANT_MENU_POSITION
        if not self.match_template_color(marker, offset=(-20, -4, RESTAURANT_EVENT_OFFSET + 20, 4)):
            return False
        dx = marker.button[0] - marker.area[0]
        return abs(dx) <= 1 or abs(dx - RESTAURANT_EVENT_OFFSET) <= 1

    @cached_property
    def _restaurant_offset_x(self):
        offset = RESTAURANT_EVENT_OFFSET if self.appear(ISLAND_RESTAURANT_EVENT_CHECK, offset=(20, 20)) else 0
        logger.attr('restaurant_offset_x', offset)
        return offset

    @property
    def restaurant_has_event(self):
        return self._restaurant_offset_x == RESTAURANT_EVENT_OFFSET

    @property
    def _restaurant_offset(self):
        dx = self._restaurant_offset_x
        return (dx - 20, -20, dx + 20, 20)

    def receive_revenue(self):
        confirm_timer = Timer(1, count=3)
        for _ in self.loop():
            if self.appear_then_click(ISLAND_RESTAURANT_RECEIVE, offset=self._restaurant_offset, interval=2):
                confirm_timer.reset()
                continue
            if self.appear(ISLAND_RESTAURANT_RESULT, offset=(20, 20), interval=2):
                self.device.click(ISLAND_CLICK_SAFE_AREA)
                confirm_timer.reset()
                continue
            if self.handle_island_additional():
                confirm_timer.reset()
                continue
            # End
            # The start label is also visible while the button is disabled.
            if (ISLAND_RESTAURANT_START.match_luma(self.device.image, offset=self._restaurant_offset)
                    or self.restaurant_resting()):
                if confirm_timer.reached():
                    return True

    @cached_property
    def restaurant_grid(self):
        return ButtonGrid(
            origin=(583 + self._restaurant_offset_x, 208), delta=(89.5, 92),
            button_shape=(83, 87), grid_shape=(5, 2), name='restaurant_grid'
        )

    def restaurant_menu_scrollable(self):
        area = area_offset(RESTAURANT_SCROLL_AREA, (self._restaurant_offset_x, 0))
        strip = self.image_crop(area, copy=False).astype(np.int16)
        background = np.minimum(strip[:, 0], strip[:, -1])
        contrast = background - strip[:, strip.shape[1] // 2]
        return np.count_nonzero(np.all(contrast > 20, axis=1)) > len(strip) // 2

    def _restaurant_menu_grid_aligned(self, bottom, scrollable):
        grid = self.restaurant_grid.move((0, 24)) if bottom else self.restaurant_grid
        # Each item frame has a dark blue notch. Its second row rounds one pixel lower.
        expected = np.array([grid[0, 0].area[1] + 4, grid[0, 1].area[1] + 5])
        rows = [set(), set()]
        for column in range(5):
            x = grid[column, 0].area[0]
            strip = self.image_crop((x + 22, 203, x + 64, 337), copy=False)
            mask = color_mask(strip, (32, 68, 94), threshold=30)
            _, _, components, _ = cv2.connectedComponentsWithStats(mask)
            for left, top, width, height, _ in components[1:]:
                # A white highlight covers the left half while the right edge stays at card x57.
                right = left + width - 1
                if not (8 <= width <= 34 and 2 <= height <= 6 and abs(right - 35) <= 1):
                    continue
                distance = np.abs(expected - (203 + top))
                row = int(np.argmin(distance))
                if distance[row] > 1:
                    return False
                rows[row].add(column)
        return bool(rows[0]) and (not scrollable or len(rows[0]) == 5 and bool(rows[1]))

    def _restaurant_menu_to_end(self, bottom):
        marker = ISLAND_RESTAURANT_SCROLL_BOTTOM if bottom else ISLAND_RESTAURANT_SCROLL_TOP
        dx = self._restaurant_offset_x
        x1, y1, x2, y2 = marker.area
        # Round up on the 3 px track because minitouch can shift taps left by almost a pixel.
        x = (x1 + x2 + 1) // 2 + dx
        y = (y1 + y2) // 2
        target = Button(area=(), color=(), button=(x, y - 1, x, y + 1), name=marker.name)
        offset = (dx - 20, 0, dx + 20, 0)
        interval = Timer(1)
        attempts = 0
        for _ in self.loop(timeout=6):
            scrollable = self.restaurant_menu_scrollable()
            if not scrollable:
                if self._restaurant_menu_grid_aligned(bottom=False, scrollable=False):
                    return not bottom
                continue
            if self.match_template_color(marker, offset=offset):
                if self._restaurant_menu_grid_aligned(bottom, scrollable):
                    return True
                continue
            if interval.reached_and_reset():
                attempts += 1
                if attempts == 2:
                    # Swipe once only if the menu is still aligned at the original end.
                    if not self._restaurant_menu_grid_aligned(not bottom, scrollable):
                        continue
                    top, bottom_row = (800 + dx, 235), (800 + dx, 375)
                    start, end = (bottom_row, top) if bottom else (top, bottom_row)
                    self.device.swipe(start, end, name=marker.name)
                else:
                    self.device.click(target)
        logger.warning('Failed to reach the restaurant menu end')
        return False

    def swipe_top_to_bottom(self):
        return self._restaurant_menu_to_end(bottom=True)

    def swipe_bottom_to_top(self):
        return self._restaurant_menu_to_end(bottom=False)

    def scan_item_grid(self, grid: ButtonGrid):
        item_grid = RestaurantItemGrid(grid)
        if self.config.SHOP_EXTRACT_TEMPLATE:
            item_grid.extract_template(self.device.image, folder='./assets/island/restaurant')
        item_grid.predict(self.device.image, tag=True)
        return item_grid.items

    def scan_all_items(self):
        items = []
        items_set = set()
        if not self.swipe_bottom_to_top():
            return []
        result = self.scan_item_grid(self.restaurant_grid)
        for item in result:
            if item.name not in items_set:
                items.append(item)
                items_set.add(item.name)
        if self.restaurant_menu_scrollable():
            if not self.swipe_top_to_bottom():
                return []
            result = self.scan_item_grid(self.restaurant_grid.move((0, 24)))
            for item in result:
                if item.name not in items_set:
                    items.append(item)
                    items_set.add(item.name)
        return items

    @cached_property
    def event_buff(self):
        if not self.restaurant_has_event:
            return 0
        ocr = Digit(ISLAND_RESTAURANT_EVENT_BUFF, lang='cnocr', letter=(67, 71, 23), threshold=160, alphabet='0123IDB')
        result = ocr.ocr(self.device.image)
        if not result in [10, 20, 30]:
            logger.warning(f'Unexpected event buff OCR result: {result}, default to 10')
            result = 10
        return result

    def get_sell_plan(self):
        capacity = self.restaurant_capacity[self.working_restaurant_id]
        menu_key = get_restaurant_config(self.working_restaurant_id)['menu_key']
        menu_text = self.config.cross_get(
            get_config_key(self.working_restaurant_id, menu_key),
            default="{}",
        )
        menu = normalize_item_keys(safe_load(menu_text))
        protected_items = self.restaurant_protected_items
        def total_revenue_estimate(item):
            amount = min(item.amount, capacity)
            if item.tag == 'bonus':
                return item.price * amount * (1 + self.event_buff / 100)
            return item.price * amount
        def has_sellable_capacity(item):
            return item.amount >= capacity + protected_items.get(item.id, 0)
        items = self.scan_all_items()
        menu_items = [
            item for item in items
            if item.id in menu
            # Sell one full waitress-capacity tranche while preserving manual
            # hard floors, task targets, and remaining season-order
            # requirements. Configured menu sales may consume their soft
            # restaurant reserve and daily buffer.
            and has_sellable_capacity(item)
        ]
        quantity = self.restaurant_quantity[self.working_restaurant_id]
        plan = sorted(menu_items, key=total_revenue_estimate, reverse=True)[:quantity]
        remaining = quantity - len(plan)
        if remaining:
            # Fill only vacant shelves from stock above the complete operating floor.
            daily_buffer_items = normalize_item_keys(load_item_mapping(
                self.config.cross_get("IslandProduction.IslandProduction.DailyBufferItems", "{}"),
                config_name='DailyBufferItems',
            ))
            manual_buffer_items = normalize_item_keys(load_item_mapping(
                self.config.cross_get("IslandProduction.IslandProduction.ManualBufferItems", "{}"),
                config_name='ManualBufferItems',
            ))
            menu_reserve_items = get_menu_reserve_items(self.config)
            def has_surplus_capacity(item):
                operation_floor = (
                    protected_items.get(item.id, 0)
                    + menu_reserve_items.get(item.id, 0)
                    + max(daily_buffer_items.get(item.id, 0), manual_buffer_items.get(item.id, 0), 0)
                )
                return item.amount >= capacity + operation_floor
            surplus_items = [
                item for item in items
                if item.id not in menu and has_surplus_capacity(item)
            ]
            plan.extend(sorted(surplus_items, key=total_revenue_estimate, reverse=True)[:remaining])
        restaurant = production_place_name_with_id(self.working_restaurant_id)
        menu_summary = ', '.join(
            f'{item_name_with_id(item_id)} x{amount}'
            for item_id, amount in sorted(menu.items())
        ) or '-'
        plan_summary = ', '.join(
            restaurant_item_log_text(item, sell_amount=capacity) for item in plan
        ) or '-'
        logger.info(f'Restaurant configured menu for {restaurant}: {menu_summary}')
        logger.info(f'Restaurant sell plan for {restaurant}: {plan_summary}')
        return plan

    @cached_property
    def restaurant_protected_items(self):
        hard_floor_items = normalize_item_keys(load_hard_floor_items(
            self.config.cross_get("IslandProduction.IslandProduction.HardFloorItems", "")
        ))
        protected_target_items = get_task_target_items(self.config)
        item_ids = set(hard_floor_items) | set(protected_target_items)
        return {
            item_id: max(hard_floor_items.get(item_id, 0), 0)
            + max(protected_target_items.get(item_id, {}).get('total_need_count', 0), 0)
            for item_id in item_ids
        }

    @cached_property
    def waitress_lists(self):
        return {
            restaurant_id: list(get_waitress_slots(self.config, restaurant_id))
            for restaurant_id in RESTAURANT_IDS
        }

    def unavailable_waitress_list(self):
        current_waitresses = get_selected_named_waitresses(
            get_waitress_slots(self.config, self.working_restaurant_id)
        )
        lst = set()
        for restaurant_id in RESTAURANT_IDS:
            if restaurant_id == self.working_restaurant_id:
                continue
            lst.update(
                get_selected_named_waitresses(
                    get_waitress_slots(self.config, restaurant_id)
                )
            )
        return sorted(lst - current_waitresses)

    def restaurant_running(self):
        return self.appear(ISLAND_RESTAURANT_RUNNING, offset=self._restaurant_offset)

    def restaurant_resting(self):
        return self.appear(ISLAND_RESTAURANT_RESTING, offset=self._restaurant_offset)

    def choose_waitress(self):
        self.waitress_occupied = False
        active_waitresses = [
            waitress for waitress in get_waitress_slots(self.config, self.working_restaurant_id)
            if waitress != WAITRESS_NONE
        ]
        if not active_waitresses or len(active_waitresses) > 2:
            return False

        blacklist = set(self.unavailable_waitress_list())
        required = {waitress for waitress in active_waitresses if waitress != WAITRESS_BUSINESS_GRADE}
        if blacklist:
            logger.warning(f"Unavailable waitress list: {sorted(blacklist)}")
        if required & blacklist:
            logger.warning(f"Required waitresses are blacklisted: {sorted(required & blacklist)}")
            return False

        for _ in self.loop(timeout=10):
            if self.is_in_island_dock():
                break
            if self.appear_then_click(ISLAND_RESTAURANT_SELECT_CHARACTER, offset=self._restaurant_offset, interval=2):
                continue
        else:
            logger.warning('Failed to enter restaurant character selection')
            return False

        selected = set()
        fallback_grades = {}
        fallback_targets = None

        def handle_page(characters):
            while True:
                occupied = {
                    character.identity for character in characters
                    if character.status == 'occupied'
                }
                if required & occupied:
                    self.waitress_occupied = True
                    logger.warning(f"Required waitresses are occupied: {sorted(required & occupied)}")
                    return False

                for character in characters:
                    if self.is_button_selected(character.button, color=(19, 181, 231)):
                        if character.status != 'free':
                            return False
                        selected.add(character.identity)

                if not waitress_requests_match(active_waitresses, selected, blacklist):
                    logger.warning("Selected waitresses do not satisfy restaurant requests")
                    return False
                if len(selected) == len(active_waitresses):
                    return True

                for character in sorted(characters, key=dock_grade_key):
                    if character.identity in selected or character.status != 'free':
                        continue
                    # Check both assignments. An automatic choice must not
                    # consume the only character suitable for a named role.
                    if not waitress_requests_match(
                            active_waitresses, selected | {character.identity}, blacklist):
                        continue
                    if character.identity not in required:
                        if fallback_targets is None:
                            grade = dock_grade_key(character)
                            if grade > DOCK_GRADES.index('A'):
                                # Cache identities and grades; rescan buttons for fallback.
                                fallback_grades[character.identity] = grade
                                continue
                        elif character.identity not in fallback_targets:
                            continue
                    if not self.island_dock_select_one(character.button):
                        logger.warning("Failed to select waitress, cancel restaurant")
                        return False
                    selected.add(character.identity)
                    if len(selected) == len(active_waitresses):
                        return True
                    # Even on the same page, discard buttons after a click.
                    characters = self.island_dock_scan_page()
                    if not characters:
                        return False
                    break
                else:
                    return None

        success, completed = self.island_dock_search(handle_page, descending=True)
        if (success is None and completed and required <= selected
                and all(grade < len(DOCK_GRADES) for grade in fallback_grades.values())):
            remaining = len(active_waitresses) - len(selected)
            fallback_targets = set(sorted(
                (identity for identity in fallback_grades if identity not in selected),
                key=fallback_grades.get,
            )[:remaining])
            if len(fallback_targets) == remaining:
                success, _ = self.island_dock_search(handle_page, descending=None, reverse=True)
        if success is not True:
            logger.warning("Failed to choose waitress")
            self.island_dock_quit()
            return False
        self.island_dock_select_confirm(check_button=self.restaurant_layout_ready, skip_first=False)
        return True

    def select_dishes(self):
        plan = self.get_sell_plan()
        if not plan:
            return False
        if not self.swipe_bottom_to_top():
            return False
        result = self.scan_item_grid(self.restaurant_grid)
        plan_to_click = []
        for item in result:
            if item in plan:
                plan_to_click.append(item)
        for _ in self.loop():
            for item in plan_to_click:
                if self.is_button_selected(item._button):
                    plan.remove(item)
                    plan_to_click.remove(item)
                else:
                    self.device.click(item._button)
            if not plan_to_click:
                break
        if not plan:
            return True
        if self.swipe_top_to_bottom():
            result = self.scan_item_grid(self.restaurant_grid.move((0, 24)))
            plan_to_click = []
            for item in result:
                if item in plan:
                    plan_to_click.append(item)
            for _ in self.loop():
                for item in plan_to_click:
                    if self.is_button_selected(item._button):
                        plan.remove(item)
                        plan_to_click.remove(item)
                    else:
                        self.device.click(item._button)
                if not plan_to_click:
                    break
        if plan:
            restaurant = production_place_name_with_id(self.working_restaurant_id)
            remaining = [restaurant_item_log_text(item) for item in plan]
            logger.warning(f'Failed to select dishes for {restaurant}; remaining: {remaining}')
        return not plan

    def restaurant_start(self):
        for _ in self.loop():
            if self.handle_island_additional():
                continue
            if self.appear_then_click(ISLAND_RESTAURANT_START, offset=self._restaurant_offset, interval=2):
                continue
            if self.restaurant_running():
                return True

    def run(self):
        if self.restaurant_running():
            logger.info("Restaurant is already running, skip this round")
            return False
        self.receive_revenue()
        if self.restaurant_resting():
            logger.info("Restaurant is resting, finish this round")
            return False
        if not self.choose_waitress():
            logger.warning("Failed to choose waitress, skip this round")
            return False
        if not self.select_dishes():
            logger.warning("Failed to select all dishes, skip this round")
            return False
        if not self.restaurant_start():
            logger.warning("Failed to start restaurant, skip this round")
            return False
        return True
