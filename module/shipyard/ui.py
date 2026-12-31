from module.base.timer import Timer
from module.base.utils import area_pad
from module.handler.assets import LOGIN_ANNOUNCE, POPUP_CANCEL
from module.logger import logger
from module.shipyard.portrait import SHIPYARD_SHIPS, find_shipyard_portrait
from module.shipyard.ui_globals import *
from module.ui.assets import SHIPYARD_CHECK
from module.ui.ui import UI


class ShipyardUI(UI):
    def _shipyard_cannot_strengthen(self):
        """Check the level and enhancement limits, including the selection preview.

        Returns:
            bool: True at the current limit, False if no limit is shown.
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
        """Locate both buttons and read the quantity on the same frame.

        Returns:
            tuple: Plus button, minus button and selected quantity, or None for an unreadable quantity.
        """
        append = self._shipyard_get_append()
        ocr = globals()[f'OCR_SHIPYARD_TOTAL_{append}']
        minus = globals()[f'SHIPYARD_MINUS_{append}']
        plus = globals()[f'SHIPYARD_PLUS_{append}']
        # The buttons move when MAX appears.
        if not self.appear(minus, offset=(20, 20)) or not self.appear(plus, offset=(150, 20)):
            return plus, minus, None
        area = ocr.buttons[0]
        ocr.buttons = [(minus.button[2] + 3, area[1], plus.button[0] - 3, area[3])]
        return plus, minus, ocr.ocr(self.device.image)

    def _shipyard_prepare(self, count, skip_first_screenshot=True):
        """Set the blueprint quantity to the requested count or the available maximum.

        Args:
            count (int): Number of blueprints to use or buy.
            skip_first_screenshot (bool): Reuse the current image on the first iteration.

        Returns:
            int: Requested count if reached, otherwise the highest selectable count (possibly zero).
        """
        retry = Timer(1, count=2)
        previous = None
        unchanged = 0
        for _ in self.loop(skip_first=skip_first_screenshot):
            plus, minus, current = self._shipyard_get_total()
            if current is None:
                continue

            if current == count:
                return count
            if current < count and self._shipyard_cannot_strengthen():
                return current
            if not retry.reached():
                continue

            # A coin limit has no indicator. Retry + once to rule out a missed tap.
            unchanged = unchanged + 1 if current == previous else 0
            if current < count and unchanged >= 2:
                return current
            previous = current

            # Start with at most ten taps for large inventories and recheck as the count grows.
            button = plus if current < count else minus
            clicks = 1 if unchanged else min(abs(count - current), current + 10)
            self.device.multi_click(button, n=clicks, interval=(0.3, 0.5))
            retry.reset()

    def _shipyard_get_bp_count(self):
        """Read the BP count below the selected portrait.

        Returns:
            int: Number of blueprints in inventory.
        """
        area = self._shipyard_selected_slot.crop((136, 81, 181, 111), name='OCR_BP_COUNT')
        ocr = ShipyardTotal(area, letter=(255, 247, 247))
        for image in self.loop():
            count = ocr.ocr(image)
            if count is not None:
                return count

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
                      additional=self._shipyard_handle_fate_help,
                      skip_first_screenshot=skip_first_screenshot)

        return True

    def _shipyard_select_ship(self, ship_name):
        """Select a portrait in the current series and wait for its slot to settle.

        Even locked ships can be selected in the portrait row.

        Args:
            ship_name (str): Ship name from the shipyard settings.

        Returns:
            bool: True when the target stays selected, False for an unknown ship.
        """
        self._shipyard_selected_slot = None
        if ship_name not in SHIPYARD_SHIPS:
            return False

        click_timer = Timer(2, count=4)
        confirm_timer = Timer(1.5, count=3)
        previous = None
        for image in self.loop():
            if self._shipyard_handle_fate_help():
                previous = None
                continue
            button, selected = find_shipyard_portrait(image, ship_name)
            if button is None or not self._shipyard_in_ui():
                previous = None
                continue

            if selected:
                if previous != button:
                    confirm_timer.reset()
                    previous = button
                elif confirm_timer.reached():
                    logger.info(f'Selected {ship_name} at {button}')
                    self._shipyard_selected_slot = button
                    return True
                continue

            previous = None
            if click_timer.reached_and_reset():
                logger.info(f'Select {ship_name} at {button}')
                self.device.click(button)

    def shipyard_set_focus(self, ship_name, skip_first_screenshot=True):
        """Select the series and prepare the target ship for blueprint use.

        Claim the ship if research is complete. After a claim, select the
        portrait again because its slot can change.

        Args:
            ship_name (str): Ship name from the shipyard settings.
            skip_first_screenshot (bool): Reuse the current image when opening the series menu.

        Returns:
            bool: True when the target is selected and researched, False if
                unavailable, locked or unfinished.
        """
        _, series = SHIPYARD_SHIPS.get(ship_name, (None, None))
        if series is None or not self._shipyard_set_series(series, skip_first_screenshot=skip_first_screenshot):
            return False
        if not self._shipyard_select_ship(ship_name):
            return False
        if self.appear(SHIPYARD_RESEARCH_COMPLETE, offset=(20, 20)):
            self._shipyard_get_ship()
            if not self._shipyard_select_ship(ship_name):
                return False

        if self.appear(SHIPYARD_RESEARCH_LOCKED, offset=(20, 20)) \
                or self.appear(SHIPYARD_RESEARCH_INCOMPLETE, offset=(20, 20)) \
                or self.appear(SHIPYARD_RESEARCH_IN_PROGRESS, offset=(20, 20)):
            logger.warning(f'{ship_name} has not yet been fully researched')
            return False
        return True

    def _shipyard_get_ship(self, skip_first_screenshot=True):
        """Claim a researched ship and wait for the shipyard to return.

        Args:
            skip_first_screenshot (bool): Reuse the current image on the first iteration.
        """
        from module.combat.assets import GET_SHIP

        confirm_timer = Timer(1, count=2)
        for _ in self.loop(skip_first=skip_first_screenshot):
            if self.match_template_color(SHIPYARD_CONFIRM_DEV):
                if confirm_timer.start().reached():
                    return
                continue
            confirm_timer.clear()

            # The client calls the skin projection tutorial PHANTOM_HELP.
            # Switch back to development after the last hint closes.
            if self.appear_then_click(SHIPYARD_PHANTOM_NEXT, offset=(40, 150), interval=1):
                continue
            if self.appear(SHIPYARD_PHANTOM_HELP, offset=(5, 5), interval=1) \
                    or self.match_template_color(SHIPYARD_PHANTOM_SWITCH, offset=(2, 2), interval=1):
                self.device.click(SHIPYARD_PHANTOM_SWITCH)
                continue

            if self.appear_then_click(SHIPYARD_RESEARCH_COMPLETE, interval=1, offset=(20, 20)):
                continue
            if self.story_skip():
                continue
            if self.appear_then_click(GET_SHIP, offset=(20, 20), interval=1):
                continue
            if self.handle_popup_confirm('LOCK_SHIP'):
                continue

    def _shipyard_handle_fate_help(self):
        if self.story_skip():
            return True
        # FATE help reuses the login announcement's close button at a different position.
        return self.appear_then_click(LOGIN_ANNOUNCE, offset=area_pad((-300, 127, -300, 127), pad=-50), interval=3)

    def _shipyard_buy_confirm(self, selected, text):
        """Wait for the quantity to reset or for DEV to unlock FATE.

        Args:
            selected (int): Quantity shown before submitting.
            text (str): BP_BUY for a coin purchase, BP_USE for owned blueprints.
        """
        buy = text == 'BP_BUY'
        stage = self._shipyard_get_append()
        button = globals()[f'SHIPYARD_CONFIRM_{stage}']
        confirmed = False
        stable = Timer(1, count=2)
        for _ in self.loop():
            # The purchase dialog can also match the FATE help close button.
            if buy and self.appear(POPUP_CANCEL, offset=self._popup_offset):
                if self.handle_popup_confirm(text):
                    confirmed = True
                stable.clear()
                continue
            if self._shipyard_handle_fate_help():
                stable.clear()
                continue
            if not self._shipyard_in_ui() or self.info_bar_count():
                stable.clear()
                continue

            unlocked = stage == 'DEV' and self.appear(SHIPYARD_GO_FATE, offset=(20, 20))
            current = None if unlocked else self._shipyard_get_total()[2]
            if (not buy or confirmed) and (unlocked or current == 0):
                if stable.start().reached():
                    return
                continue
            stable.clear()
            if not confirmed and current == selected:
                if self.appear_then_click(button, offset=(20, 20), interval=3):
                    continue

    def _shipyard_buy_enter(self, stage):
        """Open the requested enhancement panel if available.

        Args:
            stage (str): DEV or FATE.

        Returns:
            bool: True if this stage accepts blueprints, False if unavailable or completed.
        """
        if self.appear(SHIPYARD_GO_FATE, offset=(20, 20)):
            if stage == 'DEV':
                return False
            self.ui_click(SHIPYARD_GO_FATE, check_button=SHIPYARD_IN_FATE, offset=(20, 20),
                          additional=self._shipyard_handle_fate_help, retry_wait=2, skip_first_screenshot=True)

        if stage != self._shipyard_get_append():
            return False
        button = globals()[f'SHIPYARD_CONFIRM_{stage}']
        return self.appear(button, offset=(20, 20)) and not self._shipyard_cannot_strengthen()
