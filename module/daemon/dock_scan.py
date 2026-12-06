from collections import Counter

import module.config.server as server

from module.base.timer import Timer
from module.daemon.daemon_base import DaemonBase
from module.logger import logger
from module.retire.dock import DOCK_SCROLL, Dock
from module.ship_manager.db import ShipDatabase
from module.ship_manager.model import NATIONALITY_DISPLAY, RARITY_DISPLAY, TYPE_DISPLAY
from module.ship_manager.query_filter import query_filter
from module.ship_manager.ship_info import SHIP_DATA
from module.ship_manager.scanner import ShipScanner
from module.ui.page import page_dock, page_main


class DockScanDaemon(DaemonBase, Dock):
    def _fast_scan_filters(self, collection):
        language = server.server.upper()
        categories = {'index': set(), 'faction': set(), 'rarity': set()}
        targets = 0
        for ship in SHIP_DATA.values():
            progress = collection.get(ship['code'])
            if progress is not None and progress.full_star is True:
                continue
            forms = [ship]
            if 'retrofit' in ship:
                forms.append(ship['retrofit'])
            forms = [form for form in forms if form.get('name', {}).get(language)]
            if not forms:
                continue
            targets += 1
            categories['faction'].add(NATIONALITY_DISPLAY[ship['nationality']])
            for form in forms:
                categories['rarity'].add(RARITY_DISPLAY[form.get('rarity', ship['rarity'])])
                ship_types = form.get('type', ship['type'])
                if not isinstance(ship_types, list):
                    ship_types = [ship_types]
                categories['index'].update(TYPE_DISPLAY[value] for value in ship_types)

        logger.info('Incremental dock scan: {} target ship types'.format(targets))
        if not targets:
            return None
        return {key: sorted(values) for key, values in categories.items()}

    def _scan_dock(self, extra='no_limit', filters=None):
        self.dock_favourite_set(False, wait_loading=False)
        filters = filters or {'index': 'all', 'faction': 'all', 'rarity': 'all'}
        self.dock_filter_set(sort='level', extra=extra, **filters)
        self.dock_sort_method_dsc_set(True)
        if DOCK_SCROLL.appear(main=self):
            DOCK_SCROLL.set_top(main=self)
        self.handle_dock_cards_loading(skip_first_screenshot=False)
        scanner = ShipScanner(enable_scanners={'level'})
        if filters['index'] == 'all':
            return scanner.multi_scan(self, delay=self.config.DockScan_Delay, level_order='desc')
        # Recognition priors mirror the UI categories, not individual target codes.
        with query_filter(type=filters['index'], nationality=filters['faction'], rarity=filters['rarity']):
            return scanner.multi_scan(self, delay=self.config.DockScan_Delay, level_order='desc')

    def _confirm_full_star(self, collection, ships, breakable):
        # An unidentified filtered card could belong to any otherwise missing code.
        if any(ship.code is None or ship.level is None or not 1 <= ship.level <= 125
               for ship in breakable):
            logger.warning('Incomplete breakthrough observations; skip full-star confirmation')
            return 0
        current = Counter(
            ship.code for ship in ships
            if ship.code is not None and ship.level is not None and 70 <= ship.level <= 125
        )
        pending = Counter(ship.code for ship in breakable if ship.level >= 70)
        for code, count in pending.items():
            if count > current[code]:
                logger.warning('Breakthrough count exceeds the full scan for code {}'.format(code))
        return collection.mark_full_star(
            code for code, count in current.items() if count > pending[code]
        )

    def run(self):
        logger.hr('Dock scan', level=1)
        with ShipDatabase(self.config.config_name) as database:
            filters = {}
            if self.config.DockScan_FastScan:
                filters = self._fast_scan_filters(database.collection)
                if filters is None:
                    logger.info('No ships require incremental scanning')
                    return
            reminder = Timer(10)
            for _ in self.loop(skip_first=False):
                if self.ui_page_appear(page_main):
                    break
                if reminder.reached_and_reset():
                    logger.info('Please switch to the main page to start dock scanning')
            self.ui_ensure(page_dock)

            # Keep the same scope for both scans, even after collection updates.
            ships = self._scan_dock(filters=filters)
            database.collection.observe(ships)
            updated = database.flush()
            logger.info('Dock scan completed: {} ships, {} collection records updated'.format(
                len(ships), updated))

            logger.hr('Confirm full stars', level=2)
            breakable = self._scan_dock(extra='can_limit_break', filters=filters)
            database.collection.observe(breakable)
            confirmed = self._confirm_full_star(database.collection, ships, breakable)
            database.flush()
            logger.info('Full-star confirmation completed: {} records updated'.format(confirmed))
            logger.info('Ship database saved: {}'.format(database.path))
            if self.config.DockScan_FastScan:
                self.dock_reset()
