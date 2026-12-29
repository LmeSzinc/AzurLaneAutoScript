import re
import string
from abc import ABCMeta, abstractmethod
from typing import Dict, Generic, Iterator, List, Tuple, TypeVar, cast

import cv2
import numpy as np

import module.config.server as server
from module.base.button import ButtonGrid
from module.base.template import Template
from module.base.utils import crop, extract_letters
from module.exception import ScriptError
from module.ocr.ocr import Digit, Ocr
from module.retire.dock import CARD_EMOTION_GRIDS, CARD_GRIDS, CARD_LEVEL_GRIDS
from module.ship_manager.assets import *
from module.ship_manager.image_hash import ImageHash
from module.ship_manager.model import UNKNOWN
from module.ship_manager.query import ShipQuerier


CARD_HASH_GRIDS = CARD_GRIDS.crop(area=(30, 30, 110, 110), name="HASH")
CARD_FLEET_GRIDS = CARD_GRIDS.crop(area=(0, 117, 35, 162), name="FLEET")
if server.server == "jp":
    CARD_INTIMACY_GRIDS = CARD_GRIDS.crop(area=(0, 50, 61, 70), name="INTIMACY")
else:
    CARD_INTIMACY_GRIDS = CARD_GRIDS.crop(area=(0, 51, 49, 69), name="INTIMACY")

STATUS_BAR_HEIGHT = 21
STATUS_EDGE_OFFSET = 2
# Search y=126..138 with room to sample outside both edges.
CARD_STATUS_GRIDS = CARD_GRIDS.crop(
    area=(0, 126 - STATUS_EDGE_OFFSET, 96, 138 + STATUS_BAR_HEIGHT + STATUS_EDGE_OFFSET),
    name="STATUS",
)


T = TypeVar("T")


class GridScanner(Generic[T], metaclass=ABCMeta):
    def __init__(self) -> None:
        self._grids: ButtonGrid = self._init_grids()

    @abstractmethod
    def _init_grids(self) -> ButtonGrid:
        raise NotImplementedError

    @abstractmethod
    def _scan(self, image: np.ndarray, slots: slice) -> List[T]:
        raise NotImplementedError

    def scan(self, image: np.ndarray, slots: slice = slice(None)) -> List[T]:
        expected = len(self._grids.buttons[slots])
        if not expected:
            return []

        results = self._scan(image, slots)
        if len(results) != expected:
            raise ScriptError(
                f"{self.__class__.__name__}: "
                f"expected {expected}, got {len(results)}"
            )

        return results

    def move(self, vector: Tuple[int, int]) -> None:
        self._grids = self._grids.move(vector)

    def reset_grids(self, vector: np.ndarray) -> None:
        """Rebuild the initial layout at the current card offset."""
        self._grids = self._init_grids().move(vector)


class OcrBasedScanner(GridScanner[T], metaclass=ABCMeta):
    def __init__(self) -> None:
        super().__init__()
        self._ocr_model: Digit = self._init_ocr_model()

    @abstractmethod
    def _init_ocr_model(self) -> Digit:
        raise NotImplementedError

    def _scan(self, image: np.ndarray, slots: slice) -> List[T]:
        crops = [crop(image, button.area, copy=False) for button in self._grids.buttons[slots]]
        result = self._ocr_model.ocr(crops, direct_ocr=True)
        return result if isinstance(result, list) else [result]


class TemplateBasedScanner(GridScanner[T], metaclass=ABCMeta):
    similarity: float = 0.85

    def __init__(self) -> None:
        super().__init__()
        self._templates: Dict[Template, T] = self._init_templates()

    @abstractmethod
    def _init_templates(self) -> Dict[Template, T]:
        raise NotImplementedError

    @abstractmethod
    def _post_match(self, image: np.ndarray) -> T:
        """
        When all template matches fail using default parameters,
        post-processing should be performed.
        """
        pass

    def _pre_process(self, image: np.ndarray) -> np.ndarray:
        return image

    def _match(self, image) -> T:
        for template, value in self._templates.items():
            if template.match(image, similarity=self.similarity):
                return value

        return self._post_match(image)

    def _scan(self, image: np.ndarray, slots: slice) -> List[T]:
        return [
            self._match(self._pre_process(crop(image, button.area, copy=False)))
            for button in self._grids.buttons[slots]
        ]


class _DockDigit(Digit):
    # Disabled cards have an RGBA (38, 36, 50, 217) overlay.
    _color, _alpha = (38, 36, 50), 217 / 255
    _mask_threshold_offset = 0

    def __init__(self, buttons, *, check_mask=False, **kwargs):
        super().__init__(buttons, **kwargs)
        self.check_mask = check_mask

    @classmethod
    def _is_masked(cls, image, peak):
        # Allow for RGB565 quantization in the screenshot pipeline.
        tolerance = 4
        upper = round(max(cls._color) * cls._alpha + 255 * (1 - cls._alpha)) + tolerance
        return peak <= upper and image.min() >= round(min(cls._color) * cls._alpha) - tolerance

    def pre_process(self, image):
        if self.check_mask and self._is_masked(image, cv2.norm(image, cv2.NORM_INF)):
            scale = 1 - self._alpha
            letter = tuple(round(c * self._alpha + base * scale) for c, base in zip(self._color, self.letter))
            threshold = round(self.threshold * scale) + self._mask_threshold_offset
            return extract_letters(image, letter=letter, threshold=threshold)
        return super().pre_process(image)


class LevelDigit(_DockDigit):
    """Read the complete white level label without locating or cutting off 'Lv'."""

    @classmethod
    def is_fading(cls, image):
        peak = cv2.norm(image, cv2.NORM_INF)
        return peak < 224 and not cls._is_masked(image, peak)

    def __init__(self, buttons, name="DOCK_LEVEL_OCR", *, threshold=224, check_mask=False):
        super().__init__(buttons, threshold=threshold, name=name, check_mask=check_mask)

    def after_process(self, result: str) -> int:
        level = super().after_process(result)

        # Common OCR noise: 120 -> 1201, 100 -> 1001.
        if 1001 <= level <= 1251 and level % 10 == 1:
            return level // 10
        return level


class LevelScanner(OcrBasedScanner[int]):
    def _init_grids(self) -> ButtonGrid:
        return CARD_LEVEL_GRIDS

    def _init_ocr_model(self) -> LevelDigit:
        return LevelDigit(self._grids.buttons, check_mask=True)

    def _scan(self, image: np.ndarray, slots: slice) -> List[int]:
        levels = super()._scan(image, slots)
        if server.server != "jp" or 0 not in levels:
            return levels

        # Only ShipScanner has confirmed that these slots are occupied.
        buttons = self._grids.buttons[slots]
        missing = [i for i, level in enumerate(levels) if level == 0]
        crops = [crop(image, buttons[i].area, copy=False) for i in missing]
        model = self._ocr_model
        threshold = model.threshold
        try:
            model.threshold = 128
            results = cast(List[int], model.ocr(crops, direct_ocr=True))
        finally:
            model.threshold = threshold

        for i, level in zip(missing, results):
            if 1 <= level <= 125:
                levels[i] = level
        return levels


class EmotionDigit(_DockDigit):
    # Match the masked level threshold (29 + 4 = 33) while keeping morale at 192.
    _mask_threshold_offset = 4

    def after_process(self, result: str) -> int:
        # Morale has no leading zeros. Portrait details can add digits after a lone 0.
        if result.startswith(("0", "D")):
            return 0

        emotion = super().after_process(result)
        # Only strip a trailing 1 when the reading exceeds the morale cap.
        if 150 < emotion <= 1501 and emotion % 10 == 1:
            return emotion // 10
        return emotion


class EmotionScanner(OcrBasedScanner[int]):
    ocr_threshold: int = 192

    def _init_grids(self) -> ButtonGrid:
        return CARD_EMOTION_GRIDS

    def _init_ocr_model(self) -> Digit:
        return EmotionDigit(
            buttons=self._grids.buttons,
            name="DOCK_EMOTION_OCR",
            threshold=self.ocr_threshold,
            check_mask=True,
        )


class IntimacyDigit(_DockDigit):
    def pre_process(self, image):
        # Both white and pink affinity digits have a bright red channel.
        red = image[:, :, 0].astype(np.float32)
        if self.check_mask and self._is_masked(image, cv2.norm(image, cv2.NORM_INF)):
            red = np.rint((red - self._color[0] * self._alpha) / (1 - self._alpha))

        digits = np.clip((255 - red) * 255 / self.threshold, 0, 255).astype(np.uint8)
        return cv2.copyMakeBorder(digits, 2, 2, 2, 2, cv2.BORDER_CONSTANT, value=255)


class IntimacyScanner(OcrBasedScanner[int]):
    """Resolve the affinity row once per dock layout."""

    _row_offset = 22
    _digit_left = int(CARD_EMOTION_GRIDS.origin[0] - CARD_GRIDS.origin[0])

    def _init_grids(self) -> ButtonGrid:
        self._layout_ready = False
        return CARD_INTIMACY_GRIDS

    @staticmethod
    def _has_heart(icon: np.ndarray) -> bool:
        if IntimacyDigit._is_masked(icon, cv2.norm(icon, cv2.NORM_INF)):
            alpha = IntimacyDigit._alpha
            color = np.asarray(IntimacyDigit._color, dtype=np.float32)
            icon = np.clip(np.rint((icon - color * alpha) / (1 - alpha)), 0, 255)

        # The pink center narrows towards the tip, leaving both lower corners dark.
        def mean_at(x, y, w, h):
            return cv2.mean(icon[y - h:y + h, x - w:x + w])

        x, y = 11, 6
        w, h = 6, 4
        offset = 8
        r, g, b, _ = mean_at(x, y, w, h)
        if r - g < 45 or abs(g - b) > 40:
            return False

        left_r = mean_at(x - offset, y + offset, w // 2, h // 2)[0]
        right_r = mean_at(x + offset, y + offset, w // 2, h // 2)[0]
        return r - max(left_r, right_r) >= 100

    def _init_layout(self, image: np.ndarray, slots: slice) -> None:
        buttons = self._grids.buttons[slots]
        hearts = sum(
            self._has_heart(crop(image, button.area, copy=False)[:, :self._digit_left])
            for button in buttons
        )
        top = 0 if hearts * 2 > len(buttons) else -self._row_offset
        width, height = self._grids.button_shape
        self._grids = self._grids.crop(area=(self._digit_left, top, width, top + height))
        self._layout_ready = True

    def _scan(self, image: np.ndarray, slots: slice) -> List[int]:
        if not self._layout_ready:
            self._init_layout(image, slots)
        return super()._scan(image, slots)

    def _init_ocr_model(self) -> IntimacyDigit:
        return IntimacyDigit(
            buttons=self._grids.buttons,
            name="DOCK_INTIMACY_OCR",
            threshold=192,
            check_mask=True,
        )


class FleetScanner(TemplateBasedScanner[int]):
    similarity: float = 0.75

    def _init_grids(self) -> ButtonGrid:
        return CARD_FLEET_GRIDS

    def _init_templates(self) -> Dict[Template, int]:
        return {
            TEMPLATE_FLEET_1: 1,
            TEMPLATE_FLEET_2: 2,
            TEMPLATE_FLEET_3: 3,
            TEMPLATE_FLEET_4: 4,
            TEMPLATE_FLEET_5: 5,
            TEMPLATE_FLEET_6: 6,
        }

    def _pre_process(self, image: np.ndarray) -> np.ndarray:
        # White digits are bright in all channels. Squaring suppresses the
        # colored badge background while preserving antialiased edges.
        r, g, b = cv2.split(image)
        white = cv2.min(cv2.min(r, g), b)
        return cv2.multiply(white, white, scale=1 / 255)

    def _match(self, image: np.ndarray) -> int:
        # Fleet templates have identical RGB channels. Only the peak score is needed.
        best_score = self.similarity
        best_fleet = None
        for template, fleet in self._templates.items():
            scores = cv2.matchTemplate(image, template.image_luma, cv2.TM_CCOEFF_NORMED)
            score = cv2.minMaxLoc(scores)[1]
            if score > best_score:
                best_score, best_fleet = score, fleet
        return best_fleet if best_fleet is not None else self._post_match(image)

    def _post_match(self, image: np.ndarray) -> int:
        return 0


class StatusOcr(Ocr):
    def __init__(self):
        lang = "cnocr" if server.server in ("cn", "en") else server.server
        super().__init__([], lang=lang, threshold=255, name="DOCK_STATUS_OCR")

    def pre_process(self, image):
        if self.lang == "jp":
            image = cv2.resize(image, None, fx=1.4, fy=1, interpolation=cv2.INTER_CUBIC)
        return super().pre_process(image)


class StatusScanner(GridScanner[str]):
    # The two horizontal edges carry the banner color even where text covers its center.
    _COLORS = {
        "red": (230, 100, 85),
        "green": (75, 190, 130),
        "purple": (160, 85, 215),
        "blue": (90, 133, 215),
        "cyan": (95, 203, 215),
    }
    _COLOR_NAMES = tuple(_COLORS)
    _COLOR_RGB = np.array(list(_COLORS.values()), dtype=np.int16)

    # Only match distinctive fragments. JP support and event labels also end in 出撃中.
    _KEYWORDS = {
        "red": {
            #                  CN       EN               JP              TW
            "battle":         ("^已出", "engag",         "^出撃",        "^已出"),
            "in_event_fleet": ("^活动", "event",         "^イ.*ント",    "^活動"),
            "support":        ("^支援", "supp",          "^支援",        "^支援"),
            "challenge":      ("^限界", "chall",         "^チャ",        "挑戰|^特殊"),
            "exercise":       ("^演习", "exer",          "^演習",        "^演習"),
            "opsi":           ("^大型", "oper|peration", "^セイ",        "^大型"),
            "hard":           ("^困难", "hard",          "^[ハ八]ー.*編", "^困難"),
        },
        "purple": {
            "rest":           ("休息",  "rest",          "休憩",         "休息"),
            "train":          ("训练",  "train",         "訓練",         "訓練"),
        },
        "blue": {
            "tactics":        ("进修",  "study",         "術学",         "進修"),
        },
        "cyan": {
            "secretary":      ("秘书",  "secre",         "秘書",         "秘書"),
        },
    }

    def __init__(self) -> None:
        super().__init__()
        self._ocr_model = StatusOcr()
        region = ("cn", "en", "jp", "tw").index(server.server)
        self._patterns = {
            color: [(status, re.compile(words[region])) for status, words in statuses.items()]
            for color, statuses in self._KEYWORDS.items()
        }

    def _init_grids(self) -> ButtonGrid:
        return CARD_STATUS_GRIDS

    def _find_banner_edges(self, strips: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
        """Return card indices and possible top rows of a horizontal banner."""
        min_contrast = 32
        min_columns = 32
        count, height, width = strips.shape[:3]
        offset = STATUS_EDGE_OFFSET
        rows = strips.reshape((count, height, -1))
        diff = cv2.absdiff(rows[:, offset:], rows[:, :-offset])
        flat = cv2.inRange(diff.reshape((-1, width, 3)), (0, 0, 0), (min_contrast,) * 3)
        edges = flat.reshape((count, height - offset, width)) == 0

        # Compare the first and last banner rows to the portrait just outside them.
        gap = STATUS_BAR_HEIGHT - 1 + offset
        paired = edges[:, :-gap] & edges[:, gap:]
        indices, above = np.nonzero(np.count_nonzero(paired, axis=2) >= min_columns)
        return indices, above + offset

    def _locate_banners(self, cards: List[np.ndarray]) -> Iterator[Tuple[int, int, str]]:
        # Use the left edge of short banners and sample color before the fade.
        edge_width, color_width = 40, 24
        max_error = 24
        strips = np.stack([card[:, :edge_width] for card in cards])
        indices, tops = self._find_banner_edges(strips)
        if not len(indices):
            return

        # A two-pixel difference can flag adjacent rows. Pick the best color fit per card.
        gap = STATUS_BAR_HEIGHT - 1
        samples = strips[indices[:, None], tops[:, None] + (0, gap), :color_width]
        errors = np.abs(samples[:, None] - self._COLOR_RGB[:, None, None]).mean(axis=(2, 3, 4))
        best = {}
        for row, color in zip(*np.nonzero(errors < max_error)):
            i = indices[row]
            score = errors[row, color]
            if i not in best or score < best[i][0]:
                best[i] = score, tops[row], self._COLOR_NAMES[color]
        for i, (_, top, name) in best.items():
            yield i, top, name

    def _classify(self, color: str, text: str) -> str:
        text = "".join(text.lower().split()).lstrip(string.punctuation)
        hits = [name for name, pattern in self._patterns[color] if pattern.search(text)]
        return hits[0] if len(hits) == 1 else UNKNOWN

    def _scan(self, image: np.ndarray, slots: slice) -> List[str]:
        cards = [crop(image, button.area, copy=False) for button in self._grids.buttons[slots]]
        results = ["free"] * len(cards)
        pending = []
        for i, top, color in self._locate_banners(cards):
            if color == "green":
                results[i] = "commission"
            else:
                pending.append((i, top, color))

        if pending:
            lines = [cards[i][top:top + STATUS_BAR_HEIGHT] for i, top, _ in pending]
            texts = self._ocr_model.ocr(lines, direct_ocr=True)
            for (i, _, color), text in zip(pending, texts):
                results[i] = self._classify(color, text)
        return results


class HashScanner(GridScanner[ImageHash]):
    def __init__(self, querier: ShipQuerier) -> None:
        super().__init__()
        self.hash_method = querier.hash_method
        self.hash_size = querier.hash_size

    @staticmethod
    def _init_grids() -> ButtonGrid:
        return CARD_HASH_GRIDS

    @staticmethod
    def pre_process(
        image: np.ndarray, grid: ButtonGrid, slots: slice = slice(None),
    ) -> np.ndarray:
        width, height = map(int, grid.button_shape)
        first_center = grid.origin + (grid.button_shape - 1) / 2
        # Fractional portrait origin from the 1920x1080 layout scaled to 720p.
        first_center += (2 / 15, 1 / 3)
        if server.server == "jp":
            first_center[1] += 1  # The JP Lv template peaks one pixel earlier.
        columns, rows = map(int, grid.grid_shape)
        indices = range(columns * rows)[slots]
        portraits = np.empty((len(indices), height, width, 3), dtype=image.dtype)
        for i, index in enumerate(indices):
            row, column = divmod(index, columns)
            center = first_center + grid.delta * (column, row)
            cv2.getRectSubPix(image, (width, height), tuple(center), patch=portraits[i])
        return portraits

    @staticmethod
    def pixels_stable(previous: np.ndarray, current: np.ndarray, threshold: float = 5.0) -> bool:
        """Check each card separately so a single fading portrait is visible."""
        if previous.shape != current.shape:
            return False
        count = len(current)
        if not count:
            return True
        diff = cv2.absdiff(previous.reshape((count, -1)), current.reshape((count, -1)))
        return bool((diff.mean(axis=1) <= threshold).all())

    def _scan(self, image: np.ndarray, slots: slice) -> List[ImageHash]:
        # A stability recheck already cropped the requested slots.
        portraits = image if image.ndim == 4 else self.pre_process(image, self._grids, slots)
        digests = self.hash_method.gen_hash_batch(portraits, self.hash_size)
        return [self.hash_method(digest) for digest in digests]
