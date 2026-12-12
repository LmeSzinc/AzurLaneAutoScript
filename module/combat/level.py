import time

import module.config.server as server

from module.base.base import ModuleBase
from module.base.button import *
from module.base.decorator import Config
from module.base.utils import crop, float2str
from module.logger import logger
from module.ocr.ocr import Digit
from module.retire.assets import (TEMPLATE_DOCK_LEVEL_0, TEMPLATE_DOCK_LEVEL_1, TEMPLATE_DOCK_LEVEL_2,
                                  TEMPLATE_DOCK_LEVEL_3, TEMPLATE_DOCK_LEVEL_4, TEMPLATE_DOCK_LEVEL_5,
                                  TEMPLATE_DOCK_LEVEL_6, TEMPLATE_DOCK_LEVEL_7, TEMPLATE_DOCK_LEVEL_8,
                                  TEMPLATE_DOCK_LEVEL_9)

COLOR_WHITE = (255, 255, 255)
COLOR_MASKED = (107, 105, 107)
MAX_LEVEL = 125

# Values below are from JP at 1280x720, 2142 sidebar slots and 700 dock cards. Other servers are not measured.
# Text of 'LV.125' is brighter than this in its darkest channel, most backgrounds are not.
# Luma can't split them, a pale blue or cream portrait has a high luma too.
# Every value in 153~172 splits the digits of 402 sidebar slots right.
GLYPH_WHITE = 165
# '.' of 'LV.' is at most 5 rows high and starts at row 10 or lower, 2~12 and 2~13 work.
DOT_MAX_HEIGHT = 5
DOT_MIN_TOP = 10
# A glyph at least 10 rows high gives the baseline of text.
# '.' ends 3 rows above the baseline at most, the bar of '4' ends 5 rows above.
LINE_MIN_HEIGHT = 10
DOT_ABOVE_LINE = 3
# A level crop is 19 rows high in fleet sidebar and 22 on a dock card
DOCK_HEIGHT = 22
# Gold frame of a dock card has its corner in the top 7 rows at the right edge of the level crop
FRAME_CORNER_BOTTOM = 7
# '0' and '6' break into two halves when their top and bottom are dim, 2 columns apart at most.
# Two digits can be 1 column apart, but they are wider together than one digit,
# which is 6 columns in fleet sidebar and 10 on a dock card.
HALVES_GAP = 2
DIGIT_WIDTH = 6
DOCK_DIGIT_WIDTH = 10
# The second pass crops 1 column left of the first digit, the only value that reads 396 slots right
CROP_MARGIN = 1
# A digit of a right reading scores 0.76 or more, within 15 brighter or darker and 1px moved.
# 30 darker, '7' of Lv.76 breaks into pieces and scores 0.48~0.52 as '4' or '8'.
TEMPLATE_MIN_SCORE = 0.65
TEMPLATES_DOCK_LEVEL = {
    '0': TEMPLATE_DOCK_LEVEL_0,
    '1': TEMPLATE_DOCK_LEVEL_1,
    '2': TEMPLATE_DOCK_LEVEL_2,
    '3': TEMPLATE_DOCK_LEVEL_3,
    '4': TEMPLATE_DOCK_LEVEL_4,
    '5': TEMPLATE_DOCK_LEVEL_5,
    '6': TEMPLATE_DOCK_LEVEL_6,
    '7': TEMPLATE_DOCK_LEVEL_7,
    '8': TEMPLATE_DOCK_LEVEL_8,
    '9': TEMPLATE_DOCK_LEVEL_9,
}


class Level(ModuleBase):
    _lv = [-1, -1, -1, -1, -1, -1]
    _lv_before_battle = [-1, -1, -1, -1, -1, -1]

    @property
    def lv(self):
        """
        Returns:
            list[int]:
        """
        return self._lv

    @lv.setter
    def lv(self, value):
        """
        Args:
            value (list[int]):
        """
        self._lv = value

    def lv_reset(self):
        """
        Call this method after enter map.
        """
        self._lv = [-1] * 6
        self._lv_before_battle = [-1] * 6

    @Config.when(SERVER='en')
    def _lv_grid(self):
        return ButtonGrid(origin=(56, 113), delta=(0, 100), button_shape=(46, 19), grid_shape=(1, 6))

    @Config.when(SERVER='jp')
    def _lv_grid(self):
        return ButtonGrid(origin=(34, 125), delta=(0, 100), button_shape=(68, 19), grid_shape=(1, 6))

    @Config.when(SERVER=None)
    def _lv_grid(self):
        return ButtonGrid(origin=(58, 128), delta=(0, 100), button_shape=(46, 19), grid_shape=(1, 6))

    def lv_get(self, after_battle=False):
        """
        Args:
            after_battle (bool): True if called after battle else False.

        Returns:
            list[int]:
        """
        if not self.config.StopCondition_ReachLevel and not self.config.STOP_IF_REACH_LV32:
            return [-1] * 6

        self._lv_before_battle = self.lv if after_battle else [-1] * 6

        ocr = LevelOcr(self._lv_grid().buttons, name='LevelOcr')
        self.lv = ocr.ocr(self.device.image)
        logger.attr('LEVEL', ', '.join(str(data) for data in self.lv))

        if after_battle:
            self.lv_triggered()
            self.lv32_triggered()

        return self.lv

    def lv_triggered(self):
        limit = self.config.StopCondition_ReachLevel
        if not limit:
            return False

        for i in range(6):
            before, after = self._lv_before_battle[i], self.lv[i]
            if after > before > 0:
                logger.info(f'Position {i} LV.{before} -> LV.{after}')
            if after >= limit > before > 0:
                if after - before == 1 or after < 35:
                    logger.info(f'Position {i} LV.{limit} Reached')
                    self.config.LV_TRIGGERED = True
                    return True
                else:
                    logger.warning(f'Level gap between {before} and {after} is too large. '
                                   f'This will not be considered as a trigger')

        return False

    def lv32_triggered(self):
        if not self.config.STOP_IF_REACH_LV32:
            return False

        if self.lv[0] >= 32:
            logger.info(f'Position 0 LV.32 Reached')
            self.config.LV32_TRIGGERED = True
            return True

        return False


class LevelOcr(Digit):
    """
    OCR the whole 'LV.125' and strip 'LV.' in after_process(), instead of finding 'L' to crop the digits.
    'L' can't be found on some ships, lace on ship frames covers the top of it
    and dark ship portraits on the left are taken as it.

    The model may drop a digit or read one on an empty slot, like Lv.125 as '-25' and an empty slot as '1',
    so the digits are counted on the image too. A slot where they disagree is read again from its first digit.
    """

    def __init__(self, buttons, lang='azur_lane', letter=(255, 255, 255), threshold=128, alphabet='0123456789IDSB-',
                 name=None):
        # '.' in 'LV.' is read as '-', see after_process()
        super().__init__(buttons, lang=lang, letter=letter, threshold=threshold, alphabet=alphabet, name=name)
        self.alphabet_digit = '0123456789'

    @staticmethod
    def unmask(image):
        """
        Args:
            image (np.ndarray): RGB crop of one level.

        Returns:
            np.ndarray: Brightened if image is masked, or image itself.
        """
        # Check the max value of red channel to find out whether the image is masked.
        # It would be no larger than COLOR_MASKED[0]=107 iff masked.
        # Crop before checking to cut off the "need repair" icon while preserving upper part of char 'V'.
        max_red = image[:8, :, 0].max()
        if max_red <= COLOR_MASKED[0]:
            # The mask on low hp ships turns COLOR_WHITE=(255, 255, 255) to COLOR_MASKED=(107, 105, 107),
            # so multiply all channels by a scalar can turn them back.
            scalar = np.mean(COLOR_WHITE) / np.mean(COLOR_MASKED)
            image = cv2.addWeighted(image, scalar, image, 0, 0)
        return image

    def to_grey(self, image):
        """
        Args:
            image (np.ndarray): RGB crop of one level.

        Returns:
            np.ndarray: Black text on white, uint8.
        """
        image = self.unmask(image)
        # Deal with the blue background of chars before converting to greyscale.
        # The background is semi-transparent. It turns (0, 0, 0) to (33, 65, 115), and (255, 255, 255)
        # to (107, 138, 189). We use the middle point (70, 102, 152).
        bg = (70, 102, 152)
        # BT.601
        luma_trans = (0.299, 0.587, 0.114)
        luma_bg = np.dot(bg, luma_trans)
        image = cv2.subtract(image, (*bg, 0)).dot(luma_trans).round().astype(np.uint8)
        image = cv2.subtract(255, cv2.multiply(image, 255 / (255 - luma_bg)))
        return image

    @staticmethod
    def add_border(image):
        """
        Args:
            image (np.ndarray): Output of to_grey().

        Returns:
            np.ndarray:
        """
        if server.server == 'jp':
            image = cv2.copyMakeBorder(image, 2, 2, 2, 2, cv2.BORDER_CONSTANT, value=(255, 255, 255))
        return image

    def pre_process(self, image):
        image = self.to_grey(image)
        image = self.add_border(image)
        return image

    def after_process(self, result):
        # 'LV' and ship portraits before '.' are read as extra chars, like 'I-125', '1-125', '-99'.
        # Keep what's after the last '-'. '.' may be skipped, like '123', mostly on dock cards.
        result = result.rsplit('-', 1)[-1]
        result = result.replace('I', '1').replace('D', '0').replace('S', '5')
        result = result.replace('B', '8')

        # No correction log, cause levels are usually empty
        # Like: [23, 0, 0, 100, 0, 0]
        result = int(result) if result else 0
        if result > MAX_LEVEL:
            # Extra chars and no '-', like '1201' having the gold frame corner of a dock card as a 4th digit
            result = 0

        return result

    @staticmethod
    def digit_runs(image):
        """
        Find the digits of level on image, as runs of columns having text pixels right of '.'.

        Args:
            image (np.ndarray): RGB crop of one level.

        Returns:
            list[tuple[int, int]]: (left, right) of each digit, right exclusive.
                [] if no text on image, None if there is text but '.' is not found.
        """
        # Cut off the top and bottom rows, frame lines turn them white
        mask = np.min(image, axis=2)[1:-1] > GLYPH_WHITE
        columns = np.nonzero(mask.any(axis=0))[0]
        if not len(columns):
            return []
        # (left, right, top, bottom), right and bottom exclusive
        runs = []
        for group in np.split(columns, np.nonzero(np.diff(columns) > 1)[0] + 1):
            left = group[0]
            right = group[-1] + 1
            rows = np.nonzero(mask[:, left:right].any(axis=1))[0]
            runs.append((left, right, rows[0], rows[-1] + 1))

        # Drop what's below the text, like the frame line of the next dock card.
        # Use the lower median, a glyph may join the frame line under it.
        bottoms = sorted(bottom for _, _, top, bottom in runs if bottom - top >= LINE_MIN_HEIGHT)
        if bottoms:
            line = bottoms[(len(bottoms) - 1) // 2]
            runs = [run for run in runs if run[2] < line]
        else:
            line = None

        # Find '.' from the right, digits are on its right
        digits = []
        for left, right, top, bottom in reversed(runs):
            if bottom - top <= DOT_MAX_HEIGHT and top >= DOT_MIN_TOP:
                if line is None or line - DOT_ABOVE_LINE <= bottom <= line + 1:
                    break
            digits.append((left, right, top, bottom))
        else:
            return None
        digits = digits[::-1]

        is_dock = image.shape[0] >= DOCK_HEIGHT
        if is_dock and digits:
            left, right, top, bottom = digits[-1]
            if right >= image.shape[1] - 1 and top <= 1 and bottom <= FRAME_CORNER_BOTTOM:
                digits = digits[:-1]

        if is_dock:
            digit_width = DOCK_DIGIT_WIDTH
        else:
            digit_width = DIGIT_WIDTH
        merged = []
        for left, right, _, _ in digits:
            if merged and left - merged[-1][1] <= HALVES_GAP and right - merged[-1][0] <= digit_width:
                merged[-1] = (merged[-1][0], right)
            else:
                merged.append((left, right))
        return merged

    @staticmethod
    def match_template(image, digits):
        """
        Read the level on a dock card by matching each digit with templates.
        It reads the cards that OCR takes the gold frame corner as a 4th digit, like Lv.120 as '1201'.

        Args:
            image (np.ndarray): RGB crop of one dock card level.
            digits (list[tuple[int, int]]): Output of digit_runs().

        Returns:
            int: 0 if any digit doesn't match.
        """
        if not digits:
            return 0
        result = ''
        for left, right in digits:
            template_height, template_width = TEMPLATE_DOCK_LEVEL_0.image_luma.shape
            if right - left > template_width:
                # Digit joined to the gold frame corner
                return 0
            glyph = np.min(image, axis=2)[1:-1, left:right].astype(np.float32)
            if glyph.shape[0] != template_height:
                return 0
            # Text is dimmer on some ships
            lowest = glyph.min()
            glyph = (glyph - lowest) / max(glyph.max() - lowest, 1)
            # Put glyph in the middle of a black image of template size, 1px larger on each side
            canvas = np.zeros((template_height + 2, template_width + 2), dtype=np.float32)
            x = (template_width - glyph.shape[1]) // 2 + 1
            canvas[1:-1, x:x + glyph.shape[1]] = glyph

            best = ''
            best_sim = 0.
            for digit, template in TEMPLATES_DOCK_LEVEL.items():
                res = cv2.matchTemplate(canvas, template.image_luma.astype(np.float32), cv2.TM_CCOEFF_NORMED)
                _, sim, _, _ = cv2.minMaxLoc(res)
                if sim > best_sim:
                    best = digit
                    best_sim = sim
            if best_sim < TEMPLATE_MIN_SCORE:
                return 0
            result += best

        if result.startswith('0'):
            return 0
        result = int(result)
        if result > MAX_LEVEL:
            result = 0
        return result

    def ocr(self, image, direct_ocr=False):
        """
        Args:
            image (np.ndarray, list[np.ndarray]):
            direct_ocr (bool): True if image is a list of level crops.

        Returns:
            int, list[int]: 0 for an empty slot or a level that can't be read.
        """
        start_time = time.time()

        if direct_ocr:
            image_list = list(image)
        else:
            image_list = [crop(image, area) for area in self.buttons]

        # First pass, the whole 'LV.125'
        first_list = self.cnocr.atomic_ocr_for_single_lines(
            [self.pre_process(i) for i in image_list], self.alphabet)
        first_list = [''.join(result) for result in first_list]
        result_list = [self.after_process(result) for result in first_list]

        # A reading passes if it has a level, or nothing, with as many digits as the image has
        digits_list = [self.digit_runs(i) for i in image_list]
        for index, digits in enumerate(digits_list):
            if digits is None or len(digits):
                continue
            # No text, an empty slot or a low hp ship under the mask.
            # An empty slot is dark too, take it as masked only if digits are found after brightening.
            unmasked = self.unmask(image_list[index])
            if unmasked is image_list[index]:
                continue
            digits = self.digit_runs(unmasked)
            if digits:
                image_list[index] = unmasked
                digits_list[index] = digits
        retry = []
        for index, first in enumerate(first_list):
            digits = digits_list[index]
            if first and not result_list[index]:
                retry.append(index)
            elif digits is None or len(digits) != len(first.rsplit('-', 1)[-1]):
                retry.append(index)

        # Second pass on the failed ones, digits only, from the first digit on image
        second_list = [''] * len(image_list)
        retry_digit = [index for index in retry if digits_list[index]]
        if retry_digit:
            retry_image = []
            for index in retry_digit:
                left = max(digits_list[index][0][0] - CROP_MARGIN, 0)
                retry_image.append(self.add_border(self.to_grey(image_list[index])[:, left:]))
            retry_result = self.cnocr.atomic_ocr_for_single_lines(retry_image, self.alphabet_digit)
            for index, result in zip(retry_digit, retry_result):
                second_list[index] = ''.join(result)

        for index in retry:
            first = first_list[index]
            second = second_list[index]
            digits = digits_list[index]
            level = int(second) if second else 0
            if level > MAX_LEVEL:
                level = 0
            if level:
                if len(second) < len(digits):
                    # Both passes may drop the same digit, like Lv.76 as '6'
                    level = 0
            elif digits is None or len(digits):
                # No level but text on image, like a dim Lv.104 having its '4' found only.
                # An empty slot read as '1' has no text and stays 0.
                level = result_list[index]
            result_list[index] = level

        for index, level in enumerate(result_list):
            if level:
                continue
            if server.server == 'jp' and image_list[index].shape[0] >= DOCK_HEIGHT:
                # Templates are from JP dock cards
                level = self.match_template(image_list[index], digits_list[index])
                result_list[index] = level
            if level:
                continue
            # No warning on a slot without text, levels are usually empty and an empty slot may be read as '1'
            digits = digits_list[index]
            if digits or (digits is None and (first_list[index] or second_list[index])):
                logger.warning(f'{self.name} slot {index} has no valid level, '
                               f'first pass: "{first_list[index]}", second pass: "{second_list[index]}"')

        if len(self.buttons) == 1:
            result_list = result_list[0]
        if self.SHOW_LOG:
            logger.attr(name='%s %ss' % (self.name, float2str(time.time() - start_time)),
                        text=str(result_list))

        return result_list
