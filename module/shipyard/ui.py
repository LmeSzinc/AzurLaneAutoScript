from module.base.timer import Timer
from module.base.utils import area_pad
from module.handler.assets import LOGIN_ANNOUNCE, POPUP_CANCEL
from module.logger import logger
from module.ocr.ocr import Digit
from module.shipyard.ui_globals import *
from module.ui.assets import SHIPYARD_CHECK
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
            Button, Button, int or None if the controls are not ready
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
        if not self.appear(minus, offset=(20, 20)) or not self.appear(plus, offset=(150, 20)):
            return plus, minus, None
        area = ocr.buttons[0]
        ocr.buttons = [(minus.button[2] + 3, area[1], plus.button[0] - 3, area[3])]

        return plus, minus, ocr.ocr(self.device.image)

    def _shipyard_prepare(self, portrait, count, skip_first_screenshot=True):
        """
        Set the BP quantity up to the current enhancement limit.

        Returns:
            int: Selected BPs, or None if the ship or quantity cannot be verified.
        """
        if count <= 0:
            logger.warning(f'Invalid blueprint count: {count}')
            return None

        previous = None
        timeout = Timer(3, count=6)
        for image in self.loop(skip_first=skip_first_screenshot, timeout=timeout):
            plus, minus, current = self._shipyard_get_total()
            if current is None:
                continue
            _, selected = portrait.locate(image)
            if not selected:
                logger.warning(f'Cannot confirm {portrait.name}, abort blueprint use')
                return None
            if current == count:
                return current
            if current < count and (current == previous or (current and self._shipyard_cannot_strengthen())):
                logger.info(f'Selected {current} of {count} BPs')
                return current

            diff = count - current
            if previous is not None and abs(diff) >= abs(count - previous):
                break
            previous = current
            button = plus if diff > 0 else minus
            # Start small when the balance may be exhausted, then double the selection.
            clicks = min(diff, max(2, current)) if diff > 0 else -diff
            self.device.multi_click(button, n=clicks, interval=(0.3, 0.5))
            self.device.sleep((0.3, 0.5))
            timeout.reset()

        logger.warning(f'Cannot confirm BP quantity for {portrait.name}')
        return None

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

    def _shipyard_buy_confirm(self, portrait, text):
        """Submit once and wait for the selection to reset or DEV to unlock FATE."""
        append = self._shipyard_get_append()
        button = globals()[f'SHIPYARD_CONFIRM_{append}']
        if not self.appear_then_click(button, offset=(20, 20)):
            return False

        # Owned BPs are used immediately. Buying requires a second confirmation.
        submitted = text == 'BP_USE'
        timeout = Timer(10, count=10)
        confirm_timer = Timer(1, count=2).start()
        for image in self.loop(skip_first=False, timeout=timeout):
            if not submitted:
                if self.handle_popup_confirm(text):
                    submitted = True
                    timeout.reset()
                confirm_timer.reset()
                continue

            if self.story_skip():
                timeout.reset()
                confirm_timer.reset()
                continue

            # The purchase popup can also match the FATE help window's close button.
            if self.appear(POPUP_CANCEL, offset=self._popup_offset) or self.info_bar_count():
                confirm_timer.reset()
                continue

            if self.appear_then_click(LOGIN_ANNOUNCE, offset=area_pad((-300, 127, -300, 127), pad=-50), interval=3):
                timeout.reset()
                confirm_timer.reset()
                continue

            # A rejected purchase can leave the original amount selected, even after a toast.
            if self._shipyard_in_ui() and (self.appear(SHIPYARD_GO_FATE, offset=(20, 20))
                                           or self._shipyard_get_total()[2] == 0):
                if confirm_timer.reached():
                    _, selected = portrait.locate(image)
                    if not selected:
                        logger.warning(f'Lost selection of {portrait.name}, skip')
                        return False
                    return True
            else:
                confirm_timer.reset()

        logger.warning(f'Could not confirm {text} for {portrait.name}, stop')
        return False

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
