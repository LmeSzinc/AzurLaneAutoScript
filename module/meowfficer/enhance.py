from module.base.button import Button, ButtonGrid
from module.base.timer import Timer
from module.logger import logger
from module.meowfficer.assets import *
from module.meowfficer.base import MeowfficerBase
from module.meowfficer.buy import MEOWFFICER_COINS
from module.ocr.ocr import Digit, DigitCounter
from module.ui.assets import MEOWFFICER_GOTO_DORMMENU
from module.ui.page import page_meowfficer
from module.ui.scroll import Scroll

MAX_ENHANCE_INDEX = 200
MEOWFFICER_LIST_SCROLL = Scroll(
    area=(1246, 138, 1256, 546), color=(254, 218, 101), is_vertical=True,
    name='MEOWFFICER_LIST_SCROLL')
MEOWFFICER_ENHANCE_CAPACITY = DigitCounter(
    OCR_MEOWFFICER_CAPACITY, letter=(131, 121, 123), threshold=64)

# Cat Lodge 4-column inventory grid geometry (1280x720)
_GRID_COL_X = (806, 936, 1066, 1196)
_GRID_ROW0_Y = 198.0
_GRID_ROW_H = 148.0
_GRID_BOTTOM_PAD = 16.0
_GRID_SAFE_Y_MIN = 158
_GRID_SAFE_Y_MAX = 516

MEOWFFICER_SELECT_GRID = ButtonGrid(
    origin=(751, 237), delta=(130, 147), button_shape=(70, 20), grid_shape=(4, 3),
    name='MEOWFFICER_SELECT_GRID')
MEOWFFICER_FEED_GRID = ButtonGrid(
    origin=(783, 189), delta=(130, 148), button_shape=(46, 46), grid_shape=(4, 3),
    name='MEOWFFICER_FEED_GRID')
MEOWFICER_FEED_LEVEL_GRID = ButtonGrid(
    origin=(738, 211), delta=(130, 148), button_shape=(20, 22), grid_shape=(4, 3),
    name='MEOWFFICER_FEED_LEVEL_GRID')
MEOWFFICER_FEED = DigitCounter(OCR_MEOWFFICER_FEED, letter=(131, 121, 123), threshold=64)


class MeowfficerLevelOcr(Digit):
    def __init__(self, buttons, lang='azur_lane', letter=(255, 255, 255), threshold=128, alphabet='0123456789IDSLV',
                 name=None):
        super().__init__(buttons, lang=lang, letter=letter, threshold=threshold, alphabet=alphabet, name=name)

    def after_process(self, result):
        result = result.replace('L', '').replace('V', '').replace('.', '')
        return super().after_process(result)


OCR_MEOWFFICER_ENHANCE_LEVEL = MeowfficerLevelOcr(OCR_MEOWFFICER_ENHANCE_LEVEL, name='OCR_MEOWFFICER_ENHANCE_LEVEL')


class MeowfficerEnhance(MeowfficerBase):
    def _get_lodge_total_count(self):
        """
        Read current Meowfficer count from OCR_MEOWFFICER_CAPACITY (e.g. `26/40` -> 26).

        Returns:
            int: Current Meowfficer count, falling back to 12 if OCR fails.
        """
        current, _, total = MEOWFFICER_ENHANCE_CAPACITY.ocr(self.device.image)
        if total <= 0 or current <= 0:
            return 12
        return current

    @staticmethod
    def _compute_scroll_and_grid_pos(slot_index, total_cats):
        """
        Map a 1-based slot index (1..200) in the 4-column Cat Lodge list to
        (scroll_position in [0.0, 1.0], visible_col in 0..3, visible_row in 0..2).
        """
        idx0 = max(0, slot_index - 1)
        col = idx0 % 4
        target_row = idx0 // 4
        total_rows = max(3, (max(total_cats, slot_index) + 3) // 4)

        if total_rows <= 3 or target_row < 3:
            return 0.0, col, min(target_row, 2)

        max_top_row = total_rows - 3
        if target_row >= total_rows - 1:
            top_row = max_top_row
            vis_row = 2
        elif target_row == total_rows - 2:
            top_row = max_top_row
            vis_row = 1
        else:
            top_row = min(max_top_row, max(0, target_row - 1))
            vis_row = target_row - top_row

        scroll_pos = round(top_row / max_top_row, 3) if max_top_row > 0 else 0.0
        return scroll_pos, col, max(0, min(vis_row, 2))

    @staticmethod
    def _predict_row_center_y(target_row, total_rows, actual_scroll):
        """
        Compute the exact on-screen Y center of `target_row` from the live measured
        scrollbar position `actual_scroll` so Scroll.set +/-0.05 tolerance cannot cause
        off-by-one row clicks.
        """
        if total_rows <= 3:
            return _GRID_ROW0_Y + target_row * _GRID_ROW_H
        s_norm = max(0.0, min(1.0, (actual_scroll - 0.01) / 0.98))
        scroll_span = (total_rows - 3) * _GRID_ROW_H + _GRID_BOTTOM_PAD
        return _GRID_ROW0_Y + target_row * _GRID_ROW_H - s_norm * scroll_span

    def _is_slot_selected_at(self, cx, cy):
        """
        Confirm selection for a dynamically positioned card at `(cx, cy)` by checking
        the bright yellow dashed selection ring across its name pill (clamped above y=548).
        """
        y1 = max(140, int(cy) + 36)
        y2 = min(548, int(cy) + 58)
        if y2 - y1 < 10:
            return False
        box = (max(730, int(cx) - 45), y1, min(1245, int(cx) + 45), y2)
        btn = Button(area=box, color=(255, 224, 132), button=box, name='MEOWFFICER_SELECT_DYNAMIC')
        return self.image_color_count(btn, color=(255, 224, 132), threshold=35, count=40)

    def _meow_select(self, skip_first_screenshot=True, total_cats=None):
        """
        Select the target meowfficer in the Cat Lodge list.
        Supports slots 1..12 directly and slots >12 via dynamic scrollbar position
        feedback (`cal_position` -> linear pixel Y projection).

        Args:
            skip_first_screenshot (bool):
            total_cats (int): Optional pre-read Cat Lodge count.
        """
        slot_index = self.config.MeowfficerTrain_EnhanceIndex
        if total_cats is None:
            total_cats = self._get_lodge_total_count()

        scroll_pos, x, y = self._compute_scroll_and_grid_pos(slot_index, total_cats)
        target_row = max(0, slot_index - 1) // 4
        total_rows = max(3, (max(total_cats, slot_index) + 3) // 4)

        if MEOWFFICER_LIST_SCROLL.appear(self):
            if scroll_pos <= 0.0:
                if not MEOWFFICER_LIST_SCROLL.at_top(self):
                    MEOWFFICER_LIST_SCROLL.set_top(main=self, skip_first_screenshot=skip_first_screenshot)
                    skip_first_screenshot = True
            else:
                if scroll_pos >= 0.99:
                    if not MEOWFFICER_LIST_SCROLL.at_bottom(self):
                        MEOWFFICER_LIST_SCROLL.set_bottom(main=self, skip_first_screenshot=skip_first_screenshot)
                        skip_first_screenshot = True
                else:
                    cur_scroll = MEOWFFICER_LIST_SCROLL.cal_position(self)
                    cur_y = self._predict_row_center_y(target_row, total_rows, cur_scroll)
                    if not (_GRID_SAFE_Y_MIN <= cur_y <= _GRID_SAFE_Y_MAX):
                        MEOWFFICER_LIST_SCROLL.set(scroll_pos, main=self, skip_first_screenshot=skip_first_screenshot)
                        skip_first_screenshot = True

                # Measure actual scrollbar position and compute exact on-screen Y
                self.device.screenshot()
                actual_scroll = MEOWFFICER_LIST_SCROLL.cal_position(self)
                pred_y = self._predict_row_center_y(target_row, total_rows, actual_scroll)
                if not (_GRID_SAFE_Y_MIN <= pred_y <= _GRID_SAFE_Y_MAX):
                    scroll_span = max(1.0, (total_rows - 3) * _GRID_ROW_H + _GRID_BOTTOM_PAD)
                    ideal_s = (_GRID_ROW0_Y + target_row * _GRID_ROW_H - 346.0) / scroll_span
                    ideal_s = max(0.0, min(1.0, ideal_s))
                    MEOWFFICER_LIST_SCROLL.set(ideal_s, main=self, skip_first_screenshot=True)
                    self.device.screenshot()
                    actual_scroll = MEOWFFICER_LIST_SCROLL.cal_position(self)
                    pred_y = self._predict_row_center_y(target_row, total_rows, actual_scroll)

                cx = _GRID_COL_X[x]
                cy = int(max(_GRID_SAFE_Y_MIN, min(_GRID_SAFE_Y_MAX, round(pred_y - 6))))
                click_btn = Button(
                    area=(cx - 18, cy - 18, cx + 18, cy + 18),
                    color=(),
                    button=(cx - 18, cy - 18, cx + 18, cy + 18),
                    name=f'MEOWFFICER_FEED_SLOT_{slot_index}',
                )
                click_timer = Timer(3, count=6)
                while 1:
                    if skip_first_screenshot:
                        skip_first_screenshot = False
                    else:
                        self.device.screenshot()

                    if self.meow_additional():
                        click_timer.reset()
                        continue

                    if self._is_slot_selected_at(cx, round(pred_y)):
                        return

                    if click_timer.reached():
                        self.device.click(click_btn)
                        click_timer.reset()

        # Must confirm selected
        # Dotted yellow/white circle
        # around target meowfficer
        click_timer = Timer(3, count=6)
        while 1:
            if skip_first_screenshot:
                skip_first_screenshot = False
            else:
                self.device.screenshot()

            if self.meow_additional():
                click_timer.reset()
                continue

            if self.image_color_count(MEOWFFICER_SELECT_GRID[x, y], color=(255, 255, 255), threshold=9, count=100):
                break

            if click_timer.reached():
                self.device.click(MEOWFFICER_FEED_GRID[x, y])
                click_timer.reset()

    def meow_feed_scan(self):
        """
        Scan for meowfficers that can be fed
        according to the MEOWFFICER_FEED_GRID (4x3)
        into target meowfficer for enhancement
        Ensure through green check mark appearance
        after click

        Pages:
            in: MEOWFFICER_FEED
            out: MEOWFFICER_FEED

        Returns:
            list(Button)
        """
        clickable = []

        # Reset invalid value of MeowfficerTrain_MaxFeedLevel
        # it can work without this code, just for rigor
        reset_max_feed_level = -1
        if self.config.MeowfficerTrain_MaxFeedLevel < 1:
            reset_max_feed_level = 1
        elif self.config.MeowfficerTrain_MaxFeedLevel > 30:
            reset_max_feed_level = 30

        if -1 != reset_max_feed_level:
            logger.warning(f"Condition '1 <= MeowfficerTrain_MaxFeedLevel <= 30' needs to be satisfied, "
                           f'now MeowfficerTrain_MaxFeedLevel is {self.config.MeowfficerTrain_MaxFeedLevel}, '
                           f'reset to {reset_max_feed_level}')
            self.config.MeowfficerTrain_MaxFeedLevel = reset_max_feed_level

        # Get all the cat levels ready for enhance
        feed_level_list = Digit(MEOWFICER_FEED_LEVEL_GRID.buttons, letter=(49, 48, 49),
                                name='FEED_MEOWFFICER_LEVEL').ocr(self.device.image)

        for index, (button, level) in enumerate(zip(MEOWFFICER_FEED_GRID.buttons, feed_level_list)):
            # Exit if 11th button; no need to validate as not
            # possible to click beyond this point
            if index >= 10:
                break

            # Exit if button is empty slot
            if self.image_color_count(button, color=(231, 223, 221), threshold=20, count=450):
                break

            # Continue onto next if button
            # already selected (green check mark)
            if self.image_color_count(button, color=(95, 229, 108), threshold=30, count=150):
                continue

            # Continue onto next If the target Meowfficer's level
            # is greater than the maximum feed level set
            if level > self.config.MeowfficerTrain_MaxFeedLevel:
                continue

            # Neither base case, so presume
            # button is clickable
            clickable.append(button)

        logger.info(f'Total feed material found: {len(clickable)}')
        return clickable

    def meow_feed_select(self):
        """
        Click and confirm the meowfficers that
        can be used as feed to enhance the target
        meowfficer

        Pages:
            in: MEOWFFICER_FEED
            out: MEOWFFICER_ENHANCE

        Returns:
            int: non-zero positive, some selected
                 zero, none selected
        """
        self.interval_clear([
            MEOWFFICER_FEED_CONFIRM,
            MEOWFFICER_FEED_CANCEL,
            MEOWFFICER_ENHANCE_CONFIRM
        ])
        current = 0
        retry = Timer(1, count=2)
        skip_first_screenshot = True

        while 1:
            if skip_first_screenshot:
                skip_first_screenshot = False
            else:
                self.device.screenshot()

            # Exit if maximum clicked
            current, remain, total = MEOWFFICER_FEED.ocr(self.device.image)
            if not remain:
                break

            # Scan for feed, exit if none
            buttons = self.meow_feed_scan()
            if not len(buttons):
                break

            # Else click each button to
            # apply green check mark
            # Sleep for stable image
            if retry.reached():
                for button in buttons:
                    self.device.click(button)
                retry.reset()

        # Use current to pass appropriate button for ui_click
        # route back to MEOWFFICER_ENHANCE
        if current:
            logger.info(f'Confirm selected feed material, total: {current} / 10')
            self.ui_click(MEOWFFICER_FEED_CONFIRM, check_button=MEOWFFICER_ENHANCE_CONFIRM,
                          offset=(20, 20), skip_first_screenshot=True)
        else:
            logger.info('Lack of feed material to complete enhancement, cancelling')
            self.ui_click(MEOWFFICER_FEED_CANCEL, check_button=MEOWFFICER_ENHANCE_CONFIRM,
                          offset=(10, 10), skip_first_screenshot=True)
        return current

    def meow_feed_enter(self, skip_first_screenshot=True):
        """
        Args:
            skip_first_screenshot:

        Returns:
            bool: If success. False if failed,
                probably because the meowfficer
                to enhance has reached LV.30

        Pages:
            in: MEOWFFICER_FEED_ENTER
            out: MEOWFFICER_FEED_CONFIRM if success
                 MEOWFFICER_FEED_ENTER if failed
        """
        click_count = 0
        confirm_timer = Timer(3, count=6).start()
        while 1:
            if skip_first_screenshot:
                skip_first_screenshot = False
            else:
                self.device.screenshot()

            if self.appear_then_click(MEOWFFICER_FEED_ENTER, offset=(20, 20), interval=3):
                click_count += 1
                continue

            # End
            if self.appear(MEOWFFICER_FEED_CONFIRM, offset=(20, 20)):
                if confirm_timer.reached():
                    return True
            if click_count >= 3:
                logger.warning('Unable to enter meowfficer feed, '
                               'probably because the meowfficer to enhance has reached LV.30')
                return False

    def meow_enhance_confirm(self, skip_first_screenshot=True):
        """
        Finalize feed materials for enhancement
        of meowfficer

        Pages:
            in: MEOWFFICER_ENHANCE
            out: MEOWFFICER_ENHANCE
        """
        self.interval_clear([
            MEOWFFICER_FEED_ENTER,
            MEOWFFICER_ENHANCE_CONFIRM,
            MEOWFFICER_CONFIRM,
        ])
        confirm_timer = Timer(3, count=6).start()
        while 1:
            if skip_first_screenshot:
                skip_first_screenshot = False
            else:
                self.device.screenshot()

            # End
            if self.appear(MEOWFFICER_FEED_ENTER, offset=(20, 20)):
                if confirm_timer.reached():
                    break
                continue

            if self.handle_meow_popup_confirm():
                confirm_timer.reset()
                continue
            if self.appear_then_click(MEOWFFICER_ENHANCE_CONFIRM, offset=(20, 20), interval=3):
                confirm_timer.reset()
                continue

    def meow_enhance_enter(self, skip_first_screenshot=True):
        """
        Args:
            skip_first_screenshot:

        Returns:
            bool: If success.

        Pages:
            in: MEOWFFICER_ENHANCE_ENTER
            out: MEOWFFICER_FEED_ENTER
        """
        count = 0
        while 1:
            if skip_first_screenshot:
                skip_first_screenshot = False
            else:
                self.device.screenshot()

            # End
            if self.appear(MEOWFFICER_FEED_ENTER, offset=(20, 20)):
                return True
            if count > 3:
                logger.warning('Too many click on MEOWFFICER_ENHANCE_ENTER, meowfficer may in battle')
                return False

            if self.appear_then_click(MEOWFFICER_ENHANCE_ENTER, offset=(20, 20), interval=3):
                count += 1
                continue
            if self.meow_additional():
                continue
            # Meowfficer enhance tips
            if self.handle_game_tips():
                continue

    def _meow_get_level(self):
        """
        Returns:
            int: level from 1 to 30. Returns 0 if cannot detect

        Pages:
            in: MEOWFFICER_ENHANCE_ENTER
        """
        level = OCR_MEOWFFICER_ENHANCE_LEVEL.ocr(self.device.image)
        if level > 30:
            logger.warning(f'Invalid meowfficer level: {level}')
        return level

    def _meow_enhance(self):
        """
        Perform meowfficer enhancement operations
        involving using extraneous meowfficers to
        donate XP into a meowfficer target

        Returns:
            str:

        Pages:
            in: page_meowfficer
            out: page_meowfficer
        """
        logger.hr('Meowfficer enhance', level=1)
        logger.attr('MeowfficerTrain_EnhanceIndex', self.config.MeowfficerTrain_EnhanceIndex)

        # Base Cases
        # - Config within valid Cat Lodge capacity (1..200 and <= current count)
        # - Coins at least > 1000
        if not (1 <= self.config.MeowfficerTrain_EnhanceIndex <= MAX_ENHANCE_INDEX):
            logger.warning(f'Meowfficer_EnhanceIndex={self.config.MeowfficerTrain_EnhanceIndex} '
                           f'is out of bounds. Please limit to 1~{MAX_ENHANCE_INDEX}, skip')
            return 'invalid'

        total_cats = self._get_lodge_total_count()
        if self.config.MeowfficerTrain_EnhanceIndex > total_cats:
            logger.warning(f'Meowfficer_EnhanceIndex={self.config.MeowfficerTrain_EnhanceIndex} '
                           f'exceeds current Cat Lodge count ({total_cats}), skip')
            return 'out_of_capacity'

        coins = MEOWFFICER_COINS.ocr(self.device.image)
        if coins < 1000:
            logger.info(f'Coins ({coins}) < 1000. Not enough coins to complete '
                        f'enhancement, skip')
            return 'coin_limit'

        for _ in range(2):
            # Select target meowfficer
            # for enhancement
            self._meow_select(total_cats=total_cats)

            if self._meow_get_level() >= 30:
                logger.info('Current meowfficer is already leveled max')
                return 'leveled_max'

            # Transition to MEOWFFICER_FEED after
            # selection; broken up due to significant
            # delayed behavior of meow_additional
            if self.meow_enhance_enter():
                break
            else:
                # Retreat from an existing battle
                self.ui_goto_campaign()
                self.ui_goto(page_meowfficer)
                continue

        # Initiate feed sequence; loop until exhaust all
        # - Select Feed
        # - Confirm/Cancel Feed
        # - Confirm Enhancement
        # - Check remaining coins after enhancement
        while 1:
            logger.hr('Enhance once', level=2)
            if not self.meow_feed_enter():
                # Exit back into page_meowfficer
                self.ui_click(MEOWFFICER_GOTO_DORMMENU, check_button=MEOWFFICER_ENHANCE_ENTER,
                              appear_button=MEOWFFICER_ENHANCE_CONFIRM, offset=None, skip_first_screenshot=True)
                # Re-enter page_meowfficer
                self.ui_goto_main()
                self.ui_goto(page_meowfficer)
                return 'in_battle'
            if not self.meow_feed_select():
                break
            self.meow_enhance_confirm()

            coins = MEOWFFICER_COINS.ocr(self.device.image)
            if coins < 1000:
                logger.info(f'Remaining coins ({coins}) < 1000. Not enough coins for next '
                            f'enhancement, skip')
                break

        # Exit back into page_meowfficer
        self.ui_click(MEOWFFICER_GOTO_DORMMENU, check_button=MEOWFFICER_ENHANCE_ENTER,
                      appear_button=MEOWFFICER_ENHANCE_CONFIRM, offset=None, skip_first_screenshot=True)
        return 'success'

    def meow_enhance(self):
        """
        A wrapper of _meow_enhance()
        MeowfficerTrain_EnhanceIndex will auto
        increase if it reached LV.30
        """
        while 1:
            result = self._meow_enhance()
            if result not in ['leveled_max']:
                break

            # Only for 'leveled_max'
            total_cats = self._get_lodge_total_count()
            max_index = min(MAX_ENHANCE_INDEX, total_cats)
            if self.config.MeowfficerTrain_EnhanceIndex < max_index:
                self.config.MeowfficerTrain_EnhanceIndex += 1
                logger.info(f'Increase MeowfficerTrain_EnhanceIndex to {self.config.MeowfficerTrain_EnhanceIndex}')
                continue
            else:
                logger.warning(f'Meowfficer #{max_index} (end of Cat Lodge) reached LV.30, disable MeowfficerTrain')
                self.config.MeowfficerTrain_Enable = False
                break
