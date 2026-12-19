from abc import ABCMeta, abstractmethod
from typing import Dict, Generic, List, Tuple, TypeVar, Union

import cv2
import numpy as np

import module.config.server as server
from module.base.button import ButtonGrid
from module.base.template import Template
from module.base.utils import crop, extract_letters
from module.combat.level import LevelOcr
from module.exception import ScriptError
from module.ocr.ocr import Digit
from module.retire.dock import CARD_EMOTION_GRIDS, CARD_GRIDS, CARD_LEVEL_GRIDS
from module.ship_manager.assets import *
from module.ship_manager.image_hash import ImageHash
from module.ship_manager.query import ShipQuerier


def expand_grid(grid, left=0, top=0, right=0, bottom=0, name=None):
    """
    Expand or shrink each button area of an existing ButtonGrid.

    Positive values expand outward.
    Negative values shrink inward.
    """
    if name is None:
        name = grid._name

    w, h = grid.button_shape

    return grid.crop(
        area=(-left, -top, w + right, h + bottom),
        name=name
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

    def _normalize(self, results: List[T]) -> List[T]:
        return results

    def scan(self, image: np.ndarray, slots: slice = slice(None)) -> List[T]:
        expected = len(self._grids.buttons[slots])
        if not expected:
            return []

        results = self._normalize(self._scan(image, slots))
        if len(results) != expected:
            raise ScriptError(
                f"{self.__class__.__name__}: "
                f"expected {expected}, got {len(results)}"
            )

        return results

    def move(self, vector: Tuple[int, int]) -> None:
        self._grids = self._grids.move(vector)


class OcrBasedScanner(GridScanner[T], metaclass=ABCMeta):
    def __init__(self) -> None:
        super().__init__()
        self._ocr_model: Union[LevelOcr, Digit] = self._init_ocr_model()

    @abstractmethod
    def _init_ocr_model(self) -> Union[LevelOcr, Digit]:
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


class LevelScanner(OcrBasedScanner[int]):
    ocr_threshold: int = 64

    def _init_grids(self) -> ButtonGrid:
        return expand_grid(
            grid=CARD_LEVEL_GRIDS,
            top=1,
            bottom=-1,
            right=-5
        )

    def _init_ocr_model(self) -> LevelOcr:
        return LevelOcr(
            buttons=self._grids.buttons,
            name="DOCK_LEVEL_OCR",
            threshold=self.ocr_threshold,
        )

    def _normalize(self, results: List[int]) -> List[int]:
        """
        Only context-free normalization should be done here.

        Context-aware fixes, such as 20 -> 120 using neighboring ships,
        should be done in ShipScanner._finalize_scan_results().
        """
        return [self._normalize_level_context_free(level) for level in results]

    @staticmethod
    def _normalize_level_context_free(level: int) -> int:
        if 1 <= level <= 125:
            return level

        # Common OCR noise: 120 -> 1201, 100 -> 1001.
        text = str(level)
        if len(text) >= 4 and text.endswith("1"):
            candidate = int(text[:-1])
            if 1 <= candidate <= 125:
                return candidate

        return level


class EmotionDigit(Digit):
    def pre_process(self, image):
        if server.server == "jp":
            image_gray = extract_letters(
                image, letter=(255, 255, 255), threshold=self.threshold,
            )
            right_side = np.nonzero(image_gray[0:16, :].max(axis=0) > 192)[-1]
            if right_side.size:
                for i, col in enumerate(right_side):
                    if i < col:
                        break
                image = image[:, :i]
        return super().pre_process(image)

    def after_process(self, result):
        # Legacy correction for OCR noise on Downes' hair.
        if result in ("044", "D44"):
            result = "0"
        return super().after_process(result)


class EmotionScanner(OcrBasedScanner[int]):
    ocr_threshold: int = 176

    def _init_grids(self) -> ButtonGrid:
        return CARD_EMOTION_GRIDS

    def _init_ocr_model(self) -> Digit:
        kwargs = {"letter": (201, 201, 201)} if server.server == "jp" else {}
        return EmotionDigit(
            buttons=self._grids.buttons,
            name="DOCK_EMOTION_OCR",
            threshold=self.ocr_threshold,
            **kwargs,
        )

    def _normalize(self, results: List[int]) -> List[int]:
        return [self._normalize_emotion(emotion) for emotion in results]

    @staticmethod
    def _normalize_emotion(emotion: int) -> int:
        if 0 <= emotion <= 150:
            return emotion

        text = str(emotion)
        if len(text) >= 3 and text.endswith('1'):
            candidate = int(text[:-1])
            if 0 <= candidate <= 150:
                return candidate

        return emotion


class FleetScanner(TemplateBasedScanner[int]):
    similarity: float = 0.75

    def _init_grids(self) -> ButtonGrid:
        return CARD_GRIDS.crop(area=(0, 117, 35, 162), name="FLEET")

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


class StatusScanner(TemplateBasedScanner[str]):
    similarity: float = 0.80

    def _init_grids(self) -> ButtonGrid:
        # Status labels start at y=131 (135 on JP) and are 21 px high.
        width = CARD_GRIDS.button_shape[0]
        return CARD_GRIDS.crop(area=(0, 122, width, 166), name="STATUS")

    def _init_templates(self) -> Dict[Template, str]:
        return {
            TEMPLATE_IN_BATTLE: "battle",
            TEMPLATE_IN_COMMISSION: "commission",
            TEMPLATE_IN_EVENT_FLEET: "in_event_fleet",
        }

    def _post_match(self, image: np.ndarray) -> str:
        return "free"


class HashScanner(GridScanner[ImageHash]):
    def __init__(self, querier: ShipQuerier) -> None:
        super().__init__()
        self.hash_method = querier.hash_method
        self.hash_size = querier.hash_size

    @staticmethod
    def _init_grids() -> ButtonGrid:
        return CARD_GRIDS.crop(area=(30, 30, 110, 110), name="HASH")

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
        diff = cv2.absdiff(previous.reshape(count, -1), current.reshape(count, -1))
        return bool((diff.mean(axis=1) <= threshold).all())

    def _scan(self, image: np.ndarray, slots: slice) -> List[ImageHash]:
        # A stability recheck already cropped the requested slots.
        portraits = image if image.ndim == 4 else self.pre_process(image, self._grids, slots)
        digests = self.hash_method.gen_hash_batch(portraits, self.hash_size)
        return [self.hash_method(digest) for digest in digests]
