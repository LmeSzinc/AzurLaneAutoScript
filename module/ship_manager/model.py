from dataclasses import dataclass, field
from typing import Any, Dict, FrozenSet, Optional

from module.ship_manager.image_hash import ImageHash
from module.ship_manager.query.filter import (
    NATIONALITY_FILTER_MAP,
    RARITY_FILTER_MAP,
    TYPE_FILTER_MAP,
)

UNKNOWN = "_UNK_"

# Canonical display names. Missing entries display UNKNOWN; IDs stay intact.
# Align rarity display labels with the dock filter's option names.
RARITY_DISPLAY: Dict[int, str] = {
    rarity_id: category
    for category in ("common", "rare", "elite", "super_rare", "ultra")
    for rarity_id in RARITY_FILTER_MAP[category]
}
# Use dock UI categories, excluding overlapping broad groups and exact aliases.
TYPE_DISPLAY: Dict[int, str] = {
    type_id: category
    for category in ("dd", "cl", "ca", "bb", "cv", "repair", "ss", "others")
    for type_id in TYPE_FILTER_MAP[category]
}
NATIONALITY_DISPLAY: Dict[int, str] = {
    nationality_id: category
    for category in (
        "eagle", "royal", "sakura", "iron", "dragon", "sardegna", "northern",
        "iris", "vichya", "tulipa", "pedreria", "meta", "tempesta", "other",
    )
    for nationality_id in NATIONALITY_FILTER_MAP[category]
}


@dataclass(repr=False)
class Ship:
    # Display fields
    name: str = UNKNOWN
    rarity: str = field(default=UNKNOWN, init=False)
    type: str = field(default=UNKNOWN, init=False)
    nationality: str = field(default=UNKNOWN, init=False)
    level: Optional[int] = None
    emotion: Optional[int] = None
    intimacy: Optional[int] = None
    fleet: Optional[int] = None
    status: Optional[str] = None
    button: Any = field(default=None, repr=False)

    # metadata
    ship_id: Optional[int] = field(default=None, repr=False)
    code: Optional[int] = field(default=None, repr=False)
    rarity_id: Optional[int] = field(default=None, repr=False)
    type_ids: FrozenSet[int] = field(default_factory=frozenset, repr=False)
    nationality_id: Optional[int] = field(default=None, repr=False)
    hashcode: Optional[ImageHash] = field(default=None, repr=False)

    def __post_init__(self) -> None:
        # Classification IDs are stable after initialization; OCR values may change.
        self.rarity = RARITY_DISPLAY.get(self.rarity_id, UNKNOWN)
        self.type_ids = frozenset(self.type_ids)
        type_names = {TYPE_DISPLAY.get(type_id, UNKNOWN) for type_id in self.type_ids}
        self.type = next(iter(type_names)) if len(type_names) == 1 else UNKNOWN
        self.nationality = NATIONALITY_DISPLAY.get(self.nationality_id, UNKNOWN)

    def __repr__(self) -> str:
        valid_fields = []

        display_fields = (
            "name",
            "rarity",
            "type",
            "nationality",
            "level",
            "emotion",
            "intimacy",
            "fleet",
            "status",
            "button",
        )

        for name in display_fields:
            value = getattr(self, name)

            if value is None:
                continue

            valid_fields.append(f"{name}={value!r}")

        return f"{self.__class__.__name__}({', '.join(valid_fields)})"
