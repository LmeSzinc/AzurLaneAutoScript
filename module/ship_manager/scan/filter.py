"""Compile reusable business predicates for scanned ships."""

from typing import Any, Callable

from module.exception import ScriptError
from module.ship_manager.model import UNKNOWN, Ship
from module.ship_manager.query.filter import normalize_query_filter

MULTIPLE = (list, set, frozenset)
RANGE = tuple

# Gems farming and retirement only excluded battle, commission and event fleet.
LEGACY_FREE_STATUSES = frozenset({
    "free", "support", "challenge", "exercise", "opsi", "hard", "rest", "train", "tactics", "secretary",
})

_MATCH_BOUNDS = {"level": (1, 125), "emotion": (0, 150), "intimacy": (0, 200), "fleet": (0, 6)}
_MATCH_ID_FIELDS = {
    "rarity": "rarity_id", "type": "type_ids", "nationality": "nationality_id",
}


def _validate_range(expected) -> None:
    if len(expected) != 2:
        raise ScriptError("A range must have exactly two endpoints")
    if any(not isinstance(item, int) for item in expected):
        raise ScriptError("Range endpoints must be integers")
    if expected[0] > expected[1]:
        raise ScriptError("Range lower bound exceeds upper bound")


def _validate_limit(name: str, expected) -> None:
    """Validate an active business condition once, before alias conversion."""
    bounds = _MATCH_BOUNDS.get(name)
    items = expected if isinstance(expected, (RANGE,) + MULTIPLE) else (expected,)
    if isinstance(expected, RANGE):
        if bounds is None:
            raise ScriptError(f"{name}: ranges are only supported for {', '.join(_MATCH_BOUNDS)}")
        try:
            _validate_range(expected)
        except ScriptError as exc:
            raise ScriptError(f"{name}: {exc}") from exc
    else:
        expected_type = int if bounds is not None or name == "ship_id" else str
        if any(not isinstance(item, expected_type) for item in items):
            raise ScriptError(f"{name}: expected {expected_type.__name__} conditions")
    if bounds is not None and any(not bounds[0] <= item <= bounds[1] for item in items):
        raise ScriptError(f"{name}: conditions must be within {bounds[0]}..{bounds[1]}")


def _compile_condition(expected, *, multiple_value: bool = False) -> Callable[[Any], bool]:
    """Select the comparison once and capture an immutable condition."""
    if multiple_value:
        choices = frozenset(expected)
        return lambda value: bool(value & choices)
    if isinstance(expected, RANGE):
        lower, upper = expected
        return lambda value: lower <= value <= upper
    if isinstance(expected, MULTIPLE):
        choices = frozenset(expected)
        return lambda value: value in choices
    return lambda value: value == expected


def compile_ship_filter(
    *, ship_id=None, rarity=None, type=None, nationality=None,
    level=None, emotion=None, intimacy=None, fleet=None, status=None,
) -> Callable[[Ship], bool]:
    """Compile explicit conditions once for use with filter() or comprehensions.

    None and empty lists/sets mean unrestricted. Nonempty lists/sets mean OR;
    tuples are inclusive integer ranges only for level, emotion, intimacy and fleet.
    Classification aliases use query_filter's case-insensitive maps, without
    reading its context: cv means CV + CVL, cv_only means CV, cvl means CVL.
    Ship types match by nonempty intersection: unresolved switchable types
    can match either position, without asserting which position is active.
    ship_id accepts an integer or a collection of integers, without ranges;
    status uses exact strings. Invalid conditions raise ScriptError at
    compile time, even for an empty ship list. Missing data fails only active
    conditions. No conditions produces a predicate that always returns True.

    Example:
        matches = compile_ship_filter(type="cv", level=(1, 31), fleet=0)
        candidates = list(filter(matches, ships))
        matches = compile_ship_filter(ship_id=10602)  # Bogue
    """
    conditions = {
        "ship_id": ship_id, "rarity": rarity, "type": type,
        "nationality": nationality, "level": level,
        "emotion": emotion, "intimacy": intimacy, "fleet": fleet, "status": status,
    }
    compiled = []
    for key, expected in conditions.items():
        if expected is None or (isinstance(expected, MULTIPLE) and not expected):
            continue
        _validate_limit(key, expected)
        field_name = _MATCH_ID_FIELDS.get(key, key)
        if key in _MATCH_ID_FIELDS:
            try:
                filters = normalize_query_filter(**{key: expected})
            except ValueError as exc:
                raise ScriptError(f"compile_ship_filter({key}): {exc}") from exc
            expected = filters[field_name]
        compiled.append((field_name, _compile_condition(expected, multiple_value=key == "type")))

    compiled_conditions = tuple(compiled)

    def matches(ship: Ship) -> bool:
        for field_name, predicate in compiled_conditions:
            value = getattr(ship, field_name)
            if value is None or value == UNKNOWN:
                return False
            if not predicate(value):
                return False
        return True

    return matches
