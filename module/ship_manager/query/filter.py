from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Dict, FrozenSet, List, Optional, Set, Tuple, Union

AliasGroup = Union[str, Tuple[str, ...]]
ValueGroup = Union[Any, Tuple[Any, ...]]
AliasMap = Dict[AliasGroup, ValueGroup]
FilterMap = Dict[str, FrozenSet[Any]]
InternalFilters = Dict[str, FrozenSet[Any]]
FilterValue = Union[str, Tuple[str, ...], List[str], Set[str], FrozenSet[str]]


def _normalize_alias(value: str) -> str:
    return value.strip().casefold()


def _as_tuple(value):
    if isinstance(value, (tuple, list, set, frozenset)):
        return tuple(value)
    return (value,)


def build_filter_map(mapping: AliasMap) -> FilterMap:
    """
    Compile many-to-many alias declarations into alias -> internal values.

    Example:
        {
            ("N", "normal"): (2,),
            ("SSR", "super_rare"): (5,),
        }

    becomes:
        {
            "n": frozenset({2}),
            "normal": frozenset({2}),
            "ssr": frozenset({5}),
            "super_rare": frozenset({5}),
        }
    """
    result: Dict[str, set] = {}

    for aliases, values in mapping.items():
        aliases = _as_tuple(aliases)
        values = _as_tuple(values)

        for alias in aliases:
            key = _normalize_alias(str(alias))
            result.setdefault(key, set()).update(values)

    return {
        alias: frozenset(values)
        for alias, values in result.items()
    }


# Public aliases -> internal SHIP_DATA values.
# Fill these maps with human-readable aliases used by business code.
RARITY_MAP: AliasMap = {
    ("N", "NORMAL", "COMMON"): (2,),
    ("R", "RARE"): (3,),
    ("SR", "ELITE"): (4,),
    ("SSR", "SUPER_RARE", "PRIORITY"): (5,),
    ("UR", "ULTRA_RARE", "ULTRA", "DECISIVE"): (6,),
}


# Dock UI categories plus exact aliases for restricted fleet-slot entry.
TYPE_MAP: AliasMap = {
    "dd": (1, 20, 21),
    "cl": (2,),
    "ca": (3, 18),
    "bb": (4, 5),
    "bb_only" : (5,),
    "bc": (4,),
    "cv": (6, 7),
    "cv_only": (7,),
    "cvl": (6,),
    "repair": (12,),
    "ss": (8, 17),
    "vanguard": (1, 2, 3, 18, 19, 20, 23),
    "main": (4, 5, 6, 7, 10, 12, 13, 21, 24),
}
_ALL_TYPES = {
    ship_type
    for types in TYPE_MAP.values()
    for ship_type in _as_tuple(types)
}
# SF_S belongs to neither vanguard/main nor the dock's ss category.
_ALL_TYPES.add(22)
_DOCK_TYPE_ALIASES = frozenset({
    "dd", "cl", "ca", "bb", "cv", "repair", "ss",
})
_DOCK_TYPES = {
    ship_type
    for aliases, types in TYPE_MAP.items()
    if any(_normalize_alias(alias) in _DOCK_TYPE_ALIASES for alias in _as_tuple(aliases))
    for ship_type in _as_tuple(types)
}
TYPE_MAP["others"] = tuple(sorted(_ALL_TYPES - _DOCK_TYPES))


NATIONALITY_MAP: AliasMap = {
    ("US", "eagle"): (1,),
    ("EN", "royal"): (2,),
    ("JP", "sakura"): (3,),
    ("DE", "iron"): (4,),
    ("CN", "dragon"): (5,),
    ("IT", "sardegna"): (6,),
    ("SN", "northern"): (7,),
    ("FF", "iris"): (8,),
    ("VF", "vichya"): (9,),
    ("NL", "tulipa"): (11,),
    ("FM", "pedreria"): (12,),
    ("TP", "tempesta"): (96,),
    ("ASH", "meta"): (97,),
    "BULIN": (98,),
    "HDN": (101,),
    "BILI": (102,),
    "UWM": (103,),
    "KIZUNA": (104,),
    "HOLO": (105,),
    "DOA": (106,),
    "IMAS": (107,),
    "SSSS": (108,),
    "RYZA": (109,),
    "SENRAN": (110,),
    "TOLOVE": (111,),
    "BRS": (112,),
    "YUMIA": (113,),
    "DANMACHI": (114,),
    "DATEALIVE": (115,),
    "NIERAUTOMATA": (117,),
    "25DIMENSIONALSEDUCTION": (118,),
}
# The dock's "other" category contains named nationalities without a dedicated
# faction button. Derive it from the map so newly named nationalities join it.
_DOCK_FACTION_ALIASES = frozenset({
    "eagle", "royal", "sakura", "iron", "dragon", "sardegna", "northern",
    "iris", "vichya", "tulipa", "pedreria", "meta", "tempesta",
})
_ALL_NATIONALITIES = {
    nationality
    for values in NATIONALITY_MAP.values()
    for nationality in _as_tuple(values)
}
_DOCK_NATIONALITIES = {
    nationality
    for aliases, values in NATIONALITY_MAP.items()
    if any(_normalize_alias(alias) in _DOCK_FACTION_ALIASES for alias in _as_tuple(aliases))
    for nationality in _as_tuple(values)
}
NATIONALITY_MAP["other"] = tuple(sorted(_ALL_NATIONALITIES - _DOCK_NATIONALITIES))


RARITY_FILTER_MAP = build_filter_map(RARITY_MAP)
TYPE_FILTER_MAP = build_filter_map(TYPE_MAP)
NATIONALITY_FILTER_MAP = build_filter_map(NATIONALITY_MAP)


_QUERY_FILTERS: ContextVar[Optional[InternalFilters]] = ContextVar(
    "ship_query_filters",
    default=None,
)


def _map_filter_value(
    field: str,
    value: FilterValue,
    mapping: FilterMap,
) -> FrozenSet[Any]:
    aliases = _as_tuple(value)
    result = set()

    if not aliases:
        raise ValueError(f"{field} filter cannot be empty")

    for alias in aliases:
        key = _normalize_alias(str(alias))

        try:
            result.update(mapping[key])
        except KeyError:
            raise ValueError(
                f"Unknown {field} filter: {alias!r}"
            ) from None

    if not result:
        raise ValueError(f"{field} filter resolved to an empty candidate set")

    return frozenset(result)


def normalize_query_filter(
    *,
    rarity: Optional[FilterValue] = None,
    type: Optional[FilterValue] = None,
    nationality: Optional[FilterValue] = None,
) -> InternalFilters:
    """
    Convert public human-readable filters into Querier's canonical metadata keys.

    Values within one field are OR-ed. Different fields are AND-ed by Querier.
    """
    filters: InternalFilters = {}

    if rarity is not None:
        filters["rarity_id"] = _map_filter_value(
            "rarity",
            rarity,
            RARITY_FILTER_MAP,
        )

    if type is not None:
        filters["type_ids"] = _map_filter_value(
            "type",
            type,
            TYPE_FILTER_MAP,
        )

    if nationality is not None:
        filters["nationality_id"] = _map_filter_value(
            "nationality",
            nationality,
            NATIONALITY_FILTER_MAP,
        )

    return filters


def get_query_filters() -> Optional[InternalFilters]:
    return _QUERY_FILTERS.get()


@contextmanager
def query_filter(
    *,
    rarity: Optional[FilterValue] = None,
    type: Optional[FilterValue] = None,
    nationality: Optional[FilterValue] = None,
):
    """
    Apply recognition priors within the current query context.

    Nested contexts merge different fields and override the same field.
    """
    filters = normalize_query_filter(
        rarity=rarity,
        type=type,
        nationality=nationality,
    )

    current = _QUERY_FILTERS.get()
    merged = dict(current or {})
    merged.update(filters)

    token = _QUERY_FILTERS.set(merged or None)
    try:
        yield
    finally:
        _QUERY_FILTERS.reset(token)
