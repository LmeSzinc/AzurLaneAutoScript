from collections import defaultdict
from typing import Any, Dict, FrozenSet, List, Optional, Tuple, Union

import cv2
import numpy as np

import module.config.server as server
from module.base.decorator import cached_property
from module.logger import logger
from module.ship_manager.data import ShipInfo
from module.ship_manager.image_hash import ImageHash, pHash
from module.ship_manager.query.filter import InternalFilters, get_query_filters


DEBUG_NEIGHBORS = 5


class ShipQuerier:
    """
    Ship identity resolver.

    Query filters are canonical recognition priors produced by query/filter.py,
    not business result filters.

    Shared hash indices are always masked by current-server availability before
    searching, including queries without explicit filters and diagnostics.
    """

    filter_fields = {
        "ship_id",
        "rarity_id",
        "type_ids",
        "nationality_id",
    }

    def __init__(
        self,
        threshold: Union[int, Dict[str, int]] = pHash.EQ_THRES,
        split_retrofit: bool = True,
        *,
        ship_info: Optional[ShipInfo] = None,
    ) -> None:
        self.ship_info = ShipInfo() if ship_info is None else ship_info
        hash_info = self.ship_info.hash_info
        self.hash_method = pHash
        self.hash_size = hash_info["size"]
        available_types = set(self.ship_info.icon_types)
        self.icon_types = tuple(kind for kind in hash_info["icon_types"] if kind in available_types)

        if isinstance(threshold, dict):
            self.threshold = {
                icon_type: threshold.get(icon_type, self.hash_method.EQ_THRES)
                for icon_type in self.icon_types
            }
        else:
            self.threshold = {
                icon_type: threshold
                for icon_type in self.icon_types
            }

        self.split_retrofit = split_retrofit

        self.indices: Dict[str, Dict[str, Any]] = {}

        self._candidate_cache = None

    @property
    def ship_data(self):
        return self.ship_info.ship_data

    @cached_property
    def _loading_hash_matrix(self) -> np.ndarray:
        hashes = self.ship_info.load_loading_hashes()
        hash_bytes = (self.hash_size ** 2 + 7) // 8
        packed = b"".join(digest for digest in hashes.values() if digest)
        return np.frombuffer(packed, dtype=np.uint8).reshape(-1, hash_bytes)

    @staticmethod
    def _nearest(
        hashes: List[ImageHash], candidates: np.ndarray, k: int = 1,
    ) -> Tuple[np.ndarray, np.ndarray]:
        packed = b"".join(hashcode.digest for hashcode in hashes)
        queries = np.frombuffer(packed, dtype=np.uint8).reshape(len(hashes), candidates.shape[1])
        return cv2.batchDistance(
            queries, candidates, cv2.CV_32S, normType=cv2.NORM_HAMMING, K=min(k, len(candidates)),
        )

    def has_loading_cards(self, hashes: List[ImageHash]) -> bool:
        """Check the batch against shared loading placeholders."""
        if not hashes or not self._loading_hash_matrix.size:
            return False
        distances, _ = self._nearest(hashes, self._loading_hash_matrix)
        return bool((distances <= 60).any())

    def _get_index(self, icon_type: str) -> Dict[str, Any]:
        if icon_type not in self.indices:
            if icon_type not in self.icon_types:
                raise ValueError(f"Unknown icon type: {icon_type}")
            self.indices[icon_type] = self._build_index(icon_type)
        return self.indices[icon_type]

    def _build_index(self, icon_type: str) -> Dict[str, Any]:
        rows: List[Tuple[int, str, bool]] = []
        digests: List[bytes] = []
        form_groups = {field: defaultdict(list) for field in self.filter_fields}
        form_groups["server"] = defaultdict(list)

        row_to_form = []
        row_to_skin = []
        form_count = 0
        hashes = self.ship_info.load_hashes(icon_type)
        for ship in self.ship_data.values():
            ship_id = ship["id"]
            form_ids = {}
            for skin_id in ship.get("skins", []):
                digest = hashes.get(skin_id)
                if not digest:
                    continue

                # Keep the original form rows for resolve(), but store each skin only once.
                skin_row = len(digests)
                digests.append(digest)
                for is_retrofit in self._row_forms(ship, skin_id):
                    if is_retrofit not in form_ids:
                        meta = self.get_row_metadata(ship_id, is_retrofit)
                        form = ship["retrofit"] if is_retrofit else ship
                        fields = {
                            "ship_id": (ship_id,),
                            "rarity_id": (meta["rarity_id"],),
                            "nationality_id": (meta["nationality_id"],),
                            "type_ids": meta["type_ids"],
                            "server": self._available_languages(form),
                        }
                        form_ids[is_retrofit] = form_count
                        for field, values in fields.items():
                            for value in values:
                                form_groups[field][value].append(form_count)
                        form_count += 1

                    rows.append((ship_id, skin_id, is_retrofit))
                    row_to_skin.append(skin_row)
                    row_to_form.append(form_ids[is_retrofit])

        if digests:
            matrix = np.frombuffer(b"".join(digests), dtype=np.uint8).reshape(len(digests), -1)
        else:
            matrix = np.empty((0, 0), dtype=np.uint8)

        return {
            "matrix": matrix,
            "rows": rows,
            "form_groups": form_groups,
            "form_count": form_count,
            "row_to_skin": np.asarray(row_to_skin, dtype=np.intp),
            "row_to_form": np.asarray(row_to_form, dtype=np.intp),
        }

    @staticmethod
    def _available_languages(form: dict) -> Tuple[str, ...]:
        names = form.get("name", {})
        if not isinstance(names, dict):
            return ()
        return tuple(language for language, name in names.items()
                     if isinstance(name, str) and name.strip())

    @staticmethod
    def _is_retrofit_skin(skin_id: str) -> bool:
        return skin_id.endswith("_g")

    def _row_forms(self, ship: dict, skin_id: str) -> Tuple[bool, ...]:
        """Return the possible forms for one skin in stable preference order."""
        if not self.split_retrofit or "retrofit" not in ship:
            return (False,)
        if self._is_retrofit_skin(skin_id):
            return (True,)
        # A retrofit may wear a normal skin. Without a disambiguating prior,
        # the base row is first and wins an otherwise identical hash match.
        return (False, True)

    def get_row_metadata(
        self,
        ship_id: int,
        is_retrofit: bool = False,
    ) -> Dict[str, Any]:
        ship = self.ship_data[str(ship_id)]

        rarity_id = ship.get("rarity")
        ship_type = ship.get("type")

        if (
            self.split_retrofit
            and is_retrofit
            and "retrofit" in ship
        ):
            retrofit = ship["retrofit"]
            rarity_id = retrofit.get("rarity", rarity_id)
            ship_type = retrofit.get("type", ship_type)

        return {
            "rarity_id": rarity_id,
            "type_ids": self._type_candidates(ship_type),
            "nationality_id": ship.get("nationality"),
        }

    @staticmethod
    def _type_candidates(ship_type: Any) -> FrozenSet[int]:
        """Normalize single and switchable ship types for matching."""
        if ship_type is None:
            return frozenset()
        if isinstance(ship_type, (list, tuple, set, frozenset)):
            return frozenset(ship_type)
        return frozenset({ship_type})

    def build_mask(
        self,
        icon_type: str,
        filters: Optional[InternalFilters] = None,
    ) -> np.ndarray:
        index = self._get_index(icon_type)
        language = self._server_language()
        filters = filters or {}
        unknown = set(filters) - self.filter_fields
        if unknown:
            raise ValueError(
                f"Unknown query filter fields: {sorted(unknown)}"
            )

        groups = index["form_groups"]
        mask = np.zeros(index["form_count"], dtype=bool)
        mask[groups["server"].get(language, [])] = True
        for field, values in filters.items():
            field_mask = np.zeros_like(mask)
            for value in values:
                field_mask[groups[field].get(value, [])] = True
            mask &= field_mask

        return mask[index["row_to_form"]]

    def _get_candidates(
        self,
        icon_type: str,
        filters: Optional[InternalFilters],
    ) -> Tuple[np.ndarray, np.ndarray]:
        # Keep only the current selection across pages, local to this querier.
        selection = frozenset((field, frozenset(values)) for field, values in (filters or {}).items())
        key = (self._server_language(), icon_type, selection, self.split_retrofit)
        cached = self._candidate_cache
        if cached is not None and cached[0] == key:
            return cached[1]

        candidates = self._select_candidates(icon_type, filters)
        self._candidate_cache = (key, candidates)
        return candidates

    def _select_candidates(
        self, icon_type: str, filters: Optional[InternalFilters] = None,
    ) -> Tuple[np.ndarray, np.ndarray]:
        index = self._get_index(icon_type)
        lines = np.flatnonzero(self.build_mask(icon_type, filters))
        skins = index["row_to_skin"][lines]
        # Forms of a skin are adjacent, base first. Keep the first surviving form.
        first = np.empty(len(skins), dtype=bool)
        first[:1] = True
        first[1:] = skins[1:] != skins[:-1]
        lines = lines[first]
        matrix = index["matrix"]
        candidates = matrix if len(lines) == len(matrix) else matrix[skins[first]]
        return lines, candidates

    @staticmethod
    def _server_language() -> str:
        current = server.server.lower()
        if current not in server.VALID_SERVER:
            raise ValueError(f"Unknown server for ship queries: {server.server!r}")
        return current.upper()

    def _server_name(self, ship: dict) -> str:
        lang = self._server_language()
        names = ship.get("name", {})
        if not isinstance(names, dict):
            return ""
        name = names.get(lang)
        return name if isinstance(name, str) and name.strip() else ""

    def _format_result(
        self,
        ship_id: int,
        is_retrofit: bool,
        filters: Optional[InternalFilters],
    ) -> dict:
        ship = self.ship_data[str(ship_id)]
        meta = self.get_row_metadata(
            ship_id,
            is_retrofit,
        )

        type_ids = meta["type_ids"]
        if filters is not None and "type_ids" in filters:
            type_ids = type_ids & filters["type_ids"]

        if is_retrofit:
            name = self._server_name(ship.get("retrofit", {}))
        else:
            name = self._server_name(ship)

        result = {
            "ship_id": ship_id,
            "code": ship["code"],
            "name": name,
            "rarity_id": meta["rarity_id"],
            "type_ids": type_ids,
            "nationality_id": meta["nationality_id"],
        }

        return result

    def match(
        self,
        hashcode: ImageHash,
        icon_type: str = "shipyardicon",
        filters: Optional[InternalFilters] = None,
        debug: bool = False,
    ) -> Optional[Tuple[int, int]]:
        """Return the matching row and distance when it meets the threshold."""
        return self.match_batch([hashcode], icon_type, filters, debug)[0]

    def match_batch(
        self,
        hashes: List[ImageHash],
        icon_type: str = "shipyardicon",
        filters: Optional[InternalFilters] = None,
        debug: bool = False,
    ) -> List[Optional[Tuple[int, int]]]:
        """Return one (index row, Hamming distance) or None per input, in order."""
        if not hashes:
            return []

        if filters is None:
            filters = get_query_filters()
        lines, candidates = self._get_candidates(icon_type, filters)
        if not lines.size:
            if debug:
                self._log_query_debug(hashes, icon_type, filters, lines)
            return [None] * len(hashes)

        distances, nearest = self._nearest(hashes, candidates, DEBUG_NEIGHBORS if debug else 1)
        if debug:
            self._log_query_debug(hashes, icon_type, filters, lines, distances, nearest)
        threshold = self.threshold[icon_type]
        return [
            (int(lines[local]), distance) if distance <= threshold else None
            for local, distance in zip(nearest[:, 0].tolist(), distances[:, 0].tolist())
        ]

    def resolve(
        self,
        hashcode: ImageHash,
        row: int,
        icon_type: str = "shipyardicon",
        filters: Optional[InternalFilters] = None,
    ) -> dict:
        """Resolve a matched row using the same icon type and filters."""
        if filters is None:
            filters = get_query_filters()
        ship_id, _, is_retrofit = self._get_index(icon_type)["rows"][row]
        result = self._format_result(ship_id, is_retrofit, filters)
        result["hashcode"] = hashcode
        return result

    def query(
        self,
        hashcode: ImageHash,
        icon_type: str = "shipyardicon",
        filters: Optional[InternalFilters] = None,
        debug: bool = False,
    ) -> Optional[dict]:
        if filters is None:
            filters = get_query_filters()
        match = self.match(hashcode, icon_type, filters, debug)
        if match is None:
            return None
        return self.resolve(hashcode, match[0], icon_type, filters)

    def _log_query_debug(
        self,
        hashes: List[ImageHash],
        icon_type: str,
        filters: Optional[InternalFilters],
        lines: np.ndarray,
        distances: Optional[np.ndarray] = None,
        nearest: Optional[np.ndarray] = None,
    ) -> None:
        """Report distinct skins, including a server-only comparison for filtered queries."""
        rows = self._get_index(icon_type)["rows"]

        def top_skins(selected, scores, indices):
            if not selected.size:
                return [[] for _ in hashes]
            return [
                [{"skin_id": rows[row][1], "distance": int(distance)}
                 for row, distance in zip(batch_rows, batch_scores)]
                for batch_rows, batch_scores in zip(selected[indices], scores)
            ]

        candidates = top_skins(lines, distances, nearest)
        if filters:
            # Bypass the cache so diagnostics do not evict the current selection.
            all_lines, matrix = self._select_candidates(icon_type)
            unfiltered = (
                top_skins(all_lines, *self._nearest(hashes, matrix, DEBUG_NEIGHBORS))
                if all_lines.size else candidates
            )

        for i, hashcode in enumerate(hashes):
            if not lines.size:
                reason = "empty_candidate_set"
            elif distances[i, 0] <= self.threshold[icon_type]:
                reason = "matched"
            else:
                reason = "distance_above_threshold"
            logger.info(
                f"Ship query: server={self._server_language()}, icon_type={icon_type}, "
                f"filters={filters}, threshold={self.threshold[icon_type]}, "
                f"split_retrofit={self.split_retrofit}, reason={reason}, hash={hashcode.code}"
            )
            logger.info(f"Ship query candidates: {candidates[i]}")
            if filters:
                logger.info(f"Ship query unfiltered candidates: {unfiltered[i]}")
