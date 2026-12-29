from typing import Dict, List, Optional, Set, Tuple

import numpy as np

from module.base.timer import Timer
from module.base.utils import crop, random_rectangle_point
from module.exception import GameStuckError, ScriptError
from module.logger import logger
from module.retire.assets import DOCK_EMPTY, DOCK_FIRST_NPC, DOCK_UNMOUNT
from module.retire.dock import CARD_GRIDS, CARD_LEVEL_GRIDS
from module.ship_manager.data import ShipInfo
from module.ship_manager.image_hash import ImageHash
from module.ship_manager.model import UNKNOWN, Ship
from module.ship_manager.query import ShipQuerier
from module.ship_manager.scan.locator import locate
from module.ship_manager.scan.order import DEFAULT_PREFIX_LENGTH, Order, OrderPrior, resolve_order
from module.ship_manager.scan.scanner import (
    EmotionScanner, FleetScanner, GridScanner, HashScanner, IntimacyScanner,
    LevelDigit, LevelScanner, StatusScanner,
)

# Observed level OCR errors resolved using the surrounding level order.
LEVEL_CANDIDATES = {
    0: (0, 100),
    1: (1, 10, 100),
    10: (10, 100),
    12: (12, 120),
    20: (20, 120),
}


class ShipScanner:
    """
    Composite scanner for ship cards.

    It orchestrates low-level scanners, aligns their outputs by card grid,
    resolves ship identity from hash, and returns one Ship object per card.
    Enable emotion, intimacy and status as needed. Reset after layout changes.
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
        "intimacy": IntimacyScanner,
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
        self._last_hashes: List[ImageHash] = []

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
        self._occupied_slots = 0
        self.reach_end: bool = False

        self.querier = ShipQuerier(ship_info=ship_info)
        self.hash_scanner = HashScanner(self.querier)
        self.sub_scanners: Dict[str, GridScanner] = {"hashcode": self.hash_scanner}
        self.enabled_scanners = {"hashcode"}
        # Fading detection needs the level grid even when OCR is disabled.
        self._level_grids = CARD_LEVEL_GRIDS
        if enable_scanners is None:
            enable_scanners = {"level", "fleet"}
        self.enable(*enable_scanners)

    def _get_scanner(self, name: str) -> GridScanner:
        if name not in self.sub_scanners:
            scanner = self.SCANNER_CLASSES[name]()
            scanner.move(tuple(self._grids.origin - CARD_GRIDS.origin))
            self.sub_scanners[name] = scanner
        return self.sub_scanners[name]

    def enable(self, *names: str) -> None:
        for name in names:
            if name not in self.SCANNER_CLASSES or name in self.enabled_scanners:
                continue
            scanner = self.sub_scanners.get(name)
            if scanner is not None:
                scanner.reset_grids(self._grids.origin - CARD_GRIDS.origin)
            if name == "level":
                self._level_grids = self._get_scanner(name)._grids
            self.enabled_scanners.add(name)

    def disable(self, *names: str) -> None:
        self.enabled_scanners.difference_update(names)
        self.enabled_scanners.add("hashcode")

    @property
    def results(self) -> List[Ship]:
        return self._results

    def reset(self) -> None:
        self._results = []
        self._last_hashes = []
        self._no_change = 0
        self.reach_end = False
        intimacy = self.sub_scanners.get("intimacy")
        if intimacy is not None and "intimacy" in self.enabled_scanners:
            intimacy.reset_grids(self._grids.origin - CARD_GRIDS.origin)

    def _has_unmount(self, image: np.ndarray) -> bool:
        if self.zone != "fleet":
            return False
        matched = DOCK_UNMOUNT.match(image, offset=(20, 20))
        # The same button is used for clicks in hard mode.
        DOCK_UNMOUNT.clear_offset()
        return matched

    def _levels_ready(self, image: np.ndarray) -> bool:
        # Later cards usually finish fading last. Check the tail first.
        buttons = self._level_grids.buttons
        for i in reversed(range(self._occupied_slots)):
            if LevelDigit.is_fading(crop(image, buttons[i].area, copy=False)):
                return i == 0 and self._has_unmount(image)
        return True

    def _wait_loaded(
        self, image: np.ndarray, *, device=None, stable: bool = False,
    ) -> Optional[Tuple[np.ndarray, List[ImageHash]]]:
        """Return the accepted frame and hashes, or an empty list for an empty dock."""
        loading_timeout = Timer(10).start()
        scanner = self.hash_scanner
        previous = None
        unmount_only = False
        # Reuse the supplied frame unless it is the reference for an UNK recheck.
        skip_first_screenshot = not stable or device is None
        if not skip_first_screenshot:
            previous = scanner.pre_process(image, scanner._grids, slice(self._occupied_slots))

        while True:
            if skip_first_screenshot:
                skip_first_screenshot = False
            else:
                image = device.screenshot()

            if DOCK_EMPTY.match(image, offset=(20, 20)):
                return image, []

            timed_out = loading_timeout.reached()
            if not self._locate(image):
                # The remove button can appear before the cards finish loading.
                has_unmount = self._has_unmount(image)
                if has_unmount and (device is None or unmount_only):
                    return image, []
                unmount_only = has_unmount
                loading_reason = "Could not locate dock cards using the Lv template"
            elif not self._levels_ready(image):
                unmount_only = False
                loading_reason = "Dock level labels are still fading in"
            else:
                unmount_only = False
                slots = slice(self._occupied_slots)
                source = image
                if stable and device is not None and not timed_out:
                    portraits = scanner.pre_process(image, scanner._grids, slots)
                    same = previous is not None and scanner.pixels_stable(previous, portraits)
                    if not same:
                        previous = portraits
                        continue
                    source = portraits
                hashes = scanner.scan(source, slots)
                if not self.querier.has_loading_cards(hashes):
                    return image, hashes
                loading_reason = "Dock cards are still loading"
            previous = None
            if device is None:
                logger.warning(loading_reason)
                return None
            if timed_out:
                raise GameStuckError("Timed out waiting for dock cards to load or be located")

    def scan(self, image: np.ndarray, cached: bool = False, *, device=None) -> List[Ship]:
        """Scan a loaded frame and recheck unknown identities once before committing."""
        for recheck in (False, True):
            loaded = self._wait_loaded(image, device=device, stable=recheck)
            if loaded is None:
                return []
            image, hashes = loaded
            if not hashes:
                self.reach_end = True
                return []

            start = self._duplicate_count(hashes) if cached else 0
            slots = slice(start, len(hashes))
            if self.debug:
                for button in self._grids.buttons[slots]:
                    logger.info(f"Ship scan: button={button}, area={button.area}")
            matches = self.querier.match_batch(hashes[slots], debug=self.debug)
            if start == 0 and matches[0] is None and self._has_unmount(image):
                start = 1
                slots = slice(start, len(hashes))
                matches = matches[start:]
            if recheck or device is None or all(match is not None for match in matches):
                break

        self.reach_end = len(hashes) < len(self._grids.buttons)
        if start == len(hashes):
            if cached:
                self._no_change += 1
            return []

        infos = [
            self.querier.resolve(hashcode, match[0]) if match is not None else None
            for hashcode, match in zip(hashes[slots], matches)
        ]
        sub_results = self._scan_sub_scanners(image, slots)
        sub_results["hashcode"] = hashes[slots]
        ships = self._assemble_ships(sub_results, slots, infos)

        if cached:
            # Keep the full physical page, including overlapping rows and the remove button.
            self._last_hashes = hashes
            self._results.extend(ships)
            self._no_change = 0

        return ships

    def _move(self, vector: Tuple[int, int]) -> None:
        self._grids = self._grids.move(vector)

        for name, scanner in self.sub_scanners.items():
            if name in self.enabled_scanners:
                scanner.move(vector)

        if "level" in self.enabled_scanners:
            self._level_grids = self.sub_scanners["level"]._grids
        else:
            self._level_grids = self._level_grids.move(vector)

    def _scan_sub_scanners(self, image: np.ndarray, slots: slice) -> Dict[str, List]:
        return {
            name: self._get_scanner(name).scan(image, slots)
            for name in self.enabled_scanners if name != "hashcode"
        }

    def _assemble_ships(
        self, sub_results: Dict[str, List], slots: slice, infos: List[Optional[dict]],
    ) -> List[Ship]:
        results = {
            **sub_results,
            "button": self._grids.buttons[slots],
        }

        keys = list(results)

        return [
            self._build_ship(dict(zip(keys, values)), info)
            for values, info in zip(zip(*results.values()), infos)
        ]

    def _build_ship(self, raw: dict, info: Optional[dict]) -> Ship:
        hashcode = raw["hashcode"]
        level = raw.get("level")

        base = {
            "level": level,
            "emotion": raw.get("emotion"),
            "intimacy": raw.get("intimacy"),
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

    def _locate(self, image, similarity: float = 0.70) -> bool:
        result = locate(image, self._grids, self.roi, similarity)
        if result is None:
            self._occupied_slots = 0
            return False

        row_y, self._occupied_slots = result
        self._move((0, row_y - self._grids.origin[1]))
        row_spacing = self._grids.delta[1]
        button_gap = row_spacing - self._grids.button_shape[1]
        self.bound = self._grids.origin[1] + row_spacing * self._grids.grid_shape[1] - button_gap / 2
        return True

    def _duplicate_count(self, current: List[ImageHash]) -> int:
        """Compare the current page with the previous page's trailing slots."""
        if not self._last_hashes or not current:
            return 0

        count = len(current)
        cached = self._last_hashes
        if cached[-count:] == current:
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
            Page overlap is determined from hashes before ships are assembled.
            LV matches determine the occupied range before overlap comparison.
            Level correction assumes scanning from the list top; debug skips it.
            Fleet matching is limited to 1 NPC + 42 fleet members.
        """
        self.reset()
        has_npc = False
        fleet_enabled = "fleet" in self.enabled_scanners

        try:
            while True:
                image = main.device.screenshot()
                if len(self._results) >= DEFAULT_PREFIX_LENGTH - 1:
                    self.disable("fleet")

                first_page = not self._results
                ships = self.scan(image, cached=True, device=main.device)
                if first_page and ships:
                    # scan() may have refreshed the frame during loading or identity checks.
                    # Each visible morale or affinity row shifts the NPC badge down.
                    has_npc = DOCK_FIRST_NPC.match_luma(main.device.image, offset=(-20, -20, 20, 45))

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
            ships = self._results
            levels = [ship.level for ship in ships]
            if any(level is None for level in levels):
                return

            max_breaks, prior = self._build_order_prior(ships, has_npc=has_npc)
            result = resolve_order(
                values=levels,
                candidate_map=LEVEL_CANDIDATES,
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

        The first accepted page establishes whether the NPC boundary exists.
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
