from module.base.timer import Timer
from module.base.utils import area_pad
from module.campaign.campaign_status import OCR_COIN
from module.handler.assets import LOGIN_ANNOUNCE
from module.logger import logger
from module.ocr.ocr import Digit
from module.shipyard.ui_globals import *
from module.ui.assets import SHIPYARD_CHECK
from module.ui.page import page_main_white
from module.ui.ui import UI


class ShipyardUI(UI):
    def _shipyard_cannot_strengthen(self):
        """
        Shorthand for appear if a ship can no longer
        be strengthened either in 'DEV' or 'FATE'
        interface

        Returns:
            bool if appear
        """
        if self.appear(SHIPYARD_PROGRESS_DEV, offset=(20, 20)) \
                or self.appear(SHIPYARD_PROGRESS_FATE, offset=(20, 20)) \
                or self.appear(SHIPYARD_LEVEL_NOT_ENOUGH_FATE, offset=(20, 20)) \
                or self.appear(SHIPYARD_LEVEL_NOT_ENOUGH_DEV, offset=(20, 20)):
            logger.info('Ship at full strength for current level, '
                        'no more BPs can be consumed')
            return True
        return False

    def _shipyard_get_append(self):
        """
        Shorthand to get the appropriate append/post-fix

        Returns:
            string 'FATE' or 'DEV'
        """
        if self.appear(SHIPYARD_IN_FATE, offset=(20, 20)):
            return 'FATE'
        else:
            return 'DEV'

    def _shipyard_get_total(self):
        """
        Retrieve read total value
        in current game screen; dynamic
        UI varies between PR season

        Returns:
            Button, Button, int (ocr read value)
        """
        # Game UI is messy here. Situation varies with DEV/FATE and MAX button.
        # Having a MAX button is like:
        # | - |   0   | + | | MAX |
        # Not having a MAX button is like:
        # | - |       0       | + |
        # Here make a dynamic detection, and produce new ocr area.
        append = self._shipyard_get_append()
        ocr = globals()[f'OCR_SHIPYARD_TOTAL_{append}']
        minus = globals()[f'SHIPYARD_MINUS_{append}']
        plus = globals()[f'SHIPYARD_PLUS_{append}']
        self.wait_until_appear(minus, offset=(20, 20), skip_first_screenshot=True)
        self.wait_until_appear(plus, offset=(150, 20), skip_first_screenshot=True)
        area = ocr.buttons[0]
        ocr.buttons = [(minus.button[2] + 3, area[1], plus.button[0] - 3, area[3])]

        return plus, minus, ocr.ocr(self.device.image)

    def _shipyard_prepare(self, portrait, count, skip_first_screenshot=True):
        """
        Set the BP quantity up to the current enhancement limit.

        Returns:
            int: Remaining BPs, or None if the ship or quantity cannot be verified.
        """
        if count <= 0:
            logger.warning(f'Invalid blueprint count: {count}')
            return None

        for attempt in range(4):
            if attempt or not skip_first_screenshot:
                self.device.screenshot()

            plus, minus, current = self._shipyard_get_total()
            # Looking for the +/- buttons can refresh the screenshot.
            _, selected = portrait.locate(self.device.image)
            if not selected:
                logger.warning(f'Cannot confirm {portrait.name}, abort blueprint use')
                return None
            if current == count:
                logger.info(f'Capable of consuming all {count} BPs')
                return 0
            if attempt == 3:
                # Only confirm the amount seen after the last adjustment.
                if 0 < current < count:
                    logger.info(f'Capable of consuming at most {current} of the {count} BPs')
                    return count - current
                logger.warning(f'Cannot confirm BP quantity: {current} of {count}')
                return None

            diff = count - current
            button = plus if diff > 0 else minus
            self.device.multi_click(button, n=abs(diff), interval=(0.3, 0.5))
            self.device.sleep((0.3, 0.5))

    def _shipyard_get_bp_count(self, button):
        """Read the BP count below the selected portrait."""
        count = button.crop((136, 81, 181, 111), name='OCR_BP_COUNT')
        return Digit(count, letter=(255, 247, 247)).ocr(self.device.image)

    def _shipyard_in_ui(self):
        """
        Returns:
            bool whether in appropriate shipyard ui area
        """
        if self.appear(SHIPYARD_CHECK, offset=(20, 20)):
            return True
        if self.appear(SHIPYARD_IN_DEV, offset=(20, 20)):
            return True
        if self.appear(SHIPYARD_IN_FATE, offset=(20, 20)):
            return True

        return False

    def _shipyard_set_series(self, series=1, skip_first_screenshot=True):
        """
        Args:
            series (int): Target research series to set view
            skip_first_screenshot (bool):

        Returns:
            bool whether successful
        """
        # Base Case
        if series <= 0 or series > len(SHIPYARD_SERIES_GRID.buttons):
            logger.warning(f'Research Series {series} is not selectable')
            return False

        self.ui_click(SHIPYARD_SERIES_SELECT_ENTER, appear_button=self._shipyard_in_ui,
                      check_button=SHIPYARD_SERIES_SELECT_CHECK,
                      skip_first_screenshot=skip_first_screenshot)
        series_button = SHIPYARD_SERIES_GRID.buttons[series - 1]
        self.ui_click(series_button, appear_button=SHIPYARD_SERIES_SELECT_CHECK,
                      check_button=self._shipyard_in_ui,
                      skip_first_screenshot=skip_first_screenshot)

        return True

    def _shipyard_select_ship(self, portrait):
        """Follow the target across slot changes and wait for the detail panel."""
        click_timer = Timer(2, count=4)
        confirm_timer = Timer(1.5, count=3)
        previous = None
        for image in self.loop(timeout=Timer(10, count=10)):
            button, selected = portrait.locate(image)
            if button is None or not self._shipyard_in_ui():
                previous = None
                continue

            if selected:
                if previous != button:
                    confirm_timer.reset()
                    previous = button
                elif confirm_timer.reached():
                    logger.info(f'Selected {portrait.name} at {button}')
                    return True
                continue

            previous = None
            if click_timer.reached_and_reset():
                logger.info(f'Select {portrait.name} at {button}')
                self.device.click(button)

        logger.warning(f'Cannot confirm selected portrait {portrait.name}, skip')
        return False

    def shipyard_set_focus(self, portrait, skip_first_screenshot=True):
        # The shipyard can appear before the current series' portraits finish loading.
        for image in self.loop(skip_first=skip_first_screenshot, timeout=Timer(0.5, count=2)):
            button, _ = portrait.locate(image)
            if button is not None:
                break
        else:
            if not self._shipyard_set_series(portrait.series):
                return False

        return self._shipyard_select_ship(portrait)

    def _shipyard_get_ship(self, skip_first_screenshot=True):
        """
        Handles screen transitions to get the completely
        researched ship

        Args:
            skip_first_screenshot (bool):
        """
        from module.combat.assets import GET_SHIP

        confirm_timer = Timer(1, count=2).start()
        while 1:
            if skip_first_screenshot:
                skip_first_screenshot = False
            else:
                self.device.screenshot()

            if self.appear_then_click(SHIPYARD_RESEARCH_COMPLETE,
                                      interval=1, offset=(20, 20)):
                confirm_timer.reset()
                continue

            if self.story_skip():
                confirm_timer.reset()
                continue

            if self.appear_then_click(GET_SHIP, offset=(20, 20), interval=1):
                confirm_timer.reset()
                continue

            if self.handle_popup_confirm('LOCK_SHIP'):
                confirm_timer.reset()
                continue

            # The newly focused ship after a reorder may have no DEV panel.
            if self._shipyard_in_ui() and not self.appear(SHIPYARD_RESEARCH_COMPLETE, offset=(20, 20)):
                if confirm_timer.reached():
                    break
            else:
                confirm_timer.reset()

    def _shipyard_buy_confirm(self, text, skip_first_screenshot=True):
        """
        Handles screen transitions to use/buy BPs

        Args:
            text (str): for handle_popup_confirm
            skip_first_screenshot (bool):
        """
        success = False
        append = self._shipyard_get_append()
        button = globals()[f'SHIPYARD_CONFIRM_{append}']
        ocr_timer = Timer(10, count=10).start()
        confirm_timer = Timer(1, count=2).start()
        self.interval_clear(button)

        while 1:
            if skip_first_screenshot:
                skip_first_screenshot = False
            else:
                self.device.screenshot()

            if ocr_timer.reached():
                logger.warning('Failed to detect for normal exit routine, resort to OCR check')
                _, _, current = self._shipyard_get_total()
                if not current:
                    logger.info('Confirm action has completed, setting flag for exit')
                    self.interval_reset(button)
                    success = True
                ocr_timer.reset()
                continue

            if self.appear_then_click(button, offset=(20, 20), interval=3):
                continue

            if self.handle_popup_confirm(text):
                self.interval_reset(button)
                ocr_timer.reset()
                confirm_timer.reset()
                continue

            if self.story_skip():
                self.interval_reset(button)
                success = True
                ocr_timer.reset()
                confirm_timer.reset()
                continue

            if self.handle_info_bar():
                self.interval_reset(button)
                success = True
                ocr_timer.reset()
                confirm_timer.reset()
                continue

            # A popup of FATE info shows when ship DEV finished entering FATE
            if self.appear_then_click(LOGIN_ANNOUNCE, offset=area_pad((-300, 127, -300, 127), pad=-50), interval=3):
                self.interval_reset(button)
                success = True
                ocr_timer.reset()
                confirm_timer.reset()
                continue

            # End
            if success and self._shipyard_in_ui():
                if confirm_timer.reached():
                    break
            else:
                confirm_timer.reset()

    def _shipyard_buy_enter(self, portrait):
        """Return the portrait button only if the target is still selected."""
        if self.appear(SHIPYARD_RESEARCH_INCOMPLETE, offset=(20, 20)) \
                or self.appear(SHIPYARD_RESEARCH_IN_PROGRESS, offset=(20, 20)):
            logger.warning('Cannot enter buy interface, focused '
                           'ship has not yet been fully researched')
            return None

        if self.appear(SHIPYARD_RESEARCH_COMPLETE, offset=(20, 20)):
            self._shipyard_get_ship()
            # Claiming a ship can reorder the bottom row.
            if not self._shipyard_select_ship(portrait):
                return None

        if self.appear(SHIPYARD_GO_FATE, offset=(20, 20)):
            self.device.click(SHIPYARD_GO_FATE)
            self.wait_until_appear(SHIPYARD_IN_FATE, offset=(20, 20))

        button, selected = portrait.locate(self.device.image)
        if not selected:
            logger.warning(f'Lost selection of {portrait.name}, skip')
            return None
        if self._shipyard_cannot_strengthen():
            return None
        # A locked ship can have a selectable portrait but no enhancement UI.
        if not (self.appear(SHIPYARD_CONFIRM_DEV, offset=(20, 20))
                or self.appear(SHIPYARD_CONFIRM_FATE, offset=(20, 20))):
            logger.warning(f'No enhancement controls for {portrait.name}, skip')
            return None
        return button

    def _shipyard_get_coin(self):
        """
        Returns:
            int: Coin amount
        """
        if self.ui_page_appear(page_main_white):
            return MAIN_OCR_COIN.ocr(self.device.image)
        else:
            return OCR_COIN.ocr(self.device.image)
