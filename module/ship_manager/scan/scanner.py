from abc import ABCMeta, abstractmethod
from typing import Dict, Generic, List, Optional, Set, Tuple, TypeVar, Union

import cv2
import module.config.server as server
import numpy as np
from module.base.button import ButtonGrid
from module.base.template import Template
from module.base.utils import crop, extract_letters, random_rectangle_point
from module.combat.level import LevelOcr
from module.exception import ScriptError
from module.logger import logger
from module.ocr.ocr import Digit
from module.retire.assets import (DOCK_FIRST_NPC, TEMPLATE_FLEET_1, TEMPLATE_FLEET_2,
                                  TEMPLATE_FLEET_3, TEMPLATE_FLEET_4,
                                  TEMPLATE_FLEET_5, TEMPLATE_FLEET_6,
                                  TEMPLATE_IN_BATTLE, TEMPLATE_IN_COMMISSION,
                                  TEMPLATE_IN_EVENT_FLEET, TEMPLATE_LEVEL)
from module.retire.dock import CARD_EMOTION_GRIDS, CARD_GRIDS, CARD_LEVEL_GRIDS
from module.ship_manager.data import ShipInfo
from module.ship_manager.image_hash import ImageHash
from module.ship_manager.model import UNKNOWN, Ship
from module.ship_manager.scan.order import (
    DEFAULT_PREFIX_LENGTH,
    Order,
    OrderPrior,
    resolve_order,
)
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
        crops = [crop(image, button.area) for button in self._grids.buttons[slots]]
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
        image = self._pre_process(image)
        image_list = [crop(image, button.area) for button in self._grids.buttons[slots]]
        return [self._match(image) for image in image_list]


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
    similarity: float = 0.80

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
        _, g, _ = cv2.split(image)
        _, image = cv2.threshold(g, 205, 255, cv2.THRESH_BINARY)
        image = cv2.merge([image, image, image])
        return image

    def _match(self, image) -> int:
        scores = [
            (template.match_result(image)[0], fleet)
            for template, fleet in self._templates.items()
        ]
        similarity, fleet = max(scores, key=lambda item: item[0])
        if similarity > self.similarity:
            return fleet

        similarity, fleet = max(
            (item for item in scores if item[1] in (1, 3, 4)),
            key=lambda item: item[0],
        )
        return fleet if similarity > 0.65 else self._post_match(image)

    def _post_match(self, image: np.ndarray) -> int:
        return 0


class StatusScanner(TemplateBasedScanner[str]):
    similarity: float = 0.80

    def _init_grids(self) -> ButtonGrid:
        return CARD_GRIDS

    def _init_templates(self) -> Dict[Template, str]:
        return {
            TEMPLATE_IN_BATTLE: "battle",
            TEMPLATE_IN_COMMISSION: "commission",
            TEMPLATE_IN_EVENT_FLEET: "in_event_fleet",
        }

    def _post_match(self, image: np.ndarray) -> str:
        return "free"


class HashScanner(GridScanner[Optional[ImageHash]]):
    def __init__(self, querier: ShipQuerier) -> None:
        super().__init__()
        self.std_threshold: int = 20
        self.hash_method = querier.hash_method
        self.hash_size = querier.hash_size

    def _init_grids(self) -> ButtonGrid:
        return CARD_GRIDS.crop(area=(30, 30, 30 + 80, 30 + 80), name="HASH")

    def _scan(self, image: np.ndarray, slots: slice) -> List[Optional[ImageHash]]:
        results = []

        for button in self._grids.buttons[slots]:
            roi: np.ndarray = crop(image, button.area)
            std = roi.std()

            if std <= self.std_threshold:
                # It may be an empty region, so just skip hashing.
                results.append(None)
            else:
                results.append(self.hash_method(roi, self.hash_size))

        return results


class ShipScanner:
    """
    Composite scanner for ship cards.

    It orchestrates low-level scanners, aligns their outputs by card grid,
    resolves ship identity from hash, and returns one Ship object per card.
    Set debug=True to log query diagnostics and unfiltered comparisons.
    """

    Y_BOUNDS = {
        "dock": (55, 719),
        "dorm": (55, 626),
        "fleet": (55, 626),
    }

    SCANNER_CLASSES = {
        "level": LevelScanner,
        "emotion": EmotionScanner,
        "fleet": FleetScanner,
        "status": StatusScanner,
        "hashcode": HashScanner,
    }

    def __init__(
        self,
        zone: str = "dock",
        enable_scanners: Optional[Set[str]] = None,
        debug: bool = False,
        *,
        ship_info: Optional[ShipInfo] = None,
    ) -> None:
        self._grids = CARD_GRIDS
        self._results: List[Ship] = []

        if zone not in self.Y_BOUNDS:
            raise ScriptError(f"Zone '{zone}' is not implemented")

        self.zone = zone
        self.debug = debug
        roi_top, roi_bottom = self.Y_BOUNDS[zone]
        grid_left = self._grids.buttons[0].area[0]
        grid_right = self._grids.buttons[-1].area[2]
        self.roi = (grid_left, roi_top, grid_right, roi_bottom)

        first = self._grids[0, 0]
        second = self._grids[1, 0]
        # Center the start in the column gap; one pitch ends left of column one.
        self.start_x = (first.area[2] + second.area[0]) / 2
        self.column_spacing = second.area[0] - first.area[0]

        # Grid movement changes only its origin, so this target stays fixed.
        roi_top = self.roi[1]
        roi_height = self.roi[3] - roi_top
        button_height = self._grids.button_shape[1]
        button_gap = self._grids.delta[1] - button_height
        display_height = 2 * button_height + 3 * button_gap
        top_margin = (roi_height - display_height) / 2
        self.target_y = roi_top + top_margin + button_gap / 2

        self._no_change: int = 0
        self.bound: float = -1
        self.reach_end: bool = False

        self.querier = ShipQuerier(ship_info=ship_info)
        self.sub_scanners: Dict[str, GridScanner] = {
            name: scanner_cls()
            for name, scanner_cls in self.SCANNER_CLASSES.items()
            if name != "hashcode"
        }
        self.sub_scanners["hashcode"] = HashScanner(self.querier)

        if enable_scanners is None:
            self.enabled_scanners = set(self.SCANNER_CLASSES)
        else:
            self.enabled_scanners = set(enable_scanners) & self.SCANNER_CLASSES.keys()

        self.enabled_scanners.add("hashcode")

        # 只基于当前观测 log 支持的上下文 OCR 修复
        self.level_candidates = {
            0: (0, 100),
            1: (1, 10, 100),
            10: (10, 100),
            12: (12, 120),
            20: (20, 120),
        }

    def enable(self, *names: str) -> None:
        self.enabled_scanners.update(
            set(names) & self.SCANNER_CLASSES.keys()
        )

    def disable(self, *names: str) -> None:
        self.enabled_scanners.difference_update(names)
        self.enabled_scanners.add("hashcode")

    @property
    def results(self) -> List[Ship]:
        return self._results

    def reset(self) -> None:
        self._results = []
        self._no_change = 0
        self.reach_end = False

    def scan(self, image: np.ndarray, cached: bool = False) -> List[Ship]:
        if not self._locate(image):
            self.reach_end = True
            return []

        hashes = self.sub_scanners["hashcode"].scan(image)
        self.reach_end = hashes[-1] is None
        while hashes and hashes[-1] is None:
            hashes.pop()

        start = self._duplicate_count(hashes) if cached else 0
        if cached:
            self._no_change = 0 if start < len(hashes) else self._no_change + 1
        if start == len(hashes):
            return []

        slots = slice(start, len(hashes))
        sub_results = self._scan_sub_scanners(image, slots, len(hashes) - start)
        sub_results["hashcode"] = hashes[slots]
        ships = self._assemble_ships(sub_results, slots)

        if cached:
            self._results.extend(ships)

        return ships

    def _move(self, vector: Tuple[int, int]) -> None:
        self._grids = self._grids.move(vector)

        for scanner in self.sub_scanners.values():
            scanner.move(vector)

    def _scan_sub_scanners(self, image: np.ndarray, slots: slice, count: int) -> Dict[str, List]:
        return {
            name: scanner.scan(image, slots) if name in self.enabled_scanners else [None] * count
            for name, scanner in self.sub_scanners.items()
            if name != "hashcode"
        }

    def _assemble_ships(self, sub_results: Dict[str, List], slots: slice) -> List[Ship]:
        results = {
            **sub_results,
            "button": self._grids.buttons[slots],
        }

        keys = list(results)

        return [
            self._build_ship(dict(zip(keys, values)))
            for values in zip(*results.values())
        ]

    def _build_ship(self, raw: dict) -> Ship:
        hashcode = raw.pop("hashcode")

        info = None
        if hashcode is not None:
            if self.debug:
                logger.info(f"Ship scan: button={raw.get('button')}, area={raw['button'].area}")
            info = self.querier.query(
                hashcode,
                icon_type="shipyardicon",
                debug=self.debug,
            )

        level = raw.get("level")

        base = {
            "level": level,
            "emotion": raw.get("emotion"),
            "fleet": raw.get("fleet"),
            "status": raw.get("status"),
            "button": raw.get("button"),
            "hashcode": hashcode,
        }

        if not info:
            return Ship(**base)

        ship = Ship(
            ship_id=info["ship_id"],
            code=info["code"],

            name=info.get("name", UNKNOWN),
            rarity_id=info.get("rarity_id"),
            type_ids=info["type_ids"],
            nationality_id=info.get("nationality_id"),

            **base,
        )

        return ship

    def _locate(self, image) -> bool:
        """
        Locate by the letter 'Lv' in the upper-right corner of ship cards.
        """
        roi = crop(image, self.roi)
        match_results = TEMPLATE_LEVEL.match_multi(roi, similarity=0.65)

        if not match_results:
            return False

        row_spacing = self._grids.delta[1]
        rarity_bar_height = 5  # CARD_RARITY_GRIDS height above the Lv region.
        top = np.array([item.area[1] for item in match_results]) % row_spacing
        # Unwrap phases around one match before averaging (e.g. 226 and 1).
        anchor = top[0]
        top = anchor + (top - anchor + row_spacing / 2) % row_spacing - row_spacing / 2
        top_value = int(round(float(top.mean()))) % row_spacing

        # Skip a row whose rarity bar is clipped by the ROI's top edge.
        if top_value < rarity_bar_height:
            top_value += row_spacing

        offset = top_value + self.roi[1] - self._grids.origin[1] - rarity_bar_height
        self._move((0, offset))
        button_gap = row_spacing - self._grids.button_shape[1]
        self.bound = self._grids.origin[1] + row_spacing * 2 - button_gap / 2
        return True

    def _duplicate_count(self, current: List[Optional[ImageHash]]) -> int:
        """Return the overlap length for a fully repeated page or one repeated row."""
        if not self._results or not current:
            return 0

        count = len(current)
        cached = [ship.hashcode for ship in self._results[-count:]]
        if cached == current:
            return count

        columns = self._grids.grid_shape[0]
        if count > columns and cached[-columns:] == current[:columns]:
            return columns
        return 0

    def next_page(self, main):
        moving_distance = self.bound - self.target_y

        # Keep both vertical endpoints 10 px inside the ROI.
        start_y_min = self.roi[1] + moving_distance + 10
        start_y_max = self.roi[3] - 10
        if start_y_min > start_y_max:
            raise ScriptError("ROI cannot accommodate the swipe with 10 px margins")
        # Allow 5 px of horizontal variation around the column-gap center.
        start = random_rectangle_point((self.start_x - 5, start_y_min, self.start_x + 5, start_y_max))
        end = (start[0], start[1] - moving_distance)
        sharp_end = (end[0] - self.column_spacing, end[1])

        main.device.swipe(start, end)
        main.device.click_record.pop()

        main.device.swipe(end, sharp_end)
        main.device.click_record.pop()

    def multi_scan(
        self,
        main,
        delay=0.15,
        level_order: Optional[Order] = None,
        enable_level_correction: bool = True,
    ) -> List[Ship]:
        """
        Scan multiple dock pages by repeatedly scanning current screen and scrolling.

        Important:
            Internal cache must keep all scanned ships, without business filters.
            Only trailing empty cards are removed before overlap comparison.
            Level correction assumes scanning from the list top; debug skips it.
            Fleet matching is limited to 1 NPC + 48 regular fleet members.
        """
        self.reset()
        has_npc = None
        fleet_enabled = "fleet" in self.enabled_scanners

        try:
            while True:
                image = main.device.screenshot()
                if has_npc is None:
                    has_npc = DOCK_FIRST_NPC.match_luma(image, offset=(20, 20))

                if len(self._results) >= DEFAULT_PREFIX_LENGTH - 1:
                    self.disable("fleet")

                # Cache all scanned ships for stable deduplication.
                self.scan(image, cached=True)

                if self.reach_end:
                    break

                if self._no_change >= 2:
                    break

                self.next_page(main)

                if delay:
                    main.device.sleep(delay)
        finally:
            if fleet_enabled:
                self.enable("fleet")

        self._finalize_scan_results(
            level_order=level_order if enable_level_correction and not self.debug else None,
            has_npc=has_npc,
        )

        return self._results

    def _finalize_scan_results(
        self, level_order: Optional[Order] = None, has_npc: bool = False,
    ) -> None:
        """
        Final post-pass for full scan results.

        Context-based level repair must run after the whole dock sequence has
        been stitched together. Otherwise page-boundary cards have no right/left
        anchor and cannot be repaired reliably.
        """
        if not self._results:
            return

        if "fleet" in self.enabled_scanners:
            for index, ship in enumerate(self._results):
                # Also clear noise from the page that crossed the fleet limit.
                if index >= DEFAULT_PREFIX_LENGTH - 1 or ship.fleet is None:
                    ship.fleet = 0

        if level_order is not None:
            ships = [
                ship
                for ship in self._results
                if ship.hashcode is not None
            ]

            levels = [ship.level for ship in ships]
            if not ships or any(level is None for level in levels):
                return

            max_breaks, prior = self._build_order_prior(ships, has_npc=has_npc)
            result = resolve_order(
                values=levels,
                candidate_map=self.level_candidates,
                order=level_order,
                max_breaks=max_breaks,
                prior=prior,
            )

            # Exact segments are independent: retain valid corrections even
            # when another segment could not be resolved.
            for ship, raw, possible in zip(ships, levels, result.feasible_values):
                if len(possible) == 1 and possible[0] != raw:
                    ship.level = possible[0]

    @staticmethod
    def _build_order_prior(
        ships: List[Ship], has_npc: bool = False,
    ) -> Tuple[int, OrderPrior]:
        """Derive dock ordering constraints from fleet observations.

        The first screenshot establishes whether the NPC boundary exists.
        Missing or inconsistent fleet readings permit one unknown fleet end.
        Observations beyond the fleet prefix cannot introduce boundaries.
        """
        # The final DP-prefix element is OTHER; later fleet readings are noise.
        # Keep the original Ship observations intact.
        fleets = [
            ship.fleet if index < DEFAULT_PREFIX_LENGTH - 1 else 0
            for index, ship in enumerate(ships)
        ]
        start = int(has_npc)
        boundaries = {0} if has_npc and len(ships) > 1 else set()
        allowed = frozenset(boundaries) | frozenset(
            range(start, max(start, min(len(ships), DEFAULT_PREFIX_LENGTH) - 1))
        )
        fleets = fleets[start:]
        unknown = OrderPrior(
            required_breaks=frozenset(boundaries), allowed_breaks=allowed,
        )
        if any(fleet is None for fleet in fleets):
            return min(len(boundaries) + 1, len(allowed)), unknown

        in_fleet = [fleet != 0 for fleet in fleets]
        if any(in_fleet):
            last = len(in_fleet) - 1 - in_fleet[::-1].index(True)
            if not in_fleet[0] or not all(in_fleet[:last + 1]):
                return min(len(boundaries) + 1, len(allowed)), unknown
            if last < len(fleets) - 1:
                boundaries.add(start + last)

        required = frozenset(boundaries)
        return len(required), OrderPrior(
            required_breaks=required,
            allowed_breaks=required,
        )
