import numpy as np

from module.base.timer import Timer
from module.base.utils import area_pad
from module.combat.assets import GET_ITEMS_1
from module.handler.assets import *
from module.handler.info_handler import InfoHandler
from module.logger import logger
from module.template.assets import (TEMPLATE_FORMATION_1, TEMPLATE_FORMATION_2,
                                    TEMPLATE_FORMATION_3, TEMPLATE_FORMATION_FANTASQUE)
from module.ui.switch import Switch


class FormationSwitch(Switch):
    def get(self, main):
        current = 'unknown'
        for data in self.state_list:
            button = data['check_button']
            if main.appear(button, offset=data['offset']) and self._has_gold_frame(main, button):
                current = data['state']
        return current

    def set(self, state, main):
        logger.info(f'{self.name} set to {state}')
        target = self.get_data(state)
        click_timer = Timer(1, count=2)
        missing_timer = Timer(2, count=4).start()
        for _ in main.loop(timeout=10):
            if self.get(main=main) == state:
                return True
            # Fantasque button is always visible if the fleet has it
            if state == 'fantasque':
                if main.appear(target['check_button'], offset=target['offset']):
                    missing_timer.reset()
                elif missing_timer.reached():
                    logger.warning('Fleet has no fantasque formation')
                    return False
            if not click_timer.reached():
                continue
            # Fantasque has its own button, the other three share one
            for data in self.state_list:
                if (data['state'] == 'fantasque') != (state == 'fantasque'):
                    continue
                if main.appear(data['check_button'], offset=data['offset']):
                    main.device.click(data['check_button'])
                    click_timer.reset()
                    break
        logger.warning(f'Failed to set formation to {state}')
        return False

    @staticmethod
    def _has_gold_frame(main, button, pad=9, band=6, count=300):
        area = area_pad(button.button, pad=-pad)
        image = main.image_crop(area, copy=False)
        diff = np.abs(image[:, :, :3].astype(int) - (249, 222, 74))
        gold = diff.max(axis=2) <= 30
        gold[band:-band, band:-band] = False
        total = int(gold.sum())
        return total > count


# 2023.10.19, icons on one row increased from 2 to 3
FORMATION = FormationSwitch('Formation', offset=(200, 200))
FORMATION.add_state('line_ahead', check_button=FORMATION_1)
FORMATION.add_state('double_line', check_button=FORMATION_2)
FORMATION.add_state('diamond', check_button=FORMATION_3)
FORMATION.add_state('fantasque', check_button=FORMATION_FANTASQUE)

SUBMARINE_HUNT = Switch('Submarine_hunt', offset=(200, 200))
SUBMARINE_HUNT.add_state('on', check_button=SUBMARINE_HUNT_ON)
SUBMARINE_HUNT.add_state('off', check_button=SUBMARINE_HUNT_OFF)

SUBMARINE_VIEW = Switch('Submarine_view', offset=(100, 200))
SUBMARINE_VIEW.add_state('on', check_button=SUBMARINE_VIEW_ON)
SUBMARINE_VIEW.add_state('off', check_button=SUBMARINE_VIEW_OFF)

MOB_MOVE_OFFSET = (120, 200)
# Air strike can move from the rightmost to the leftmost column (184 px).
AIR_STRIKE_OFFSET = (200, 200)


class StrategyHandler(InfoHandler):
    fleet_1_formation_fixed = False
    fleet_2_formation_fixed = False

    def strategy_open(self, skip_first_screenshot=True):
        logger.info('Strategy open')
        while 1:
            if skip_first_screenshot:
                skip_first_screenshot = False
            else:
                self.device.screenshot()

            if self.appear(STRATEGY_OPENED, offset=200):
                break

            if self.appear(IN_MAP, interval=5) and not self.appear(STRATEGY_OPENED, offset=200):
                self.device.click(STRATEGY_OPEN)
                continue

            # Handle missed mysteries
            if self.appear_then_click(GET_ITEMS_1, offset=5):
                continue

    def strategy_close(self, skip_first_screenshot=True):
        logger.info('Strategy close')
        while 1:
            if skip_first_screenshot:
                skip_first_screenshot = False
            else:
                self.device.screenshot()

            if self.appear_then_click(STRATEGY_OPENED, offset=200, interval=5):
                continue

            if not self.appear(STRATEGY_OPENED, offset=200):
                break

    def strategy_set_execute(self, formation=None, sub_view=None, sub_hunt=None):
        """
        Args:
            formation (str): 'line_ahead', 'double_line', 'diamond', 'fantasque', or None for don't change
            sub_view (bool):
            sub_hunt (bool):

        Pages:
            in: STRATEGY_OPENED
        """
        logger.info(f'Strategy set: formation={formation}, submarine_view={sub_view}, submarine_hunt={sub_hunt}')

        if formation is not None:
            FORMATION.set(formation, main=self)
        # Disable this until the icon bug of submarine zone is fixed
        # And don't enable MAP_HAS_DYNAMIC_RED_BORDER when using submarine

        # Submarine view check is back again, see SwitchWithHandler.

        # Don't know when but the game bug was fixed, remove the use of SwitchWithHandler
        if sub_view is not None:
            if SUBMARINE_VIEW.appear(main=self):
                SUBMARINE_VIEW.set('on' if sub_view else 'off', main=self)
            else:
                logger.warning('Setting up submarine_view but no icon appears')
        if sub_hunt is not None:
            if SUBMARINE_HUNT.appear(main=self):
                SUBMARINE_HUNT.set('on' if sub_hunt else 'off', main=self)
            else:
                logger.warning('Setting up submarine_hunt but no icon appears')

    def strategy_verify(self, expected_formation, timeout=1.0):
        actual = 'unknown'
        for _ in self.loop(skip_first=False, timeout=timeout):
            actual = self._strategy_get_from_map_buff()
            if actual == expected_formation:
                logger.info(f'Formation verified: {actual}')
                return True
        logger.warning(f'Formation verify failed: expected {expected_formation}, got {actual}')
        return False

    def handle_strategy(self, index):
        """

        Args:
            index (int): Fleet index.

        Returns:
            bool: If changed.
        """
        if self.__getattribute__(f'fleet_{index}_formation_fixed'):
            return False
        expected_formation = self.config.__getattribute__(f'Fleet_Fleet{index}Formation')
        if self._strategy_get_from_map_buff() == expected_formation and not self.config.Submarine_Fleet:
            logger.info('Skip strategy bar check.')
            self.__setattr__(f'fleet_{index}_formation_fixed', True)
            return False

        self.strategy_open()
        self.strategy_set_execute(
            formation=expected_formation,
            sub_view=False,
            sub_hunt=bool(self.config.Submarine_Fleet) and self.config.Submarine_Mode in ['hunt_only', 'hunt_and_boss']
        )
        if not self.strategy_verify(expected_formation):
            self.strategy_close()
            return False
        self.strategy_close()
        self.__setattr__(f'fleet_{index}_formation_fixed', True)
        return True

    def _strategy_get_from_map_buff(self):
        """
        Returns:
            int: Formation index.
        """
        image = self.image_crop(MAP_BUFF, copy=False)
        if TEMPLATE_FORMATION_2.match(image):
            buff = 'double_line'
        elif TEMPLATE_FORMATION_1.match(image):
            buff = 'line_ahead'
        elif TEMPLATE_FORMATION_3.match(image):
            buff = 'diamond'
        elif TEMPLATE_FORMATION_FANTASQUE.match(image):
            buff = 'fantasque'
        else:
            buff = 'unknown'

        logger.attr('Map_buff', buff)
        return buff

    def is_in_strategy_submarine_move(self):
        """
        Returns:
            bool:
        """
        return self.appear(SUBMARINE_MOVE_CONFIRM, offset=(20, 20))

    def strategy_submarine_move_enter(self, skip_first_screenshot=True):
        """
        Pages:
            in: STRATEGY_OPENED, SUBMARINE_MOVE_ENTER
            out: SUBMARINE_MOVE_CONFIRM
        """
        logger.info('Submarine move enter')
        while 1:
            if skip_first_screenshot:
                skip_first_screenshot = False
            else:
                self.device.screenshot()

            if self.appear(SUBMARINE_MOVE_ENTER, offset=200, interval=5):
                self.device.click(SUBMARINE_MOVE_ENTER)

            if self.appear(SUBMARINE_MOVE_CONFIRM, offset=(20, 20)):
                break

    def strategy_submarine_move_confirm(self, skip_first_screenshot=True):
        """
        Pages:
            in: SUBMARINE_MOVE_CONFIRM
            out: STRATEGY_OPENED, SUBMARINE_MOVE_ENTER
        """
        logger.info('Submarine move confirm')
        while 1:
            if skip_first_screenshot:
                skip_first_screenshot = False
            else:
                self.device.screenshot()

            if self.appear_then_click(SUBMARINE_MOVE_CONFIRM, offset=(20, 20), interval=5):
                pass
            if self.handle_popup_confirm('SUBMARINE_MOVE'):
                pass

            if self.appear(SUBMARINE_MOVE_ENTER, offset=200):
                break

    def strategy_submarine_move_cancel(self, skip_first_screenshot=True):
        """
        Pages:
            in: SUBMARINE_MOVE_CONFIRM
            out: STRATEGY_OPENED, SUBMARINE_MOVE_ENTER
        """
        logger.info('Submarine move cancel')
        while 1:
            if skip_first_screenshot:
                skip_first_screenshot = False
            else:
                self.device.screenshot()

            if self.appear_then_click(SUBMARINE_MOVE_CANCEL, offset=(20, 20), interval=5):
                pass
            if self.handle_popup_confirm('SUBMARINE_MOVE'):
                pass

            if self.appear(SUBMARINE_MOVE_ENTER, offset=200):
                break

    def is_in_strategy_mob_move(self):
        """
        Returns:
            bool:
        """
        return self.appear(MOB_MOVE_CANCEL, offset=(20, 20))

    def strategy_has_mob_move(self):
        """
        Pages:
            in: STRATEGY_OPENED
            out: STRATEGY_OPENED
        """
        if self.match_template_color(MOB_MOVE_ENTER, offset=MOB_MOVE_OFFSET):
            return True
        else:
            return False

    def strategy_mob_move_enter(self, skip_first_screenshot=True):
        """
        Pages:
            in: STRATEGY_OPENED, MOB_MOVE_ENTER
            out: MOB_MOVE_CANCEL
        """
        logger.info('Mob move enter')
        while 1:
            if skip_first_screenshot:
                skip_first_screenshot = False
            else:
                self.device.screenshot()

            if self.appear(MOB_MOVE_CANCEL, offset=(20, 20)):
                break

            if self.appear_then_click(MOB_MOVE_ENTER, offset=MOB_MOVE_OFFSET, interval=5):
                continue

    def strategy_mob_move_cancel(self, skip_first_screenshot=True):
        """
        Pages:
            in: MOB_MOVE_CANCEL
            out: STRATEGY_OPENED, MOB_MOVE_ENTER
        """
        logger.info('Mob move cancel')
        while 1:
            if skip_first_screenshot:
                skip_first_screenshot = False
            else:
                self.device.screenshot()

            if self.appear(MOB_MOVE_ENTER, offset=MOB_MOVE_OFFSET):
                break

            if self.appear_then_click(MOB_MOVE_CANCEL, offset=(20, 20), interval=5):
                continue

    def is_in_strategy_air_strike(self):
        return self.appear(AIR_STRIKE_CONFIRM, offset=(20, 20))

    def strategy_has_air_strike(self):
        """
        Pages:
            in: STRATEGY_OPENED
            out: STRATEGY_OPENED
        """
        if self.match_template_color(AIR_STRIKE_ENTER, offset=AIR_STRIKE_OFFSET):
            return True
        else:
            return False

    def strategy_air_strike_enter(self, skip_first_screenshot=True):
        """
        Pages:
            in: STRATEGY_OPENED, AIR_STRIKE_ENTER
            out: AIR_STRIKE_CONFIRM
        """
        logger.info('Air strike enter')
        for _ in self.loop(skip_first=skip_first_screenshot):
            if self.appear(AIR_STRIKE_CONFIRM, offset=(20, 20)):
                break
            if self.appear_then_click(AIR_STRIKE_ENTER, offset=AIR_STRIKE_OFFSET, interval=5):
                continue

    def strategy_air_strike_cancel(self, skip_first_screenshot=True):
        """
        Pages:
            in: AIR_STRIKE_CONFIRM
            out: STRATEGY_OPENED, AIR_STRIKE_ENTER
        """
        logger.info('Air strike cancel')
        for _ in self.loop(skip_first=skip_first_screenshot):
            if self.appear(AIR_STRIKE_ENTER, offset=AIR_STRIKE_OFFSET):
                break
            if self.appear_then_click(AIR_STRIKE_CANCEL, offset=(20, 20), interval=5):
                continue
