from datetime import datetime, timedelta

from module.base.button import Button
from module.base.decorator import cached_on_screenshot, cached_property, del_cached_property
from module.config.utils import get_server_next_update
from module.island.assets import *
from module.island.utils import production_place_name_with_id
from module.island_handler.restaurant import IslandRestaurant
from module.island_handler.restaurant_config import (
    RESTAURANT_IDS,
    get_waitress_slots,
    is_restaurant_enabled,
)
from module.logger import logger
from module.ocr.ocr import Duration
from module.ui.page import page_island_manage


BUSINESS_DETECT_AREA = (210, 72, 1203, 685)
BUSINESS_ENTRANCE_AREA = (794, 84, 950, 120)
BUSINESS_NAME_AREA = (210, 72, 610, 685)
# The title centre is 23-24 pixels below the card's top in the CN/JP captures.
BUSINESS_TITLE_CENTER_Y = 24
BUSINESS_TOP_Y = 88
BUSINESS_BOTTOM_Y = 683
BUSINESS_END_TOLERANCE = 3


class IslandBusiness(IslandRestaurant):
    @cached_property
    def skip_restaurant(self):
        return {
            restaurant_id: not is_restaurant_enabled(
                get_waitress_slots(self.config, restaurant_id)
            )
            for restaurant_id in RESTAURANT_IDS
        }

    def handle_restaurant_popup(self):
        for _ in self.loop(timeout=5):
            if self.appear(ISLAND_BUSINESS_EVENT_POPUP, offset=(50, 50), interval=1):
                self.device.click(ISLAND_CLICK_SAFE_AREA)
                continue
            if self.appear_then_click(ISLAND_BUSINESS_EVENT_POPUP_CANCEL, offset=(20, 20)):
                continue
            # End
            if self.match_template_color(page_island_manage.check_button, offset=(20, 20)):
                return True

    def _restaurant_swipe_to_end(self, bottom):
        target_y = BUSINESS_BOTTOM_Y if bottom else BUSINESS_TOP_Y
        for _ in range(3):
            self.device.swipe_vector((0, -500 if bottom else 500), box=BUSINESS_DETECT_AREA, padding=-20)
            previous = None
            for _ in self.loop(timeout=2, skip_first=False):
                buttons = self.restaurant_buttons
                if not buttons:
                    previous = None
                    continue
                restaurant_id, button = buttons[-1 if bottom else 0]
                y = button.area[3 if bottom else 1]
                if abs(y - target_y) > BUSINESS_END_TOLERANCE:
                    previous = None
                    continue
                # Follow the same edge card through the release bounce.
                if previous and previous[0] == restaurant_id and abs(y - previous[1]) <= 2:
                    self.shifted = bottom
                    self.index = 0
                    return True
                previous = restaurant_id, y
        logger.warning('Failed to reach the restaurant list end')
        return False

    def restaurant_swipe_to_top(self):
        return self._restaurant_swipe_to_end(bottom=False)

    def restaurant_swipe_to_bottom(self):
        return self._restaurant_swipe_to_end(bottom=True)

    @cached_on_screenshot
    def restaurant_buttons(self):
        image = self.image_crop(BUSINESS_NAME_AREA, copy=False)
        buttons = []
        for template, restaurant_id in (
            (TEMPLATE_ISLAND_BUSINESS_KOI, 601),
            (TEMPLATE_ISLAND_BUSINESS_BEAR, 602),
            (TEMPLATE_ISLAND_BUSINESS_EATERY, 603),
            (TEMPLATE_ISLAND_BUSINESS_GRILL, 604),
            (TEMPLATE_ISLAND_BUSINESS_CAFE, 901),
        ):
            similarity, title = template.match_result(image)
            if similarity <= 0.85:
                continue
            y = round((title.area[1] + title.area[3]) / 2 + BUSINESS_NAME_AREA[1] - BUSINESS_TITLE_CENTER_Y)
            area = (BUSINESS_DETECT_AREA[0], y, BUSINESS_DETECT_AREA[2], y + 161)
            if area[1] < BUSINESS_DETECT_AREA[1] or area[3] > BUSINESS_DETECT_AREA[3]:
                continue
            buttons.append((restaurant_id, Button(area=area, color=(), button=area,
                                                   name=f'ISLAND_BUSINESS_{restaurant_id}')))
        return sorted(buttons, key=lambda entry: entry[1].area[1])

    def get_restaurant_button(self, restaurant_id):
        return next((button for identity, button in self.restaurant_buttons
                     if identity == restaurant_id), None)

    def _wait_for_restaurant_list(self, visible_count):
        previous = None
        for _ in self.loop(timeout=5, skip_first=False):
            rows = [(restaurant_id, button.area[1]) for restaurant_id, button in self.restaurant_buttons]
            if len(rows) >= visible_count and rows == previous:
                return True
            previous = rows
        logger.warning('Restaurant list did not settle after returning to island management '
                       f'(expected {visible_count} visible cards, last rows {previous})')
        return False

    def get_restaurant_id(self, button):
        for _ in self.loop(timeout=4):
            for restaurant_id, current in self.restaurant_buttons:
                if button.area[1] <= current.area[1] + BUSINESS_TITLE_CENTER_Y < button.area[3]:
                    return restaurant_id
        else:
            logger.warning("Failed to recognize restaurant")
        return None

    def is_restaurant_running(self, button):
        return TEMPLATE_ISLAND_BUSINESS_RUNNING.match(self.image_crop(button, copy=True))

    def is_restaurant_resting(self, button):
        return TEMPLATE_ISLAND_BUSINESS_RESTING.match(self.image_crop(button, copy=True))

    def get_remain_time(self, restaurant_id):
        ocr = Duration([], name="RESTAURANT_REMAIN_TIME")
        for image in self.loop(timeout=3):
            button = self.get_restaurant_button(restaurant_id)
            if button is None:
                continue
            ocr.buttons = button.crop((851, 11, 913, 38))
            remain_time = ocr.ocr(image)
            if isinstance(remain_time, timedelta) and remain_time.total_seconds() > 0:
                return remain_time
        else:
            logger.warning("Failed to recognize remain time, assuming restaurant is running for 8 hours")
            return timedelta(hours=8)

    index = 0
    shifted = False

    def current_restaurant_button(self):
        buttons = self.restaurant_buttons
        if self.index >= len(buttons):
            return None
        return buttons[self.index][1]

    def next_restaurant(self):
        self.index += 1
        if self.index >= len(self.restaurant_buttons) and not self.shifted:
            self.restaurant_swipe_to_bottom()

    def run(self):
        self.ui_ensure(page_island_manage)
        self.island_manage_side_navbar_ensure(upper=2)
        self.handle_restaurant_popup()
        if not self.restaurant_swipe_to_top():
            self.config.task_delay(success=False)
            return
        unchecked_restaurants = list(RESTAURANT_IDS)
        next_run_time = {
            601: get_server_next_update('00:00') if not self.skip_restaurant[601] else datetime.now() + timedelta(days=3),
            602: get_server_next_update('00:00') if not self.skip_restaurant[602] else datetime.now() + timedelta(days=3),
            603: get_server_next_update('00:00') if not self.skip_restaurant[603] else datetime.now() + timedelta(days=3),
            604: get_server_next_update('00:00') if not self.skip_restaurant[604] else datetime.now() + timedelta(days=3),
            901: get_server_next_update('00:00') if not self.skip_restaurant[901] else datetime.now() + timedelta(days=3)
        }
        while unchecked_restaurants:
            button = self.current_restaurant_button()
            if button is None:
                unchecked = [production_place_name_with_id(item) for item in unchecked_restaurants]
                logger.warning(f"Restaurant index exhausted, unchecked restaurants: {unchecked}")
                break
            restaurant_id = self.get_restaurant_id(button)
            if restaurant_id is None:
                logger.warning("Unrecognized restaurant, should check assets")
                self.next_restaurant()
                continue
            if restaurant_id not in unchecked_restaurants:
                self.next_restaurant()
                continue
            restaurant = production_place_name_with_id(restaurant_id)
            if self.skip_restaurant[restaurant_id]:
                logger.info(f"Skip restaurant {restaurant}")
                unchecked_restaurants.remove(restaurant_id)
                self.next_restaurant()
                continue
            button = self.get_restaurant_button(restaurant_id)
            if button is None:
                self.next_restaurant()
                continue
            entrance_button = button.crop(BUSINESS_ENTRANCE_AREA)
            if self.is_restaurant_running(entrance_button):
                remain_time = self.get_remain_time(restaurant_id)
                next_run_time[restaurant_id] = datetime.now() + remain_time
                logger.info(f"Restaurant {restaurant} is running, remaining time: {remain_time}")
                unchecked_restaurants.remove(restaurant_id)
                self.next_restaurant()
                continue
            if self.is_restaurant_resting(entrance_button):
                logger.info(f"Restaurant {restaurant} is resting")
                unchecked_restaurants.remove(restaurant_id)
                self.next_restaurant()
                continue
            logger.info(f"Restaurant {restaurant} is ready")
            visible_count = len(self.restaurant_buttons)
            for _ in self.loop(timeout=10):
                if self.appear(page_island_manage.check_button, offset=(20, 20), interval=1):
                    button = self.get_restaurant_button(restaurant_id)
                    if button is not None:
                        self.device.click(button.crop(BUSINESS_ENTRANCE_AREA))
                    continue
                if self.restaurant_layout_ready():
                    break
            else:
                logger.warning(f'Failed to enter restaurant {restaurant}')
                self.next_restaurant()
                continue
            self.working_restaurant_id = restaurant_id
            for name in ('_restaurant_offset_x', 'restaurant_grid', 'event_buff'):
                del_cached_property(self, name)
            self.waitress_occupied = False
            success = super().run()
            if not success and self.waitress_occupied:
                next_run_time[restaurant_id] = min(
                    next_run_time[restaurant_id], datetime.now() + timedelta(hours=8))
                logger.info(f"Required waitress occupied, retry restaurant {restaurant} at {next_run_time[restaurant_id]}")
            self.ui_back(page_island_manage.check_button)
            unchecked_restaurants.remove(restaurant_id)
            if success:
                next_run_time[restaurant_id] = datetime.now() + timedelta(hours=8)
            # Starting a restaurant reorders the list. Resume at the same index once the cards settle.
            if unchecked_restaurants and not self._wait_for_restaurant_list(visible_count):
                self.config.task_delay(success=False, target=min(next_run_time.values()))
                return
        self.config.task_delay(target=min(next_run_time.values()))
