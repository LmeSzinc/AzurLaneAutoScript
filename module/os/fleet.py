import re

import inflection
import numpy as np

from module.base.button import Button, ButtonGrid
from module.base.filter import Filter
from module.base.timer import Timer
from module.base.utils import point_limit
from module.config.utils import dict_to_kv
from module.exception import GameStuckError, MapWalkError
from module.handler.assets import MAINTENANCE_ANNOUNCE, STORY_SKIP_3
from module.logger import logger
from module.map.fleet import Fleet
from module.map.map_grids import SelectedGrids
from module.map_detection.utils import area2corner, corner2inner
from module.ocr.ocr import Ocr
from module.os.assets import FLEET_EMP_DEBUFF, MAP_EXIT, MAP_GOTO_GLOBE, STRONGHOLD_PERCENTAGE, TEMPLATE_EMPTY_HP
from module.os.camera import OSCamera
from module.os.map_base import OSCampaignMap
from module.os_ash.ash import OSAsh
from module.os_combat.combat import Combat, ContinuousCombat, BATTLE_PREPARATION, SIREN_PREPARATION
from module.os_handler.assets import AUTO_SEARCH_REWARD, CLICK_SAFE_AREA, IN_MAP, PORT_ENTER
from module.os_shop.assets import PORT_SUPPLY_CHECK
from module.ui.assets import BACK_ARROW

FLEET_FILTER = Filter(regex=re.compile(r'fleet-?(\d)'), attr=('fleet',), preset=('callsubmarine',))


def limit_walk(location, step=3):
    x, y = location
    if abs(x) > 0:
        x = min(abs(x), step - abs(y)) * x // abs(x)
    return x, y


def radar_waypoint(location, has_fleet_step=False):
    """Clip a radar destination to the visible sea before applying the step limit.

    Args:
        location: Grid offset (dx, dy) from the current fleet. Right and down are positive.
        has_fleet_step (bool): Limit the waypoint to three tiles of movement.
    """
    waypoint = point_limit(location, area=(-4, -2, 3, 2))
    return limit_walk(waypoint) if has_fleet_step else waypoint


class BossFleet:
    def __init__(self, fleet_index):
        self.fleet_index = fleet_index
        self.fleet = str(fleet_index)
        self.standby_loca = (0, 0)  # Offset from the boss. Zero means no standby slot assigned.

    def __str__(self):
        return f'Fleet-{self.fleet}'

    __repr__ = __str__

    def __eq__(self, other):
        return str(self) == str(other)


class PercentageOcr(Ocr):
    def __init__(self, *args, **kwargs):
        kwargs['lang'] = 'azur_lane'
        super().__init__(*args, **kwargs)

    def pre_process(self, image):
        image = super().pre_process(image)
        image = np.pad(image, ((2, 2), (0, 0)), mode='constant', constant_values=255)
        return image


FLEET_LOW_RESOLVE = Button(
    area=(294, 76, 339, 121), color=(255, 44, 33), button=(294, 76, 339, 121),
    name='FLEET_LOW_RESOLVE')


class OSFleet(OSCamera, Combat, Fleet, OSAsh):
    def _goto(self, location, expected=''):
        super()._goto(location, expected)
        self.predict_radar()
        self.map.show()

        if self.handle_ash_beacon_attack():
            # After ash attack, camera refocus to current fleet.
            self.camera = location
            self.update()

    def map_data_init(self, map_=None):
        """
        Create new map object, and use the shape of current zone
        """
        map_ = OSCampaignMap()
        map_.shape = self.zone.shape
        super().map_data_init(map_)

    def map_control_init(self):
        """
        Remove non-exist things like strategy, round.
        """
        # self.handle_strategy(index=1 if not self.fleets_reversed() else 2)
        self.update()
        # if self.handle_fleet_reverse():
        #     self.handle_strategy(index=1)
        self.hp_reset()
        self.hp_get()
        self.lv_reset()
        self.lv_get()
        self.ensure_edge_insight(preset=self.map.in_map_swipe_preset_data, swipe_limit=(6, 5))
        # self.full_scan(must_scan=self.map.camera_data_spawn_point)
        # self.find_current_fleet()
        # self.find_path_initial()
        # self.map.show_cost()
        # self.round_reset()
        # self.round_battle()

    def find_current_fleet(self):
        self.fleet_1 = self.camera

    @property
    def _walk_sight(self):
        sight = (-4, -1, 3, 2)
        return sight

    _os_map_event_handled = False

    def ambush_color_initial(self):
        self._os_map_event_handled = False

    def handle_ambush(self):
        """
        Treat map events as ambush, to trigger walk retrying
        """
        if self.handle_map_get_items():
            self._os_map_event_handled = True
            self.device.sleep(0.3)
            self.device.screenshot()
            return True
        elif self.handle_map_event():
            self.ensure_no_map_event()
            self._os_map_event_handled = True
            return True
        else:
            return False

    def handle_mystery(self, button=None):
        """
        After handle_ambush, if fleet has arrived, treat it as mystery, otherwise just ambush.
        """
        if self._os_map_event_handled and button.predict_fleet() and button.predict_current_fleet():
            return 'get_item'
        else:
            return False

    @staticmethod
    def _get_goto_expected(grid):
        """
        Argument `expected` used in _goto()
        """
        if grid.is_enemy:
            return 'combat'
        elif grid.is_resource or grid.is_meowfficer or grid.is_exclamation:
            return 'mystery'
        else:
            return ''

    def _hp_grid(self):
        hp_grid = super()._hp_grid()

        # Location of six HP bar, according to respective server for os
        if self.config.SERVER == 'en':
            hp_grid = ButtonGrid(origin=(35, 205), delta=(0, 100), button_shape=(66, 3), grid_shape=(1, 6))
        elif self.config.SERVER == 'jp':
            pass
        else:
            pass

        return hp_grid

    def hp_retreat_triggered(self):
        return False

    need_repair = [False, False, False, False, False, False]

    def hp_get(self):
        """
        Calculate current HP, also detects the wrench (Ship died, need to repair)
        """
        super().hp_get()
        ship_icon = self._hp_grid().crop((0, -67, 67, 0))
        need_repair = [TEMPLATE_EMPTY_HP.match(self.image_crop(button, copy=False)) for button in ship_icon.buttons]
        self.need_repair = need_repair
        logger.attr('Repair icon', need_repair)

        if any(need_repair):
            for index, repair in enumerate(need_repair):
                if repair:
                    self._hp_has_ship[self.fleet_current_index][index] = True
                    self._hp[self.fleet_current_index][index] = 0

            logger.attr('HP', ' '.join(
                [str(int(data * 100)).rjust(3) + '%' if use else '____'
                 for data, use in zip(self.hp, self.hp_has_ship)]))

        return self.hp

    def lv_get(self, after_battle=False):
        pass

    def fleet_low_resolve_appear(self):
        """
        Whether low resolve debuff appears on current fleet
        """
        return self.image_color_count(
            FLEET_LOW_RESOLVE, color=FLEET_LOW_RESOLVE.color, threshold=30, count=250)

    def get_sea_grids(self):
        """
        Get sea grids on current view

        Returns:
            SelectedGrids:
        """
        sea = []
        for local in self.view:
            if not local.predict_sea() or local.predict_current_fleet():
                continue
            # local = np.array(location) - self.camera + self.view.center_loca
            location = np.array(local.location) + self.camera - self.view.center_loca
            location = tuple(location.tolist())
            if location == self.fleet_current or location not in self.map:
                continue
            sea.append(self.map[location])

        if len(self.fleet_current):
            center = self.fleet_current
        else:
            center = self.camera
        return SelectedGrids(sea).sort_by_camera_distance(center)

    def wait_until_camera_stable(self, skip_first_screenshot=True):
        """
        Wait until homo_loca stabled.
        DETECTION_BACKEND must be 'homography'.
        """
        logger.hr('Wait until camera stable')
        record = None
        confirm_timer = Timer(0.6, count=2).start()
        for _ in self.loop(skip_first=skip_first_screenshot):
            if self.handle_tb_message():
                record = None
                confirm_timer.reset()
                continue
            self.update_os()
            current = self.view.backend.homo_loca
            logger.attr('homo_loca', current)
            if record is None or (current is not None and np.linalg.norm(np.subtract(current, record)) < 3):
                if confirm_timer.reached():
                    break
            else:
                confirm_timer.reset()

            record = current

        logger.info('Camera stabled')

    def os_goto(self, grid, wait_for='stop', drop=None, early_stop=None):
        """Click a grid and wait for a stable map after any required interaction.

        After a full dock interrupts combat, locate the fleet again and retry.
        The dock handler manages enhancement, retirement and any failures.

        Args:
            grid (OSGrid): A grid in the current predicted view.
            wait_for (str): 'stop' for movement alone, or one of 'story',
                'get_items', 'akashi', 'combat'. Use 'get_items' to wait
                through dialogue and optional item confirmation for a reward.
            drop (DropImage): Optional drop recorder.
            early_stop (callable): For 'stop' only, return early if this check
                succeeds on an idle map frame after movement. Otherwise wait
                for the usual stable map.

        Returns:
            str: The requested interaction once the map is stable. 'story'
            covers dialogue choices, confirmations and skipped scenes.
            It does not confirm which option was selected. Visiting the shop
            returns 'akashi' even if there was dialogue before entry.
            'stopped' means movement ended. 'recheck' asks the caller to rescan
            if no movement was detected or the engagement marker is ambiguous or missing.
            Neither proves arrival.
            Combat returns 'combat' after post-battle map events settle, for
            any wait condition. A map info bar while stopped before the first
            interaction returns 'unreachable'.

        Raises:
            ValueError: Unknown wait condition, before clicking.
            GameStuckError: The wait condition could not be confirmed.
        """
        if wait_for not in ('stop', 'story', 'get_items', 'akashi', 'combat'):
            raise ValueError(f'Unknown manual walk condition: {wait_for}')
        logger.hr(f'OpSi goto {grid}')
        logger.info(f'OpSi goto {grid}, wait_for={wait_for}')
        self.handle_info_bar()
        self.handle_tb_message()
        while 1:
            self.device.click(grid)
            outcome = self._os_goto_wait(wait_for, drop, early_stop=early_stop)
            if outcome != 'dock_full':
                logger.info(f'OpSi goto {grid} result: {outcome}')
                return outcome

            # Radar skips the fleet's own cell. The old grid moved with the camera.
            self.update_os()
            engaged = [cell for cell in self.view if cell.predict_caught_by_siren()]
            if len(engaged) != 1:
                logger.info(f'Expected one engagement marker after dock interruption, found {len(engaged)}')
                return 'recheck'
            grid = engaged[0]
            logger.info(f'Retry combat at {grid} after dock interruption')

    def _os_walk_frame(self, previous_offset):
        """Classify movement and keep an offset only for consecutive grid comparisons."""
        if not self.is_in_map():
            return 'unknown', None
        if self.walk_badge_appear():
            return 'walking', None
        # The map UI can still match by luminance during a fade.
        if not self.match_template_color(IN_MAP, offset=(200, 5)):
            return 'unknown', None

        # The camera may keep scrolling after the last step.
        offset = self.walk_grid_offset()
        if (offset is not None and previous_offset is not None
                and np.linalg.norm(np.subtract(offset, previous_offset)) >= 5.5):
            return 'walking', offset
        return 'idle', offset

    def _os_goto_combat_end(self):
        """Return map rewards to the walk loop and catch back-to-back ambushes."""
        if self.is_in_map():
            return True
        if self.combat_appear():
            raise ContinuousCombat
        return False

    def _handle_os_walk_event(self, drop, *, check_info_bar, dock_full):
        """Check for combat or handle one event on a non-walking frame."""
        if self.combat_appear():
            return 'combat'
        if self.enemy_searching_appear():
            return 'searching'
        if check_info_bar and self.handle_info_bar():
            return 'unreachable'
        if self.appear(PORT_SUPPLY_CHECK, offset=(20, 20)):
            self.os_shop_buy(select_func=self.os_shop_get_item_to_buy_in_akashi)
            self.ui_back(appear_button=PORT_SUPPLY_CHECK, check_button=self.is_in_map,
                         skip_first_screenshot=True)
            return 'akashi'

        # The entry click can return False even when the dock is full.
        if self.retirement_appear():
            self.handle_retirement()
            return 'dock_full'
        if dock_full and self.handle_retirement():
            return 'dock_full'
        return self.handle_map_event(drop=drop)

    def _os_goto_wait(self, wait_for, drop=None, early_stop=None):
        """Wait for movement or the requested interaction, then confirm a stable map."""
        expected_event = {'story': 'story_skip', 'get_items': 'map_get_items'}.get(wait_for)
        confirm_timer = Timer(1.5, count=3)
        previous_offset = None
        # What a stable map would confirm. A click alone does not prove movement.
        stable_result = 'recheck' if wait_for == 'stop' else None
        interacted = False
        last_event = None

        for _ in self.loop(skip_first=False):
            if stable_result in ('combat', 'akashi'):
                # Movement is over. Dialogue and rewards can still cover the map.
                on_map = self.is_in_map()
                idle = on_map and not self.appear(STORY_SKIP_3, offset=(20, 20))
                if stable_result == 'combat' and not on_map and self.combat_appear():
                    event = 'combat'
                else:
                    event = self.handle_map_event(drop=drop)
                # A TB message can separate two ambushes after the map returns.
                if stable_result == 'combat' and idle and not event:
                    idle = not self.tb_message_appear()
            else:
                frame, previous_offset = self._os_walk_frame(previous_offset)
                if frame == 'walking':
                    if stable_result == 'recheck':
                        stable_result = 'stopped'
                    confirm_timer.clear()
                    continue

                idle = frame == 'idle'
                event = self._handle_os_walk_event(
                    drop, check_info_bar=idle and not interacted, dock_full=stable_result == 'dock_full')
                if event == 'unreachable':
                    return event
                if event in ('combat', 'akashi', 'dock_full'):
                    stable_result = event
                elif expected_event and event == expected_event:
                    stable_result = wait_for

            if event == 'combat':
                self.combat(expected_end=self._os_goto_combat_end, fleet_index=self.fleet_show_index,
                            save_get_items=drop)

            # A scan interrupts idle confirmation without changing the last interaction.
            if event and event != 'searching':
                # Each story reward starts a new click sequence (issue #3664).
                if last_event == 'story_skip' and event == 'map_get_items':
                    self.device.click_record_clear()
                last_event = event
                if event in ('story_skip', 'map_get_items', 'dock_full'):
                    interacted = True

            if event or not idle:
                confirm_timer.clear()
                previous_offset = None
                continue

            if stable_result is None:
                continue
            if stable_result == 'stopped' and early_stop is not None and early_stop():
                return 'stopped'
            if confirm_timer.start().reached():
                return stable_result

        raise GameStuckError(f'Manual move ended without confirming {wait_for}')

    def wait_until_walk_stable(self, confirm_timer=None, skip_first_screenshot=False, walk_out_of_step=True, drop=None):
        """
        Wait until homo_loca stabled.
        DETECTION_BACKEND must be 'homography'.

        Args:
            confirm_timer (Timer):
            skip_first_screenshot (bool):
            walk_out_of_step (bool): If catch walk_out_of_step error.
                Default to True, use False in abyssal zones.
            drop (DropImage):

        Returns：
            str: Things that fleet met on its way,
                'event', 'search', 'akashi', 'combat',
                or their combinations like 'event_akashi', 'event_combat',
                or an empty string '' if nothing met.

        Raises:
            MapWalkError: If unable to goto such grid.
        """
        logger.hr('Wait until walk stable')
        record = None
        enemy_searching_appear = False
        self.device.screenshot_interval_set(0.35)
        if confirm_timer is None:
            confirm_timer = Timer(0.8, count=2)
        result = set()
        # Record story history to clear click record
        clicked_story = False
        stuck_timer = Timer(20, count=5).start()
        confirm_timer.reset()

        def abyssal_expected_end():
            # add handle_map_event() because OSCombat.combat_status() removes get_items
            if self.handle_map_event(drop=drop):
                return False
            return self.is_in_map()

        for _ in self.loop(skip_first=skip_first_screenshot):
            # Map event
            event = self.handle_map_event(drop=drop)
            if event:
                confirm_timer.reset()
                stuck_timer.reset()
                result.add('event')
                if event == 'story_skip':
                    clicked_story = True
                elif event == 'map_get_items':
                    # story_skip -> map_get_items means abyssal progress reward is received
                    if clicked_story:
                        logger.info('Got items from story')
                        self.device.click_record_clear()
                        clicked_story = False
                else:
                    # Handled other events, clear history
                    clicked_story = False
                continue
            if self.handle_retirement():
                confirm_timer.reset()
                stuck_timer.reset()
                continue
            if self.handle_walk_out_of_step():
                if walk_out_of_step:
                    raise MapWalkError('walk_out_of_step')
                else:
                    continue
            if self.handle_popup_confirm('WALK_UNTIL_STABLE'):
                # Confirm to submit items, in siren scanning devices
                confirm_timer.reset()
                stuck_timer.reset()
                continue

            # Accident click
            if self.is_in_globe():
                self.os_globe_goto_map()
                confirm_timer.reset()
                stuck_timer.reset()
                continue
            if self.is_in_storage():
                self.storage_quit()
                confirm_timer.reset()
                stuck_timer.reset()
                continue
            if self.is_in_os_mission():
                self.os_mission_quit()
                confirm_timer.reset()
                stuck_timer.reset()
                continue
            if self.handle_os_game_tips():
                confirm_timer.reset()
                stuck_timer.reset()
                continue
            if self.is_in_map_order():
                self.order_quit()
                confirm_timer.reset()
                stuck_timer.reset()
                continue

            # Combat
            if self.combat_appear():
                # Use ui_back() for testing, because there are too few abyssal loggers every month.
                # self.ui_back(check_button=self.is_in_map)
                self.combat(expected_end=abyssal_expected_end, fleet_index=self.fleet_show_index, save_get_items=drop)
                confirm_timer.reset()
                stuck_timer.reset()
                result.add('event')
                continue

            # Akashi shop
            if self.appear(PORT_SUPPLY_CHECK, offset=(20, 20)):
                self.interval_clear(PORT_SUPPLY_CHECK)
                self.handle_akashi_supply_buy(CLICK_SAFE_AREA)
                confirm_timer.reset()
                stuck_timer.reset()
                result.add('akashi')
                continue

            # A game bug that AUTO_SEARCH_REWARD from the last cleared zone popups
            if self.appear_then_click(AUTO_SEARCH_REWARD, offset=(50, 50), interval=3):
                confirm_timer.reset()
                stuck_timer.reset()
                continue

            # Enemy searching
            if not enemy_searching_appear and self.enemy_searching_appear():
                enemy_searching_appear = True
                confirm_timer.reset()
                stuck_timer.reset()
                continue
            else:
                if enemy_searching_appear:
                    self.handle_enemy_flashing()
                    self.device.sleep(0.3)
                    logger.info('Enemy searching appeared.')
                    enemy_searching_appear = False
                    confirm_timer.reset()
                    stuck_timer.reset()
                    result.add('search')
                if self.is_in_map():
                    self.enemy_searching_color_initial()

            # Arrive
            # Check colors, because screen goes black when something is unlocking.
            # A direct use of IN_MAP, basically `self.is_in_map() and IN_MAP.match_template_color()`
            if self.match_template_color(IN_MAP, offset=(200, 5)):
                self.update_os()
                current = self.view.backend.homo_loca
                logger.attr('homo_loca', current)
                # Max known distance is 4.48px, homo_loca between ( 56,  60) and ( 52,  58)
                if record is None or (current is not None and np.linalg.norm(np.subtract(current, record)) < 5.5):
                    if confirm_timer.reached():
                        break
                else:
                    if stuck_timer.reached():
                        logger.warning(f"homo_loca stuck at current view, try reset.")
                        if self.fleet_reset_view():
                            stuck_timer.reset()
                    confirm_timer.reset()
                record = current
            else:
                confirm_timer.reset()
                stuck_timer.reset()

        result = '_'.join(result)
        logger.info(f'Walk stabled, result: {result}')
        self.device.screenshot_interval_set()
        return result

    def fleet_reset_view(self):
        """
        Returns:
            bool: If reset
        """
        current_fleet = self.fleet_selector.get()
        if not current_fleet:
            logger.warning('Failed to get OpSi fleet')
            return False
        self.fleet_selector.open()
        self.fleet_selector.click(current_fleet)
        return True

    def port_goto(self, allow_port_arrive=True):
        """
        Follow radar waypoints to the port.

        Args:
            allow_port_arrive (bool): If True, require the port entrance button.
                If False, stop when the radar places the port at the fleet's position.

        Raises:
            MapWalkError: The waypoint is unreachable or the required button never appears.
        """
        def port_visible():
            return self.appear(PORT_ENTER, offset=(20, 20))

        confirm_timer = Timer(3, count=6).start()
        while 1:
            self.handle_tb_message()
            if allow_port_arrive and port_visible():
                logger.info('Arrive port (port_arrive)')
                break

            grid = self.radar.port_predict(self.device.image)
            logger.info(f'Port route at {grid}')
            if grid is None:
                self.device.screenshot()
                continue

            if not np.any(grid):
                if not allow_port_arrive:
                    logger.info('Arrive port (radar_arrive)')
                    break
                if confirm_timer.reached():
                    logger.warning('Arrive port on radar but port entrance not appear')
                    raise MapWalkError
                self.device.screenshot()
                continue

            confirm_timer.reset()
            result = self._goto_waypoint(radar_waypoint(grid), early_stop=port_visible if allow_port_arrive else None)
            if result == 'unreachable':
                raise MapWalkError('Port waypoint unreachable')

    def fleet_set(self, index=1, skip_first_screenshot=True):
        """
        Args:
            index (int): Target fleet_current_index
            skip_first_screenshot (bool):

        Returns:
            bool: If switched.
        """
        logger.hr(f'Fleet set to {index}')
        if self.fleet_selector.ensure_to_be(index):
            self.wait_until_camera_stable()
            return True
        else:
            return False

    def parse_fleet_filter(self):
        """
        Returns:
            list: List of BossFleet or str. Such as [Fleet-4, 'CallSubmarine', Fleet-2, Fleet-3, Fleet-1].
        """
        FLEET_FILTER.load(self.config.OpsiFleetFilter_Filter)
        fleets = FLEET_FILTER.apply([BossFleet(f) for f in [1, 2, 3, 4]])

        # Set standby location
        standby_list = [(-1, -1), (0, -1), (1, -1)]
        index = 0
        for fleet in fleets:
            if isinstance(fleet, BossFleet) and index < len(standby_list):
                fleet.standby_loca = standby_list[index]
                index += 1

        return fleets

    def _waypoint_grid(self, waypoint):
        """A radar waypoint may fall outside the view even after the camera-center fallback."""
        try:
            return self.convert_radar_to_local(waypoint)
        except KeyError:
            logger.info('Radar grid not on local map')
            return None

    def _goto_waypoint(self, waypoint, *, view_ready=False, **kwargs):
        """Convert one radar waypoint to a clickable grid in the current view.

        Args:
            waypoint (tuple): Grid offset from the fleet. (0, 0) returns 'arrived' without a click.
            view_ready (bool): Reuse the local view already predicted for this screenshot.
            **kwargs: Forwarded to os_goto.
        """
        if waypoint == (0, 0):
            logger.info('Already at radar destination')
            return 'arrived'

        if not view_ready:
            self.update_os()
            self.predict()
        grid = self._waypoint_grid(waypoint)
        if grid is None:
            self.device.screenshot()
            return 'recheck'
        return self.os_goto(grid, **kwargs)

    def relative_goto(self, has_fleet_step=False, near_by=False, relative_position=(0, 0), index=0,
                      drop=None, **kwargs):
        """Move one waypoint toward a position relative to a radar target.

        Args:
            has_fleet_step (bool): Limit the waypoint to three tiles of movement.
            near_by (bool): Sort matches by distance from the fleet, nearest first.
            relative_position (tuple): Grid offset (dx, dy) from the selected target.
                For example, (3, -2) means three tiles right and two above it.
            index (int): Zero-based index into the matches after optional sorting.
            drop (DropImage): Optional drop recorder.
            **kwargs: Filters for radar.select, e.g. is_port=True.

        Returns:
            str: 'recheck' if no target matched, otherwise the waypoint result.
        """
        logger.info(f'Relative goto, {dict_to_kv(kwargs)}')
        self.handle_tb_message()
        self.predict_radar()
        grids = self.radar.select(**kwargs)
        if not grids:
            logger.info('No position to goto, stop')
            self.device.screenshot()
            return 'recheck'
        if near_by:
            grids = grids.sort_by_camera_distance((0, 0))
        destination = np.add(grids[index].location, relative_position)
        return self._goto_waypoint(radar_waypoint(destination, has_fleet_step), drop=drop)

    def go_month_boss_room(self, is_normal=True):
        """Approach the monthly boss room from the nearest port marker.

        Args:
            is_normal (bool): Look for an exclamation mark in normal mode.
                In hard mode, use a question mark once the exclamation mark is gone.
        """
        logger.hr('Goto room entrance')
        # Approach the entrance from two grids below it.
        while 1:
            if self.appear(MAP_EXIT, offset=(20, 20)):
                break

            result = self.relative_goto(has_fleet_step=True, near_by=True, relative_position=(3, -2), is_port=True)
            if result == 'arrived':
                break

        logger.hr('Enter room entrance')
        while 1:
            if self.appear(MAP_EXIT, offset=(20, 20)):
                break

            self.handle_tb_message()
            self.predict_radar()
            entrances = self.radar.select(is_exclamation=True)
            if not is_normal:
                if entrances:
                    logger.warning('Trying to enter month boss hard mode but is_exclamation exists')
                else:
                    entrances = self.radar.select(is_question=True)
            if not entrances:
                self.device.screenshot()
                continue
            entrance = entrances.sort_by_camera_distance((0, 0))[0]
            self._goto_waypoint(radar_waypoint(entrance.location, has_fleet_step=True))
        logger.info('Entered boss room')

    def question_goto(self, has_fleet_step=False):
        """Follow the first question mark on each radar scan until none remain or the route is blocked.

        Args:
            has_fleet_step (bool): Limit each waypoint to three tiles of movement.
        """
        logger.hr('Question goto')
        while 1:
            # A game bug that AUTO_SEARCH_REWARD from the last cleared zone popups
            if self.appear_then_click(AUTO_SEARCH_REWARD, offset=(50, 50), interval=3):
                self.device.screenshot()
                continue

            self.handle_tb_message()
            self.update_os()
            self.predict()
            self.predict_radar()

            fleets = self.view.select(is_current_fleet=True)
            if fleets.count == 0:
                logger.warning('Current fleet not found on local view, reset camera view to current fleet.')
                if self.fleet_reset_view():
                    self.wait_until_camera_stable()
                    continue

            questions = self.radar.select(is_question=True)
            if not questions:
                logger.info('No question mark to goto, stop')
                break

            waypoint = radar_waypoint(questions[0].location, has_fleet_step)
            result = self._goto_waypoint(waypoint, view_ready=True)
            if result == 'unreachable':
                self.predict_radar()
                break
            if result == 'arrived':
                break

    def month_boss_approach(self, relative_position=(0, 0), has_fleet_step=True, drop=None):
        """Use question marks to approach the monthly boss before it appears on radar.

        Args:
            relative_position (tuple): Same offset as in boss_goto, applied to the
                position estimated from question marks. A standby fleet (nonzero
                offset) takes at most one approach waypoint before rescanning for the boss.
            has_fleet_step (bool): Limit each waypoint to three tiles of movement.
            drop (DropImage): Optional drop recorder.

        Returns:
            str or None: The standby waypoint result or 'combat' if a fight occurred.
                Return None when the boss is visible or a standby fleet has no question mark.
        """
        second_move = False
        while 1:
            self.handle_tb_message()
            self.predict_radar()
            if self.radar.select(is_enemy=True):
                return

            questions = self.radar.select(is_question=True)
            if not questions:
                if relative_position != (0, 0):
                    return
                self.device.screenshot()
                continue

            if second_move and questions.count > 1:
                destination = questions[1].location
            else:
                offset = (1, -7) if second_move else (1, -6)
                destination = np.add(questions[0].location, offset)
            waypoint = radar_waypoint(np.add(destination, relative_position), has_fleet_step)
            result = self._goto_waypoint(waypoint, drop=drop)
            # Standby fleets only use a single question mark to get in range.
            if relative_position != (0, 0) or result == 'combat':
                return result
            second_move = not second_move

    def boss_goto(self, relative_position=(0, 0), has_fleet_step=False, drop=None):
        """Follow the boss on radar, recalculating the destination after each move.

        Args:
            relative_position (tuple): Fixed grid offset (dx, dy) from the boss.
                (0, 0) attacks the boss. A nonzero offset selects a standby tile,
                e.g. (-1, -1) is one tile left and one tile above the boss.
            has_fleet_step (bool): Limit each waypoint to three tiles of movement.
            drop (DropImage): Optional drop recorder.

        Returns:
            str or None: 'arrived', 'combat' or 'unreachable'. None if no enemy is on radar.
        """
        logger.hr('BOSS goto')
        while 1:
            self.handle_tb_message()
            self.predict_radar()
            boss = self.radar.select(is_enemy=True).first_or_none()
            if boss is None:
                logger.info('No boss on radar')
                return None

            waypoint = radar_waypoint(np.add(boss.location, relative_position), has_fleet_step)
            # Clipping a standby destination behind the boss can land on the boss itself.
            if relative_position != (0, 0) and waypoint == boss.location:
                x, y = waypoint
                waypoint = (x + 1 if x <= 0 else x - 1, y)
            wait_for = 'combat' if waypoint == boss.location else 'stop'
            result = self._goto_waypoint(waypoint, wait_for=wait_for, drop=drop)
            if result in ('arrived', 'combat', 'unreachable'):
                return result

    def get_boss_leave_button(self):
        for grid in self.view:
            if grid.predict_current_fleet():
                return None

        grids = [grid for grid in self.view if grid.predict_caught_by_siren()]
        if len(grids) == 1:
            center = grids[0]
        elif len(grids) > 1:
            logger.warning(f'Found multiple fleets in boss ({grids}), use the center one')
            center = SelectedGrids(grids).sort_by_camera_distance(self.view.center_loca)[0]
        else:
            logger.warning('No fleet in boss, use camera center instead')
            center = self.view[self.view.center_loca]

        logger.info(f'Fleet in boss: {center}')
        # The left half grid next to the center grid.
        area = corner2inner(center.grid2screen(area2corner((1, 0.25, 1.5, 0.75))))
        button = Button(area=area, color=(), button=area, name='BOSS_LEAVE')
        return button

    def boss_leave(self):
        """
        Pages:
            in: is_in_map(), or combat_appear()
            out: is_in_map(), fleet not in boss.
        """
        logger.hr('BOSS leave')
        # Update local view
        self.update_os()
        self.predict()

        click_timer = Timer(3)
        pause_interval = Timer(0.5, count=1)
        for _ in self.loop():
            # End
            if self.is_in_map():
                self.predict_radar()
                if self.radar.select(is_enemy=True):
                    logger.info('Fleet left boss, boss found')
                    break

            # Re-enter boss accidentally
            if pause_interval.reached():
                if self.appear(BATTLE_PREPARATION):
                    logger.info(f'{BATTLE_PREPARATION} -> {BACK_ARROW}')
                    self.device.click(BACK_ARROW)
                    pause_interval.reset()
                    continue
                if self.appear(SIREN_PREPARATION, offset=(20, 20)):
                    logger.info(f'{SIREN_PREPARATION} -> {BACK_ARROW}')
                    self.device.click(BACK_ARROW)
                    pause_interval.reset()
                    continue
                pause = self.is_combat_executing()
                if pause:
                    self.device.click(pause)
                    self.interval_reset(MAINTENANCE_ANNOUNCE)
                    pause_interval.reset()
                    continue
            if self.handle_combat_quit():
                self.interval_reset(MAINTENANCE_ANNOUNCE)
                pause_interval.reset()
                continue
            if self.handle_combat_quit_reconfirm():
                self.interval_reset(MAINTENANCE_ANNOUNCE)
                pause_interval.reset()
                continue

            # Click leave button
            if self.is_in_map() and click_timer.reached():
                button = self.get_boss_leave_button()
                if button is not None:
                    self.device.click(button)
                    click_timer.reset()
                    continue
                else:
                    logger.info('Fleet left boss, current fleet found')
                    break

    def boss_clear(self, has_fleet_step=True, is_month=False):
        """
        All fleets take turns in attacking the boss.

        Args:
            has_fleet_step (bool): Limit each waypoint to three tiles of movement.
            is_month (bool): Approach via question marks before tracking the monthly boss.

        Returns:
            bool: If success to clear.

        Pages:
            in: Siren logger (abyssal), boss appeared.
            out: If success, dangerous or safe zone.
                If failed, still in abyssal.
        """
        logger.hr(f'BOSS clear', level=1)

        fleets = self.parse_fleet_filter()
        with self.stat.new(
                genre=inflection.underscore(self.config.task.command),
                method=self.config.DropRecord_OpsiRecord
        ) as drop:
            for fleet in fleets:
                logger.hr(f'Turn: {fleet}', level=2)
                if not isinstance(fleet, BossFleet):
                    self.os_order_execute(recon_scan=False, submarine_call=True)
                    continue

                # Switch fleet
                if self.fleet_set(fleet.fleet_index):
                    pass
                else:
                    # Refocus camera if fleet not
                    others = [f for f in fleets if isinstance(f, BossFleet) and f != fleet]
                    if len(others):
                        other: BossFleet = others[0]
                        self.fleet_set(other.fleet_index)
                        self.fleet_set(fleet.fleet_index)
                    else:
                        logger.warning(f'No other fleets from {fleets}, skip refocus')
                        pass

                # Check fleet
                self.handle_os_map_fleet_lock(enable=False)
                standby = self.fleet_low_resolve_appear()
                relative_position = fleet.standby_loca if standby else (0, 0)
                if standby:
                    logger.warning('Skip using current fleet because of the low resolve debuff')
                    if relative_position == (0, 0):
                        continue

                approach = None
                if is_month:
                    approach = self.month_boss_approach(relative_position, has_fleet_step, drop)
                result = self.boss_goto(relative_position, has_fleet_step, drop)
                if result is None:
                    result = approach
                if standby:
                    continue

                # The monthly room also has question marks on the approach.
                self.predict_radar()
                if is_month and (result != 'combat' or self.radar.select(is_enemy=True)):
                    logger.info('Monthly boss clear not confirmed')
                elif self.radar.select(is_question=True):
                    logger.info('BOSS clear')
                    if drop.count:
                        drop.add(self.device.image)
                    self.map_exit()
                    return True

                # Standby
                self.boss_leave()
                if fleet.standby_loca != (0, 0):
                    self.boss_goto(relative_position=fleet.standby_loca,
                                   has_fleet_step=has_fleet_step, drop=drop)
                else:
                    if drop.count:
                        drop.add(self.device.image)
                    break

        logger.critical('Unable to clear boss, fleets exhausted')
        return False

    def run_abyssal(self):
        """
        Handle double confirms and attack abyssal (siren logger) boss.

        Returns:
            bool: If success to clear.

        Pages:
            in: Siren logger (abyssal).
            out: If success, in a dangerous or safe zone.
                If failed, still in abyssal.
        """
        self.handle_os_map_fleet_lock(enable=False)

        def is_at_front(grid):
            # Grid location is usually to be (0, -2)
            x, y = grid.location
            return (abs(x) <= abs(y)) and (y < 0)

        while 1:
            self.device.screenshot()
            self.question_goto(has_fleet_step=True)

            if self.radar.select(is_enemy=True).filter(is_at_front):
                logger.info('Found boss at front')
                break
            else:
                logger.info('No boss at front, retry question_goto')
                continue

        result = self.boss_clear(has_fleet_step=True)
        return result

    def get_stronghold_percentage(self):
        """
        Get the clear status in siren stronghold.

        Returns:
            str: Usually in ['100', '80', '60', '40', '20', '0']
        """
        ocr = PercentageOcr(STRONGHOLD_PERCENTAGE, letter=(255, 255, 255), threshold=128, name='STRONGHOLD_PERCENTAGE')
        result = ocr.ocr(self.device.image)
        result = result.rstrip('7Kk')
        for starter in ['100', '80', '60', '40', '20', '0']:
            if result.startswith(starter):
                result = starter
                logger.attr('STRONGHOLD_PERCENTAGE', result)
                return result

        logger.warning(f'Unexpected STRONGHOLD_PERCENTAGE: {result}')
        return result

    def get_second_fleet(self):
        """
        Get a second fleet to unlock fleet mechanism that requires 2 fleets.

        Returns:
            int:
        """
        current = self.fleet_selector.get()
        if current == 1:
            second = 2
        else:
            second = 1
        logger.attr('Second_fleet', second)
        return second

    @staticmethod
    def fleet_walk_limit(outside, step=3):
        if np.linalg.norm(outside) <= 3:
            return outside
        if step == 1:
            grids = np.array([
                (0, -1), (0, 1), (-1, 0), (1, 0),
            ])
        else:
            grids = np.array([
                (0, -3), (0, 3), (-3, 0), (3, 0),
                (2, -2), (2, 2), (-2, 2), (2, 2),
            ])
        degree = np.sum(grids * outside, axis=1) / np.linalg.norm(grids, axis=1) / np.linalg.norm(outside)
        return grids[np.argmax(degree)]

    _nearest_object_click_timer = Timer(2)

    def click_nearest_object(self):
        if not self._nearest_object_click_timer.reached():
            return False
        if not self.appear(MAP_GOTO_GLOBE, offset=(200, 20)):
            return False
        if self.appear(PORT_ENTER, offset=(20, 20)):
            return False

        self.update_os()
        self.view.predict()
        self.radar.predict(self.device.image)
        self.radar.show()
        nearest = self.radar.nearest_object()
        if nearest is None:
            self._nearest_object_click_timer.reset()
            return False

        step = 1 if self.appear(FLEET_EMP_DEBUFF, offset=(50, 20)) else 3
        nearest = self.fleet_walk_limit(nearest.location, step=step)
        try:
            nearest = self.convert_radar_to_local(nearest)
        except KeyError:
            logger.info('Radar grid not on local map')
            self._nearest_object_click_timer.reset()
            return False
        self.device.click(nearest)
        self._nearest_object_click_timer.reset()
