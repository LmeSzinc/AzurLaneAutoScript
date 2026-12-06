from typing import Any, Dict, FrozenSet, List, Optional, Tuple, Union

import module.config.server as server
import numpy as np
from module.exception import ScriptError
from module.logger import logger
from module.ship_manager.image_hash import pHash
from module.ship_manager.query_filter import InternalFilters, get_query_filters
from module.ship_manager.ship_info import HASH_INFO, SHIP_DATA


class ShipQuerier:
    """
    Ship identity resolver.

    Query filters are canonical recognition priors produced by query_filter.py,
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
    ) -> None:
        self.ship_data = SHIP_DATA

        if HASH_INFO["method"] != "pHash":
            raise ScriptError(f"Unsupported ship hash method: {HASH_INFO['method']!r}; expected 'pHash'")
        self.hash_method = pHash
        self.hash_size = HASH_INFO["size"]
        self.icon_types = tuple(HASH_INFO["icon_types"])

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

        self.indices = {
            icon_type: self._build_index(icon_type)
            for icon_type in self.icon_types
        }

        self.valid_lines_cache: Dict[
            Tuple[Any, ...],
            np.ndarray,
        ] = {}

    def _build_index(self, icon_type: str) -> Dict[str, Any]:
        rows: List[Tuple[int, str, bool]] = []
        vectors: List[np.ndarray] = []

        for ship in self.ship_data.values():
            ship_id = ship["id"]

            for skin_name in ship.get("skins", []):
                hashcode = (
                    ship.get("hash", {})
                    .get(skin_name, {})
                    .get(icon_type)
                )

                if not hashcode:
                    continue

                for is_retrofit in self._row_forms(ship, skin_name):
                    rows.append((ship_id, skin_name, is_retrofit))
                    vectors.append(self.convert(hashcode))

        if vectors:
            matrix = np.asarray(vectors, dtype=np.uint8)
        else:
            matrix = np.empty((0, 0), dtype=np.uint8)

        return {
            "matrix": matrix,
            "rows": rows,
        }

    def convert(self, hashcode: str) -> np.ndarray:
        if not isinstance(hashcode, str):
            raise TypeError(
                f"hashcode must be str, got {type(hashcode)}"
            )

        if not hashcode:
            return np.empty((0,), dtype=np.uint8)

        if len(hashcode) % 2 != 0:
            raise ValueError(
                f"Invalid hash length: {len(hashcode)}"
            )

        data = np.fromiter(
            (
                int(hashcode[i:i + 2], 16)
                for i in range(0, len(hashcode), 2)
            ),
            dtype=np.uint8,
        )
        return np.unpackbits(data)

    @staticmethod
    def _is_retrofit_skin(skin_name: str) -> bool:
        return skin_name.endswith("_g")

    def _row_forms(self, ship: dict, skin_name: str) -> Tuple[bool, ...]:
        """Return the possible forms for one skin in stable preference order."""
        if not self.split_retrofit or "retrofit" not in ship:
            return (False,)
        if self._is_retrofit_skin(skin_name):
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

    def _freeze_filters(
        self,
        filters: Optional[InternalFilters],
    ):
        if not filters:
            return None

        return tuple(
            sorted(
                (key, tuple(sorted(value)))
                for key, value in filters.items()
            )
        )

    def build_mask(
        self,
        icon_type: str,
        filters: Optional[InternalFilters] = None,
    ) -> np.ndarray:
        if icon_type not in self.indices:
            raise ValueError(f"Unknown icon type: {icon_type}")

        rows = self.indices[icon_type]["rows"]

        self._server_language()
        filters = filters or {}
        unknown = set(filters) - self.filter_fields
        if unknown:
            raise ValueError(
                f"Unknown query filter fields: {sorted(unknown)}"
            )

        mask = np.ones(len(rows), dtype=bool)

        for line, (ship_id, _, is_retrofit) in enumerate(rows):
            ship = self.ship_data[str(ship_id)]
            form = ship.get("retrofit", {}) if is_retrofit else ship
            if not self._server_name(form):
                mask[line] = False
                continue

            meta = self.get_row_metadata(
                ship_id,
                is_retrofit,
            )

            for key, expected in filters.items():
                if key == "ship_id":
                    matches = ship_id in expected
                elif key == "type_ids":
                    matches = bool(meta[key] & expected)
                else:
                    matches = meta.get(key) in expected
                if not matches:
                    mask[line] = False
                    break

        return mask

    def get_valid_lines(
        self,
        icon_type: str,
        filters: Optional[InternalFilters] = None,
    ) -> np.ndarray:
        cache_key = (
            self._server_language(),
            icon_type,
            self._freeze_filters(filters),
            self.split_retrofit,
        )

        cached = self.valid_lines_cache.get(cache_key)
        if cached is not None:
            return cached

        mask = self.build_mask(icon_type, filters)
        valid_lines = np.flatnonzero(mask)

        self.valid_lines_cache[cache_key] = valid_lines
        return valid_lines

    def _top1_from_lines(
        self,
        query_vector: np.ndarray,
        icon_type: str,
        lines: np.ndarray,
        debug: bool = False,
    ) -> Optional[dict]:
        if lines.size == 0:
            return None

        index = self.indices[icon_type]
        matrix = index["matrix"]
        rows = index["rows"]

        sub_matrix = matrix[lines]
        distance = np.sum(
            sub_matrix ^ query_vector,
            axis=1,
        )

        local_best = int(distance.argmin())
        line = int(lines[local_best])
        best_dist = int(distance[local_best])
        ship_id, skin_name, is_retrofit = rows[line]

        result = {
            "ship_id": ship_id,
            "skin_name": skin_name,
            "is_retrofit": is_retrofit,
            "distance": best_dist,
        }

        if debug:
            # Keep the nearest skin per identity; preserve base-first ties.
            seen = set()
            topk = []
            for local_idx in np.argsort(distance, kind="stable"):
                candidate_id, candidate_skin, retrofit = rows[int(lines[local_idx])]
                identity = (candidate_id, retrofit)
                if identity in seen:
                    continue
                seen.add(identity)
                topk.append({
                    "ship_id": candidate_id,
                    "skin_name": candidate_skin,
                    "is_retrofit": retrofit,
                    "distance": int(distance[local_idx]),
                })
                if len(topk) == 3:
                    break
            result["topk"] = topk

        return result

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
        best: dict,
        filters: Optional[InternalFilters],
    ) -> dict:
        ship_id = best["ship_id"]
        is_retrofit = best["is_retrofit"]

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

    def query(
        self,
        hashcode: str,
        icon_type: str = "shipyardicon",
        filters: Optional[InternalFilters] = None,
        debug: bool = False,
    ) -> Optional[dict]:
        if icon_type not in self.indices:
            raise ValueError(f"Unknown icon type: {icon_type}")

        self._server_language()
        if filters is None:
            filters = get_query_filters()

        index = self.indices[icon_type]
        matrix = index["matrix"]

        if matrix.size == 0:
            if debug:
                self._log_query_debug(hashcode, icon_type, filters, "empty_index")
            return None

        query_vector = self.convert(hashcode)

        if query_vector.size == 0:
            if debug:
                self._log_query_debug(hashcode, icon_type, filters, "empty_hashcode")
            return None

        if matrix.shape[1] != query_vector.shape[0]:
            raise ValueError(
                f"Hash bit length mismatch: "
                f"query={query_vector.shape[0]}, "
                f"database={matrix.shape[1]}"
            )

        valid_lines = self.get_valid_lines(
            icon_type,
            filters,
        )

        if valid_lines.size == 0:
            if debug:
                self._log_query_debug(
                    hashcode, icon_type, filters, "empty_candidate_set",
                    query_vector=query_vector,
                )
            return None

        filtered_best = self._top1_from_lines(
            query_vector,
            icon_type,
            valid_lines,
            debug=debug,
        )

        threshold = self.threshold[icon_type]
        best_dist = filtered_best["distance"]

        if debug:
            reason = "matched" if best_dist <= threshold else "distance_above_threshold"
            self._log_query_debug(
                hashcode, icon_type, filters, reason,
                best=filtered_best, query_vector=query_vector,
            )

        if best_dist > threshold:
            return None

        result = self._format_result(
            best=filtered_best,
            filters=filters,
        )
        # Preserve the observed hash, not the matched database hash.
        result["hashcode"] = self.hash_method(hashcode)

        return result

    def _log_query_debug(
        self,
        hashcode: str,
        icon_type: str,
        filters: Optional[InternalFilters],
        reason: str,
        best: Optional[dict] = None,
        query_vector: Optional[np.ndarray] = None,
    ) -> None:
        """Emit replay diagnostics without retaining state on queries or ships."""
        logger.info(
            f"Ship query: server={self._server_language()}, icon_type={icon_type}, "
            f"filters={filters}, threshold={self.threshold[icon_type]}, "
            f"split_retrofit={self.split_retrofit}, reason={reason}, hash={hashcode}"
        )
        logger.info(f"Ship query candidates: {best['topk'] if best else []}")
        if filters and query_vector is not None:
            # get_valid_lines still isolates candidates to the current server.
            unfiltered = self._top1_from_lines(
                query_vector, icon_type, self.get_valid_lines(icon_type), debug=True,
            )
            logger.info(
                f"Ship query unfiltered candidates: {unfiltered['topk'] if unfiltered else []}"
            )


Querier = ShipQuerier()
