from scipy import signal

from module.base.button import Button
from module.base.timer import Timer
from module.base.utils import *
from module.exception import HardNotSatisfied
from module.handler.assets import *
from module.handler.info_handler import InfoHandler
from module.logger import logger
from module.map.assets import *
from module.map.fleet_bar import FleetBarDetector


class FleetOperator:
    FLEET_IN_USE_STD = 27  # In use 52, not in use (3, 6).

    OFFSET = (-20, -80, 20, 5)

    def __init__(self, choose, advice, bar, clear, in_use, hard_satisfied, main):
        """
        Args:
            choose (Button): Button to activate or deactivate dropdown menu.
            advice (Button): Button to recommend ships.
            bar (Button): Dropdown menu for fleet selection。
            clear (Button): Button to clear current fleet.
            in_use (Button): Button to detect if it's using current fleet.
            hard_satisfied (Button): Area to detect if fleet satiesfies hard restrictions.
            main (InfoHandler): Alas module.
        """
        self._choose = choose
        self._advice = advice
        self._bar = bar
        self._clear = clear
        self._in_use = in_use
        self._hard_satisfied = hard_satisfied
        self.main = main
        self.options = {}
        self.options_error = ''

        if main.appear(clear, offset=FleetOperator.OFFSET):
            choose.load_offset(clear)
            bar.load_offset(clear)
            in_use.load_offset(clear)
            hard_satisfied.load_offset(clear)

    def __str__(self):
        return str(self._choose)[:-7]

    def allow(self):
        """
        Returns:
            bool: If current fleet is allow to be chosen.
        """
        return self.main.appear(self._clear, offset=FleetOperator.OFFSET)

    def is_hard(self):
        """
        Returns:
            bool: Whether to have a recommend. If so, this stage is a hard campaign.
        """
        return self.main.appear(self._advice, offset=FleetOperator.OFFSET)

    def is_hard_satisfied(self):
        """
        Detect how many light orange lines are there.
        Having lines means current map has stat limits and user has satisfied at least one of them,
        so this is a hard map.

        Returns:
            bool: If current fleet satisfies hard restrictions.
                Or None if this is not a hard mode
        """
        if not self.is_hard():
            return None

        area = self._hard_satisfied.button
        image = color_similarity_2d(self.main.image_crop(area, copy=False), color=(249, 199, 0))
        height = cv2.reduce(image, 1, cv2.REDUCE_AVG).flatten()
        parameters = {'height': 180, 'distance': 5}
        peaks, _ = signal.find_peaks(height, **parameters)
        lines = len(peaks)
        # logger.attr('Light_orange_line', lines)
        return lines > 0

    def raise_hard_not_satisfied(self):
        if self.is_hard_satisfied() is False:
            stage = self.main.config.Campaign_Name
            logger.critical(f'Stage "{stage}" is a hard mode, '
                            f'please prepare your fleet "{str(self)}" in game before running Alas')
            raise HardNotSatisfied

    def is_empty(self):
        """
        in_use() can't tell empty hard fleets, ship type labels on empty slots look like ships.
        Check the plus sign on the first slot instead.

        Returns:
            bool: If the first slot is empty. Call is_hard() first, it locates ADVICE.
        """
        x1, y1, x2, y2 = self._advice.button
        x, y = (x1 + x2) // 2 - 618, (y1 + y2) // 2 - 5
        image = rgb2gray(self.main.device.image).astype(float)
        arms = np.concatenate([image[y, x - 12:x + 13], image[y - 12:y + 13, x]])
        corners = image[[y - 9, y - 9, y + 9, y + 9], [x - 9, x + 9, x - 9, x + 9]]
        return bool(arms.min() > 110 and corners.max() < 120)

    def clear(self):
        """
        Clear chosen fleet.
        """
        main = self.main
        click_timer = Timer(3, count=6)
        for _ in main.loop():
            # Popups when clearing hard fleets
            if self.main.handle_popup_confirm(str(self._clear)):
                continue

            # check CLEAR button to avoid early stopped at popup showing animation
            if self.allow():
                # End
                if not self.in_use():
                    break

                # Click
                if click_timer.reached():
                    main.device.click(self._clear)
                    click_timer.reset()

    def recommend(self):
        """
        Recommend fleet
        """
        main = self.main
        click_timer = Timer(3, count=6)
        for _ in main.loop():
            # End
            if self.in_use():
                break

            # Click
            if click_timer.reached():
                main.device.click(self._choose)
                click_timer.reset()

    def recommend_hard(self):
        """
        Recommend an empty hard fleet, ends when its first slot is filled
        """
        main = self.main
        click_timer = Timer(3, count=6)
        for _ in main.loop():
            if not self.is_empty():
                break
            if click_timer.reached():
                main.device.click(self._advice)
                click_timer.reset()

    def update_options(self):
        det = FleetBarDetector(self.main, bar=self._bar, choose=self._choose)
        self.options, self.options_error = det.get_options()

    def open(self, skip_first_screenshot=True):
        """
        Activate dropdown menu for fleet selection.
        """
        main = self.main
        click_timer = Timer(3, count=6)
        # TODO: Simplify if `for state in main.loop(): if state.first:` is available
        # TODO: Simplify if `@cached_on_screenshot` is available
        # TODO: write tests for FleetBarDetector

        while 1:
            if skip_first_screenshot:
                skip_first_screenshot = False
            else:
                main.device.screenshot()
                self.update_options()

            # End
            if self.options:
                break

            # Click
            if click_timer.reached():
                main.device.click(self._choose)
                click_timer.reset()

    def close(self, skip_first_screenshot=True):
        """
        Deactivate dropdown menu for fleet selection.
        """
        main = self.main
        click_timer = Timer(3, count=6)
        while 1:
            if skip_first_screenshot:
                skip_first_screenshot = False
            else:
                main.device.screenshot()
                self.update_options()

            # End
            if not self.options:
                break

            # Click
            if click_timer.reached():
                main.device.click(self._choose)
                click_timer.reset()

    def click(self, index, skip_first_screenshot=True):
        """
        Choose a fleet on dropdown menu, and dropdown deactivated.

        Args:
            index (int): Fleet index, 1-6.
            skip_first_screenshot (bool):
        """
        main = self.main
        click_timer = Timer(3, count=6)
        infobar_ignore = Timer(1, count=2)
        while 1:
            if skip_first_screenshot:
                skip_first_screenshot = False
            else:
                main.device.screenshot()
                self.update_options()

            if not self.options:
                # End
                if self.in_use():
                    break
                else:
                    self.open()

            # half loaded infobar may cover one option
            # mute warnings within infobar_ignore, as infobar animation will end quickly
            if len(self.options) not in (2, 6):
                if infobar_ignore.started() and infobar_ignore.reached():
                    logger.warning(self.options_error)
                else:
                    infobar_ignore.start()
                    continue

            button = self.options.get(index)
            if button is None:
                if click_timer.reached():
                    logger.error(f'No fleet option {index} to select')
                    self.close()
                    break
                else:
                    # clicked just now, maybe click animation covers the option and dropdown menu didn't close that fast
                    continue
            if button.selected:
                logger.info(f'Fleet option {index} is already selected')
                self.close()
                break

            # Click
            if click_timer.reached():
                main.device.click(button)
                click_timer.reset()

    def in_use(self):
        """
        Returns:
            bool: If has selected to any fleet.
        """
        # Handle the info bar of auto search info.
        # if area_cross_area(self._in_use.area, INFO_BAR_1.area):
        #     self.main.handle_info_bar()

        # Cropping FLEET_*_IN_USE to avoid detecting info_bar, also do the trick.
        # It also avoids wasting time on handling the info_bar.
        image = self.main.image_crop(self._in_use.button, copy=False)

        # special fix for Perseus skin, which color is so flat
        # https://github.com/LmeSzinc/AzurLaneAutoScript/issues/5678
        # no ship is in color (71, 70, 63)
        color = cv2.mean(image)[:3]
        # Perseus skin
        if color_similar(color, (224, 154, 114), threshold=30):
            return True

        # Akane Shinjo skin: Room of Secrets
        # special fix for fleet card bottom area having a bluish background color
        if color_similar(color, (124, 141, 171), threshold=30):
            return True

        gray = rgb2gray(image)
        return np.std(gray.flatten(), ddof=1) > self.FLEET_IN_USE_STD

    def ensure_to_be(self, index):
        """
        Set to a specific fleet.

        Args:
            index (int): Fleet index, 1-6.
        """
        logger.info(f'Fleet {self} set to {index}')
        self.open()
        self.click(index)


class FleetPreparation(InfoHandler):
    map_fleet_checked = False
    map_is_hard_mode = False

    def fleet_preparation(self):
        """Change fleets.

        Returns:
            bool: True if changed.
        """
        logger.info(f'Using fleet: {[self.config.Fleet_Fleet1, self.config.Fleet_Fleet2, self.config.Submarine_Fleet]}')
        if self.map_fleet_checked:
            return False

        if self.appear(FLEET_1_CLEAR, offset=FleetOperator.OFFSET):
            AUTO_SEARCH_SET_MOB.load_offset(FLEET_1_CLEAR)
            AUTO_SEARCH_SET_BOSS.load_offset(FLEET_1_CLEAR)
            AUTO_SEARCH_SET_ALL.load_offset(FLEET_1_CLEAR)
            AUTO_SEARCH_SET_STANDBY.load_offset(FLEET_1_CLEAR)
        if self.appear(SUBMARINE_CLEAR, offset=FleetOperator.OFFSET):
            AUTO_SEARCH_SET_SUB_AUTO.load_offset(SUBMARINE_CLEAR)
            AUTO_SEARCH_SET_SUB_STANDBY.load_offset(SUBMARINE_CLEAR)

        fleet_1 = FleetOperator(
            choose=FLEET_1_CHOOSE, advice=FLEET_1_ADVICE, bar=FLEET_1_BAR, clear=FLEET_1_CLEAR,
            in_use=FLEET_1_IN_USE, hard_satisfied=FLEET_1_HARD_SATIESFIED, main=self)
        y = FLEET_1_CLEAR.button[1] - FLEET_1_CLEAR.area[1]
        if y < -10:
            logger.info('FLEET_1_CLEAR moves up, load W15 assets')
            in_use = FLEET_2_IN_USE_W15
        else:
            in_use = FLEET_2_IN_USE
        fleet_2 = FleetOperator(
            choose=FLEET_2_CHOOSE, advice=FLEET_2_ADVICE, bar=FLEET_2_BAR, clear=FLEET_2_CLEAR,
            in_use=in_use, hard_satisfied=FLEET_2_HARD_SATIESFIED, main=self)
        submarine = FleetOperator(
            choose=SUBMARINE_CHOOSE, advice=SUBMARINE_ADVICE, bar=SUBMARINE_BAR, clear=SUBMARINE_CLEAR,
            in_use=SUBMARINE_IN_USE, hard_satisfied=SUBMARINE_HARD_SATIESFIED, main=self)

        # Fill empty fleets in hard mode, fleets set by user are kept
        for fleet, index in ((fleet_1, self.config.Fleet_Fleet1), (fleet_2, self.config.Fleet_Fleet2)):
            if index and fleet.is_hard() and fleet.is_empty():
                logger.info(f'{fleet} is empty, recommend fleet')
                fleet.recommend_hard()

        # Check if ship is prepared in hard mode
        h1, h2, h3 = fleet_1.is_hard_satisfied(), fleet_2.is_hard_satisfied(), submarine.is_hard_satisfied()
        logger.info(f'Hard satisfied: Fleet_1: {h1}, Fleet_2: {h2}, Submarine: {h3}')
        if self.config.SERVER in ['cn', 'en', 'jp']:
            if self.config.Fleet_Fleet1:
                fleet_1.raise_hard_not_satisfied()
            if self.config.Fleet_Fleet2:
                fleet_2.raise_hard_not_satisfied()
            if self.config.Submarine_Fleet:
                submarine.raise_hard_not_satisfied()

        # Skip fleet preparation in hard mode
        self.map_is_hard_mode = h1 or h2 or h3
        if self.map_is_hard_mode:
            logger.info('Hard Campaign. No fleet preparation')
            # Clear submarine if user did not set a submarine fleet
            if submarine.allow():
                if self.config.Submarine_Fleet:
                    pass
                else:
                    submarine.clear()
            else:
                self.config.SUBMARINE = 0
            return False

        # Submarine.
        # cache submarine.allow() to avoid inconsistency after setting fleet_2
        # because the expanded fleet_2 may cover submarine buttons
        map_allow_submarine = submarine.allow()
        logger.attr('map_allow_submarine', map_allow_submarine)
        if map_allow_submarine:
            if self.config.Submarine_Fleet:
                if fleet_2.allow():
                    self.device.click(fleet_2._clear)
                    # no need to take new screenshot, because submarine check does not need the fleet 2 part
                submarine.ensure_to_be(self.config.Submarine_Fleet)
            else:
                # clear submarine and fleet2 together using simple click
                # this is faster because no need to wait clicking animation to disappear
                # click success can be guaranteed by later calls of clear()
                op = False
                if fleet_2.allow():
                    self.device.click(fleet_2._clear)
                    op = True
                if submarine.allow():
                    self.device.click(submarine._clear)
                    op = True
                if op:
                    self.device.screenshot()

        # No need, this may clear FLEET_2 by mistake, clear FLEET_2 in map config.
        # if not fleet_2.allow():
        #     self.config.FLEET_2 = 0

        if self.config.Fleet_Fleet2:
            # Using both fleets.
            # Force to set it again.
            # Fleets may reversed, because AL no longer treat the fleet with smaller index as first fleet
            fleet_2.clear()
            fleet_1.ensure_to_be(self.config.Fleet_Fleet1)
            fleet_2.ensure_to_be(self.config.Fleet_Fleet2)
        else:
            # Not using fleet 2.
            if fleet_2.allow():
                fleet_2.clear()
            fleet_1.ensure_to_be(self.config.Fleet_Fleet1)

        # Check if submarine is empty again.
        if map_allow_submarine:
            if self.config.Submarine_Fleet:
                pass
            else:
                submarine.clear()
        else:
            self.config.SUBMARINE = 0

        return True
