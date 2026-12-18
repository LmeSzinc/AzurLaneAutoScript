from collections import defaultdict
from typing import Any, Dict, FrozenSet, List, Optional, Tuple, Union

import module.config.server as server
import numpy as np
from module.base.decorator import cached_property
from module.logger import logger
from module.ship_manager.data import ShipInfo
from module.ship_manager.image_hash import ImageHash, pHash
from module.ship_manager.query.filter import InternalFilters, get_query_filters


POPCOUNT = np.array([bin(value).count("1") for value in range(256)], dtype=np.uint8)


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

        self.valid_lines_cache: Dict[
            Tuple[Any, ...],
            np.ndarray,
        ] = {}

    @property
    def ship_data(self):
        return self.ship_info.ship_data

    @cached_property
    def _loading_hash_matrix(self) -> np.ndarray:
        hashes = self.ship_info.load_loading_hashes()
        hash_bytes = (self.hash_size ** 2 + 7) // 8
        packed = b"".join(digest for digest in hashes.values() if digest)
        return np.frombuffer(packed, dtype=np.uint8).reshape(-1, hash_bytes)

    def has_loading_cards(self, hashes: List[ImageHash]) -> bool:
        """Check the batch against shared loading placeholders."""
        if not hashes:
            return False

        matrix = self._loading_hash_matrix
        packed = b"".join(hashcode.digest for hashcode in hashes)
        queries = np.frombuffer(packed, dtype=np.uint8).reshape(len(hashes), matrix.shape[1])
        xor = queries[:, None, :] ^ matrix
        distances = POPCOUNT[xor].sum(axis=-1)
        return bool((distances <= 60).any())

    def _get_index(self, icon_type: str) -> Dict[str, Any]:
        if icon_type not in self.icon_types:
            raise ValueError(f"Unknown icon type: {icon_type}")
        if icon_type not in self.indices:
            self.indices[icon_type] = self._build_index(icon_type)
        return self.indices[icon_type]

    def _build_index(self, icon_type: str) -> Dict[str, Any]:
        rows: List[Tuple[int, str, bool]] = []
        digests: List[bytes] = []
        form_groups = {field: defaultdict(list) for field in self.filter_fields}
        form_groups["server"] = defaultdict(list)

        row_to_form = []
        form_count = 0
        hashes = self.ship_info.load_hashes(icon_type)
        for ship in self.ship_data.values():
            ship_id = ship["id"]
            form_ids = {}
            for skin_name in ship.get("skins", []):
                digest = hashes.get(skin_name)
                if not digest:
                    continue

                for is_retrofit in self._row_forms(ship, skin_name):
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

                    rows.append((ship_id, skin_name, is_retrofit))
                    digests.append(digest)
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

    def _distances_from_lines(
        self,
        query_vector: np.ndarray,
        icon_type: str,
        lines: np.ndarray,
    ) -> np.ndarray:
        matrix = self._get_index(icon_type)["matrix"]
        return POPCOUNT[matrix[lines] ^ query_vector].sum(axis=1)

    def _debug_candidates(
        self,
        icon_type: str,
        lines: np.ndarray,
        distances: np.ndarray,
    ) -> List[dict]:
        rows = self._get_index(icon_type)["rows"]
        # Keep the nearest skin per identity and preserve base-first ties.
        seen = set()
        topk = []
        for local_idx in np.argsort(distances, kind="stable"):
            ship_id, skin_name, retrofit = rows[int(lines[local_idx])]
            identity = (ship_id, retrofit)
            if identity in seen:
                continue
            seen.add(identity)
            topk.append({
                "ship_id": ship_id,
                "skin_name": skin_name,
                "is_retrofit": retrofit,
                "distance": int(distances[local_idx]),
            })
            if len(topk) == 3:
                break
        return topk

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
        index = self._get_index(icon_type)
        self._server_language()
        if filters is None:
            filters = get_query_filters()

        matrix = index["matrix"]

        if matrix.size == 0:
            if debug:
                self._log_query_debug(hashcode, icon_type, filters, "empty_index")
            return None

        query_vector = np.frombuffer(hashcode.digest, dtype=np.uint8)

        if query_vector.size == 0:
            if debug:
                self._log_query_debug(hashcode, icon_type, filters, "empty_hashcode")
            return None

        if matrix.shape[1] != query_vector.shape[0]:
            raise ValueError(
                f"Hash byte length mismatch: "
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

        distances = self._distances_from_lines(query_vector, icon_type, valid_lines)
        nearest = int(distances.argmin())
        distance = int(distances[nearest])
        matched = distance <= self.threshold[icon_type]
        if debug:
            reason = "matched" if matched else "distance_above_threshold"
            self._log_query_debug(
                hashcode, icon_type, filters, reason,
                candidates=self._debug_candidates(icon_type, valid_lines, distances),
                query_vector=query_vector,
            )
        if matched:
            return int(valid_lines[nearest]), distance
        return None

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
        hashcode: ImageHash,
        icon_type: str,
        filters: Optional[InternalFilters],
        reason: str,
        candidates: Optional[List[dict]] = None,
        query_vector: Optional[np.ndarray] = None,
    ) -> None:
        """Emit replay diagnostics without retaining state on queries or ships."""
        logger.info(
            f"Ship query: server={self._server_language()}, icon_type={icon_type}, "
            f"filters={filters}, threshold={self.threshold[icon_type]}, "
            f"split_retrofit={self.split_retrofit}, reason={reason}, hash={hashcode.code}"
        )
        logger.info(f"Ship query candidates: {candidates or []}")
        if filters and query_vector is not None:
            # get_valid_lines still isolates candidates to the current server.
            lines = self.get_valid_lines(icon_type)
            distances = self._distances_from_lines(query_vector, icon_type, lines)
            unfiltered = self._debug_candidates(icon_type, lines, distances)
            logger.info(f"Ship query unfiltered candidates: {unfiltered}")
