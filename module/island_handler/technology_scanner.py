import cv2
import numpy as np
from yaml import safe_dump

from module.base.button import ButtonGrid
from module.base.decorator import cached_property
from module.base.mask import Mask
from module.base.utils import color_mask, rgb2luma, load_image, random_rectangle_vector, area_offset, crop
from module.exception import GameStuckError
from module.island_handler.assets import *
from module.island.data import DIC_ISLAND_TECHNOLOGY
from module.island.ui import IslandUI
from module.logger import logger
from module.ui.navbar import Navbar
from module.ui.page import page_island_technology

DELTA_X = 136 + 2/3
DELTA_Y = 60
ORIGIN_X = -5/3
ORIGIN_Y = 46
LEFT_STRIP = 167
MASK_ISLAND_TECHNOLOGY = Mask('./assets/mask/MASK_ISLAND_TECHNOLOGY.png')
TECHNOLOGY_LENGTH = {
    '2': 3139 - 1280 + LEFT_STRIP,
    '3': 4231 - 1280 + LEFT_STRIP,
    '4': 3003 - 1280 + LEFT_STRIP,
    '5': 5462 - 1280 + LEFT_STRIP,
    '6': 4233 - 1280 + LEFT_STRIP,
}
DETECTION_AREA = (167, 54, 1280, 720)
DETECTION_AREA_MASK = (1098, 646, 1280, 720)
BUTTON_AREA = (-110, -26, 110, 26)


def extract_flowchart(image):
    brightness = rgb2luma(image)
    brightness_mask = cv2.inRange(brightness, 160, 255)
    black_mask = color_mask(image, (7, 10, 17), threshold=10)
    mask = cv2.bitwise_or(brightness_mask, black_mask)
    contours, _ = cv2.findContours(mask.copy(), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    filled_mask = np.zeros_like(mask)
    cv2.drawContours(filled_mask, contours, -1, 255, thickness=cv2.FILLED)
    filled_mask = MASK_ISLAND_TECHNOLOGY.apply(filled_mask)
    filled_mask = filled_mask[:, LEFT_STRIP:]
    return filled_mask

def get_technology_tab_and_position(index):
    tech_info = DIC_ISLAND_TECHNOLOGY[index]
    tab = tech_info['tech_belong']
    axis_x, axis_y = tech_info['axis']
    position_x = ORIGIN_X + DELTA_X * axis_x
    position_y = ORIGIN_Y + DELTA_Y * axis_y
    return tab, (position_x, position_y)


class IslandTechnologyScanner(IslandUI):
    """
    Currently only supports checking tab 2,3,4,5,6.
    """
    @cached_property
    def _island_technology_side_navbar(self):
        island_technology_side_navbar = ButtonGrid(
            origin=(13, 107), delta=(0, 196/3),
            button_shape=(128, 43), grid_shape=(1, 5)
        )
        return Navbar(grids=island_technology_side_navbar,
                      active_color=(30, 143, 255),
                      inactive_color=(50, 52, 55),
                      active_count=500,
                      inactive_count=500)

    def _island_technology_side_navbar_get_active(self):
        active, _, _ = self._island_technology_side_navbar.get_info(main=self)
        if active is None:
            return 1
        return active + 2

    def island_technology_side_navbar_ensure(self, tab=1, skip_first_screenshot=True):
        """
        Tab 2, 3, 4, 5, 6 corresponds to _island_technology_side_navbar 1, 2, 3, 4, 5
        Tab 1 is a special situation where the botton icon is chosen,
        and all the navbar icons are inactive.
        """
        for _ in self.loop(skip_first=skip_first_screenshot):
            active = self._island_technology_side_navbar_get_active()
            if active == tab:
                return True
            if tab == 1:
                self.device.click(ISLAND_TECHNOLOGY_TAB1)
                continue
            else:
                if active == 1:
                    self.device.click(self._island_technology_side_navbar.grids.buttons[tab-2])
                    continue
                else:
                    return self._island_technology_side_navbar.set(self, upper=tab-1)
        return False

    def get_technology_view_position(self, tab):
        globe_view = load_image(f'./assets/island/technology/technology_chart_{tab}.png')
        extracted_flowchart = extract_flowchart(self.device.image)
        # A blank transition frame yields a perfect match at x=0 with CCOEFF_NORMED.
        if not cv2.countNonZero(extracted_flowchart):
            return None
        result = cv2.matchTemplate(globe_view, extracted_flowchart, cv2.TM_CCOEFF_NORMED)
        _, _, _, loca = cv2.minMaxLoc(result)
        return loca[0]

    def _island_technology_swipe(self, forward=True):
        detection_area = DETECTION_AREA
        direction_vector = (-600, 0) if forward else (600, 0)
        p1, p2 = random_rectangle_vector(
            direction_vector, box=detection_area, random_range=(-50, -50, 50, 50), padding=20
        )
        self.device.drag(p1, p2, segments=2, shake=(0, 25), point_random=(0, 0, 0, 0), shake_random=(0, -5, 0, 5))

    def technology_reset_view(self, tab):
        # The navbar can change before the chart does. Confirm the origin on
        # two fresh frames and allow a full return from the far end of tab 5.
        at_start = False
        # At ~300 px per drag the longest tab takes about 15 drags.
        for _ in range(22):
            self.device.screenshot()
            if self._island_technology_side_navbar_get_active() != tab:
                at_start = False
                continue
            position_x = self.get_technology_view_position(tab)
            if position_x is None:
                at_start = False
                continue
            if position_x < 3:
                if at_start:
                    return True
                at_start = True
                continue
            at_start = False
            self._island_technology_swipe(forward=False)
            self.device.click_record_remove('DRAG')
        return False

    def _scan_technology_tab(self, tab, positions):
        if not self.island_technology_side_navbar_ensure(tab=tab) or not self.technology_reset_view(tab):
            logger.warning(f'Cannot locate the start of technology tab {tab}')
            return None

        # Absence from the result means unseen, not locked.
        result = {}
        previous = None
        stalled = 0
        for _ in self.loop(timeout=45):
            if self._island_technology_side_navbar_get_active() != tab:
                break
            position = self.get_technology_view_position(tab)
            if position is None:
                continue
            if previous is not None and position - previous < 5:
                stalled += 1
                if stalled >= 2:
                    break
            else:
                stalled = 0
            previous = position
            for index, (tech_x, y) in positions.items():
                x = LEFT_STRIP + tech_x - position
                if not DETECTION_AREA[0] - BUTTON_AREA[0] <= x <= DETECTION_AREA[2] - BUTTON_AREA[2]:
                    continue
                if y > DETECTION_AREA_MASK[1] + BUTTON_AREA[1] and x >= DETECTION_AREA_MASK[0]:
                    continue
                button = crop(self.device.image, area=area_offset(BUTTON_AREA, (x, y)))
                result[index] = result.get(index, False) or bool(np.mean(rgb2luma(button)) > 160)
            if len(result) == len(positions):
                return result
            self._island_technology_swipe(forward=True)
            self.device.click_record_remove('DRAG')
        logger.warning(f'Incomplete technology tab {tab}: observed {len(result)}/{len(positions)}, x={previous}')
        return None

    def scan_all(self):
        by_tab = {tab: {} for tab in range(2, 7)}
        for index, info in DIC_ISLAND_TECHNOLOGY.items():
            if info['tech_belong'] in by_tab:
                tab, position = get_technology_tab_and_position(index)
                by_tab[tab][index] = position

        result = {}
        for tab, positions in by_tab.items():
            if not positions:
                continue
            for _ in range(2):
                status = self._scan_technology_tab(tab, positions)
                if status is not None:
                    result.update(status)
                    break
            else:
                # Abort before the planner can persist an incomplete tree or solve against it.
                raise GameStuckError(f'Incomplete island technology scan on tab {tab} after two attempts')
        return result

    def get_technology_status(self, dump_key=None):
        self.ui_ensure(page_island_technology)
        result = self.scan_all()
        if dump_key is not None:
            value = safe_dump(result)
            self.config.cross_set(keys=dump_key, value=value)
        return result


