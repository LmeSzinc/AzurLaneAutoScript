from collections import Counter, defaultdict
from itertools import product

import module.config.server as server

from module.base.timer import Timer
from module.daemon.daemon_base import DaemonBase
from module.logger import logger
from module.retire.dock import DOCK_SCROLL, Dock
from module.ship_manager.data import ShipInfo
from module.ship_manager.db import ShipDatabase
from module.ship_manager.model import NATIONALITY_DISPLAY, RARITY_DISPLAY, TYPE_DISPLAY
from module.ship_manager.query import query_filter
from module.ship_manager.scan import ShipScanner
from module.ui.page import page_dock, page_main


def _breakthrough_codes(ships):
    # Research ships gain stars through development and never appear in Can Limit Break.
    for ship in ships:
        if ship.code is None or ship.level is None or not 70 <= ship.level <= 125:
            continue
        if not ShipInfo.is_research(ship.code):
            yield ship.code


class DockScanDaemon(DaemonBase, Dock):
    def _fast_scan_filters(self, collection):
        language = server.server.upper()
        codes_by_category = defaultdict(set)
        target_codes = set()
        for ship in ShipInfo().iter_ships():
            code = ship['code']
            faction = NATIONALITY_DISPLAY[ship['nationality']]
            forms = [ship]
            if 'retrofit' in ship:
                forms.append(ship['retrofit'])
            for form in forms:
                if not form.get('name', {}).get(language):
                    continue
                rarity = RARITY_DISPLAY[form.get('rarity', ship['rarity'])]
                ship_types = form.get('type', ship['type'])
                if not isinstance(ship_types, list):
                    ship_types = [ship_types]
                for ship_type in ship_types:
                    codes_by_category[TYPE_DISPLAY[ship_type], faction, rarity].add(code)
                progress = collection.get(code)
                if progress is None or progress.full_star is not True:
                    target_codes.add(code)

        groups = [
            tuple(frozenset((value,)) for value in category)
            for category, codes in sorted(codes_by_category.items())
            if codes & target_codes
        ]
        # Combining groups with two identical axes cannot add any categories.
        for axis in range(3):
            merged = {}
            for group in groups:
                key = group[:axis] + group[axis + 1:]
                merged[key] = merged.get(key, frozenset()) | group[axis]
            groups = [key[:axis] + (values,) + key[axis:] for key, values in merged.items()]

        logger.info('Incremental dock scan: {} target ship types in {} groups'.format(
            len(target_codes), len(groups)))
        plans = []
        for group in groups:
            codes = set()
            for category in product(*group):
                codes.update(codes_by_category[category])
            filters = dict(zip(('index', 'faction', 'rarity'), map(sorted, group)))
            plans.append((filters, len(codes & target_codes), len(codes)))
        return plans

    def _scan_dock(self, extra='no_limit', filters=None):
        self.dock_favourite_set(False, wait_loading=False)
        filters = filters or {'index': 'all', 'faction': 'all', 'rarity': 'all'}
        self.dock_filter_set(sort='level', extra=extra, **filters)
        self.dock_sort_method_dsc_set(True)
        if DOCK_SCROLL.appear(main=self):
            DOCK_SCROLL.set_top(main=self)
        self.handle_dock_cards_loading(skip_first_screenshot=False)
        scanner = ShipScanner()
        if filters['index'] == 'all':
            return scanner.multi_scan(self, delay=self.config.DockScan_Delay, level_order='desc')
        # Recognition priors mirror the UI categories, not individual target codes.
        with query_filter(type=filters['index'], nationality=filters['faction'], rarity=filters['rarity']):
            return scanner.multi_scan(self, delay=self.config.DockScan_Delay, level_order='desc')

    @staticmethod
    def _needs_full_star_confirmation(collection, ships):
        for code in _breakthrough_codes(ships):
            progress = collection.get(code)
            if progress is not None and progress.full_star is not True:
                return True
        return False

    def _confirm_full_star(self, collection, ships, breakable):
        # An unidentified filtered card could belong to any otherwise missing code.
        if any(ship.code is None or ship.level is None or not 1 <= ship.level <= 125
               for ship in breakable):
            logger.warning('Incomplete breakthrough observations; skip full-star confirmation')
            return 0
        current = Counter(_breakthrough_codes(ships))
        pending = Counter(_breakthrough_codes(breakable))
        for code, count in pending.items():
            if count > current[code]:
                logger.warning('Breakthrough count exceeds the full scan for code {}'.format(code))
        return collection.mark_full_star(
            code for code, count in current.items() if count > pending[code]
        )

    def run(self):
        logger.hr('Dock scan', level=1)
        with ShipDatabase(self.config.config_name) as database:
            plans = [(None, 0, 0)]
            if self.config.DockScan_FastScan:
                plans = self._fast_scan_filters(database.collection)
                if not plans:
                    logger.info('No ships require incremental scanning')
                    return
            reminder = Timer(10)
            for _ in self.loop(skip_first=False):
                if self.ui_page_appear(page_main):
                    break
                if reminder.reached_and_reset():
                    logger.info('Please switch to the main page to start dock scanning')
            self.ui_ensure(page_dock)

            for number, (filters, targets, coverage) in enumerate(plans, 1):
                if filters is not None:
                    logger.info('Incremental group {}/{}: {} targets, {} estimated ship types, {}'.format(
                        number, len(plans), targets, coverage, filters))
                # Keep the same scope for both scans, even after collection updates.
                ships = self._scan_dock(filters=filters)
                database.collection.observe(ships)
                updated = database.flush()
                logger.info('Dock scan completed: {} ships, {} collection records updated'.format(
                    len(ships), updated))

                if filters is not None and not self._needs_full_star_confirmation(database.collection, ships):
                    logger.info('Skip breakthrough scan: no eligible ship needs full-star confirmation')
                    continue

                logger.hr('Confirm full stars', level=2)
                breakable = self._scan_dock(extra='can_limit_break', filters=filters)
                database.collection.observe(breakable)
                confirmed = self._confirm_full_star(database.collection, ships, breakable)
                database.flush()
                logger.info('Full-star confirmation completed: {} records updated'.format(confirmed))
            logger.info('Ship database saved: {}'.format(database.path))
            if self.config.DockScan_FastScan:
                self.dock_reset()
