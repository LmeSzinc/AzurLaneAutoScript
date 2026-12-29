from dataclasses import dataclass, replace
from typing import Dict, Iterable, Optional, Set, TYPE_CHECKING

from module.ship_manager.data import ShipInfo

if TYPE_CHECKING:
    from module.ship_manager.model import Ship


def infer_full_star(ship_id: int, level: Optional[int], ship_info: Optional[ShipInfo] = None) -> Optional[bool]:
    """Infer only positive historical progress from a confirmed base identity."""
    if level is None or level <= 100:
        return None
    definition = (ship_info if ship_info is not None else ShipInfo()).get_ship(ship_id)
    if definition is None:
        return None
    if (ShipInfo.is_research(definition['code'])
            or definition['nationality'] == 97
            or definition['rarity'] == 6):
        return None
    return True


@dataclass(frozen=True)
class CollectionProgress:
    ship_id: int
    code: int
    max_level: Optional[int] = None
    full_star: Optional[bool] = None


class ShipCollection:
    """Historical progress keyed by code, independent of individual ship copies."""

    def __init__(self, database):
        self._database = database
        self._records: Dict[int, CollectionProgress] = {}
        self._dirty_codes: Set[int] = set()
        for row in database.read_collection():
            progress = CollectionProgress(
                ship_id=row['ship_id'],
                code=row['code'],
                max_level=row['max_level'],
                full_star=bool(row['full_star']) if row['full_star'] is not None else None,
            )
            self._records[progress.code] = progress

    def __len__(self):
        return len(self._records)

    def __contains__(self, code):
        return code in self._records

    def get(self, code):
        return self._records.get(code)

    def values(self):
        return self._records.values()

    @property
    def codes(self):
        return frozenset(self._records)

    @property
    def dirty_codes(self):
        return frozenset(self._dirty_codes)

    def observe(self, ships: 'Iterable[Ship]') -> int:
        """Merge recognized observations in memory; return the number of changed codes.

        Any page can contribute. Unidentified ships are ignored; absent or invalid
        levels still prove acquisition but cannot advance training progress.
        """
        changed = set()
        ship_info = ShipInfo()
        for ship in ships:
            if ship.ship_id is None or ship.code is None:
                continue
            code = int(ship.code)
            ship_id = int(ship.ship_id)
            level = int(ship.level) if ship.level is not None else None
            if level is not None and not 1 <= level <= 125:
                level = None
            previous = self._records.get(code)
            if previous is not None:
                if level is None or (previous.max_level is not None and previous.max_level > level):
                    level = previous.max_level
                full_star = previous.full_star
            else:
                full_star = None

            if infer_full_star(ship_id, level, ship_info) is True:
                full_star = True
            progress = CollectionProgress(ship_id, code, level, full_star)
            if progress != previous:
                self._records[code] = progress
                self._dirty_codes.add(code)
                changed.add(code)
        return len(changed)

    def mark_full_star(self, codes: Iterable[int]) -> int:
        """Record confirmed achievements without downgrading existing progress."""
        changed = 0
        for code in set(codes):
            previous = self._records.get(code)
            if previous is None or previous.full_star is True:
                continue
            self._records[code] = replace(previous, full_star=True)
            self._dirty_codes.add(code)
            changed += 1
        return changed

    def flush(self) -> int:
        """Persist changed codes atomically; retain dirty state on failure."""
        if not self._dirty_codes:
            return 0
        codes = tuple(self._dirty_codes)
        records = [self._records[code] for code in codes]
        with self._database.transaction() as connection:
            # INSERT + UPDATE also supports older SQLite builds bundled with Python.
            connection.executemany(
                'INSERT INTO ship_collection (ship_id, code) '
                'SELECT ?, ? WHERE NOT EXISTS '
                '(SELECT 1 FROM ship_collection WHERE ship_id = ?)',
                [(record.ship_id, record.code, record.ship_id) for record in records],
            )
            connection.executemany('''
                UPDATE ship_collection
                SET code = ?,
                    max_level = CASE
                        WHEN max_level IS NULL OR max_level < ? THEN ?
                        ELSE max_level
                    END,
                    full_star = CASE
                        WHEN full_star = 1 OR ? = 1 THEN 1
                        ELSE COALESCE(?, full_star)
                    END
                WHERE ship_id = ?
            ''', [
                (record.code, record.max_level, record.max_level,
                 record.full_star, record.full_star, record.ship_id)
                for record in records
            ])
        self._dirty_codes.difference_update(codes)
        return len(records)
