from dataclasses import dataclass, replace

import cv2

from module.base.button import Button, ButtonGrid
from module.base.decorator import cached_on_screenshot, cached_property
from module.base.utils import area_pad
from module.island.ui import IslandUI
from module.island_handler.assets import *
from module.island_handler.dock_scanner import CharacterScanner, IdentityScanner, StatusScanner
from module.logger import logger
from module.map_detection.utils import Points
from module.ui.switch import Switch

ISLAND_DOCK_SORTING = Switch('island_dock_sorting')
ISLAND_DOCK_SORTING.add_state('Ascending', check_button=ISLAND_DOCK_SORT_ASC,
                              click_button=ISLAND_DOCK_SORTING_CLICK, offset=(20, 5))
ISLAND_DOCK_SORTING.add_state('Descending', check_button=ISLAND_DOCK_SORT_DESC,
                              click_button=ISLAND_DOCK_SORTING_CLICK, offset=(20, 5))
ISLAND_DOCK_DETECT_AREA = (56, 128, 880, 561)
ISLAND_DOCK_CARD_ANCHOR_AREA = (11, 9, 29, 27)
ISLAND_DOCK_CARD_DELTA = (140, 180)
ISLAND_DOCK_CARD_SIZE = (124, 164)
# The middle gutter stays clear of cards if a control backend taps the drag endpoint.
ISLAND_DOCK_DRAG_AREA = (464, 139, 472, 550)
ISLAND_DOCK_GRID_TOP_ORIGIN = (56, 139)
ISLAND_DOCK_GRID_BOTTOM_ORIGIN = (56, 206)
ISLAND_DOCK_MAX_PAGE_SHIFT = 2
DOCK_GRADES = ('SSS', 'SS', 'S', 'A', 'B', 'C', 'D', 'E')
UNKNOWN_IDENTITIES = (None, '', 'unknown')


class DockGrid(ButtonGrid):
    """Fully visible card rows and the last populated slot in this screenshot."""

    def __init__(self, anchors):
        rows = Points([(0, y) for _, y in anchors]).group(threshold=5)
        self.has_third_row = len(rows) >= 3
        last_full_y = ISLAND_DOCK_DETECT_AREA[3] - ISLAND_DOCK_CARD_SIZE[1]
        full_rows = sorted(y for _, y in rows if y <= last_full_y)
        if len(full_rows) > 2:
            logger.warning(f'Unexpected dock rows: {full_rows}')
            full_rows = []

        self.card_count = 0
        origin = ISLAND_DOCK_GRID_TOP_ORIGIN
        if full_rows:
            origin = (origin[0], full_rows[0])
            # Keep any missing interior anchors up to the last card in the row.
            last_column = max(col for col, y in anchors if abs(y - full_rows[-1]) <= 5)
            self.card_count = (len(full_rows) - 1) * 6 + last_column + 1
        super().__init__(origin=origin, delta=ISLAND_DOCK_CARD_DELTA,
                         button_shape=ISLAND_DOCK_CARD_SIZE, grid_shape=(6, len(full_rows)), name='CARD')


@dataclass(frozen=True)
class DockPage:
    grid: DockGrid
    identities: tuple
    portraits: tuple

    def same_occupants(self, other):
        if len(self.identities) != len(other.identities):
            return False
        for index, (identity, previous) in enumerate(zip(self.identities, other.identities)):
            if identity not in UNKNOWN_IDENTITIES or previous not in UNKNOWN_IDENTITIES:
                if identity != previous:
                    return False
                continue
            # Unsupported portraits can still establish the same card. Empty placeholders cannot.
            if _same_dock_portrait(self.portraits[index], other.portraits[index]) is not True:
                return False
        return True

    def same_cards(self, other, max_shift=0):
        return (self.grid.has_third_row == other.grid.has_third_row
                and abs(self.grid.origin[1] - other.grid.origin[1]) <= max_shift
                and self.same_occupants(other))

    def different_occupants(self, other):
        for index, identity in enumerate(self.identities):
            if identity not in UNKNOWN_IDENTITIES:
                if identity not in other.identities:
                    return True
                if index < len(other.identities) and other.identities[index] not in UNKNOWN_IDENTITIES:
                    if identity != other.identities[index]:
                        return True
            elif index < len(other.identities) and other.identities[index] in UNKNOWN_IDENTITIES:
                if _same_dock_portrait(self.portraits[index], other.portraits[index]) is False:
                    return True
        return False


def _same_dock_portrait(current, previous):
    reference = previous[2:-2, 2:-2]
    if not cv2.meanStdDev(current)[1].any() or not cv2.meanStdDev(reference)[1].any():
        return None
    result = cv2.matchTemplate(current, reference, cv2.TM_CCOEFF_NORMED)
    return cv2.minMaxLoc(result)[1] > IdentityScanner.SIMILARITY


def dock_identity_set(identity):
    """Return unordered identity alternatives, or None for an unrestricted role."""
    if identity is None or identity == 'any':
        return None
    if isinstance(identity, str):
        return {identity}
    return set(identity)


def dock_character_matches(character, identity=None, emotion=None, emotion_limit=None,
                           grade=None, status='free', blacklist=()):
    if identity is not None or blacklist:
        if character.identity in (None, '', 'unknown') or character.identity in blacklist:
            return False
        identities = dock_identity_set(identity)
        if identities is None:
            if character.identity == 'Workerjuu':
                return False
        elif character.identity not in identities:
            return False
    limitations = dict(emotion=emotion, emotion_limit=emotion_limit, grade=grade, status=status)
    for name, value in limitations.items():
        if value is not None and value != 'any' and getattr(character, name) is None:
            return False
        if isinstance(value, (set, frozenset)):
            limitations[name] = list(value)
    return character.satisfy_limitation(limitations)


def dock_grade_key(character):
    """Rank grades from highest to lowest, placing unknown grades last."""
    return DOCK_GRADES.index(character.grade) if character.grade in DOCK_GRADES else len(DOCK_GRADES)


def _dock_card_labels_loaded(character, disabled):
    return (('grade' in disabled or character.grade in DOCK_GRADES)
            and ('emotion' in disabled or character.emotion is not None)
            and ('emotion_limit' in disabled or bool(character.emotion_limit)))


def _dock_card_ready(character, disabled):
    return (_dock_card_labels_loaded(character, disabled)
            and ('identity' in disabled or character.identity not in UNKNOWN_IDENTITIES))


class IslandDock(IslandUI):
    _dock_boundary_page = None

    def is_in_island_dock(self):
        return self.appear(ISLAND_DOCK_CHECK, offset=(0, 20))

    def _stable_dock_frames(self, skip_first=True):
        """Confirm card rows and their occupants, observing snapping boundaries again."""
        previous = None
        boundary_page = self._dock_boundary_page
        boundary_frames = 0
        try:
            for _ in self.loop(timeout=4, skip_first=skip_first):
                page = self.dock_page
                origin = tuple(page.grid.origin)
                if (boundary_page is not None and origin != tuple(boundary_page.grid.origin)
                        and page.different_occupants(boundary_page)):
                    boundary_page = None
                at_boundary = boundary_page is not None or origin in (
                    ISLAND_DOCK_GRID_TOP_ORIGIN, ISLAND_DOCK_GRID_BOTTOM_ORIGIN)
                shift = 0 if at_boundary else ISLAND_DOCK_MAX_PAGE_SHIFT
                ready = (page.grid.card_count and previous is not None
                         and (boundary_page is None or origin == tuple(boundary_page.grid.origin))
                         and page.same_cards(previous, max_shift=shift))
                boundary_frames = boundary_frames + 1 if ready else 0
                yield page.grid if ready and (not at_boundary or boundary_frames >= 2) else None
                previous = page
        finally:
            self._dock_boundary_page = None

    def handle_island_dock_loading(self, skip_first=True):
        return any(grid is not None for grid in self._stable_dock_frames(skip_first=skip_first))

    def _island_dock_quit_check_func(self):
        return not self.appear(ISLAND_DOCK_CHECK, offset=(20, 20))

    def island_dock_quit(self):
        self.ui_back(check_button=self._island_dock_quit_check_func, skip_first_screenshot=True)
        self._dock_boundary_page = None

    def island_dock_sort_method_dsc_set(self, enable=True, wait_loading=True):
        ISLAND_DOCK_SORTING.set('Descending' if enable else 'Ascending', main=self)
        if wait_loading:
            self.handle_island_dock_loading()

    def _get_dock_anchors(self):
        """Return (column, card top) for every visible gray or green corner."""
        left, top, _, bottom = ISLAND_DOCK_DETECT_AREA
        x1, y1, x2, _ = ISLAND_DOCK_CARD_ANCHOR_AREA
        anchors = []
        for column in range(6):
            x = left + column * ISLAND_DOCK_CARD_DELTA[0]
            strip = self.image_crop((x + x1, top + y1, x + x2, bottom), copy=False)
            for template in (TEMPLATE_ISLAND_DOCK_CARD_ANCHOR, TEMPLATE_ISLAND_DOCK_CARD_ANCHOR_GREEN):
                for anchor in template.match_multi(strip, threshold=5):
                    anchors.append((column, top + anchor.area[1]))
        return anchors

    @cached_on_screenshot
    def dock_grid(self):
        return self.get_dock_grid()

    @cached_property
    def _dock_identity_scanner(self):
        return IdentityScanner(self.dock_grid)

    @cached_on_screenshot
    def dock_page(self):
        grid = self.dock_grid
        if not grid.card_count:
            return DockPage(grid, (), ())
        scanner = self._dock_identity_scanner
        scanner.grids = grid
        scanner.enable()
        identities = tuple(scanner.scan(self.device.image))
        portraits = tuple(
            self.image_crop(button.crop(IdentityScanner.PORTRAIT_AREA), copy=True)
            if identity in UNKNOWN_IDENTITIES else None
            for identity, button in zip(identities, grid.buttons))
        return DockPage(grid, identities, portraits)

    def get_dock_grid(self):
        grid = DockGrid(self._get_dock_anchors())
        logger.attr('cards_in_view', grid.card_count)
        return grid

    def island_dock_at_top(self):
        return tuple(self.dock_grid.origin) == ISLAND_DOCK_GRID_TOP_ORIGIN

    def island_dock_at_bottom(self):
        grid = self.dock_grid
        return tuple(grid.origin) == ISLAND_DOCK_GRID_BOTTOM_ORIGIN and tuple(grid.grid_shape) == (6, 2)

    def island_dock_has_third_row(self):
        return self.dock_grid.has_third_row

    def next_dock_page(self, wait_loading=True):
        self._swipe_dock(reverse=False, wait_loading=wait_loading)

    def prev_dock_page(self, wait_loading=True):
        self._swipe_dock(reverse=True, wait_loading=wait_loading)

    def _swipe_dock(self, reverse, wait_loading):
        outward = self.island_dock_at_top() if reverse else self.island_dock_at_bottom()
        self._dock_boundary_page = self.dock_page if outward else None
        if reverse:
            dy, name = 300, 'ISLAND_DOCK_PREV_PAGE_SWIPE'
        else:
            dy, name = -300, 'ISLAND_DOCK_NEXT_PAGE_SWIPE'
        self.island_list_drag(self.dock_grid, ISLAND_DOCK_DETECT_AREA, ISLAND_DOCK_DRAG_AREA,
                              dy, name, adb_distance=250)
        if wait_loading:
            self.handle_island_dock_loading(skip_first=False)

    def island_dock_select_one(self, button, skip_first=False):
        """
        Args:
            button (Button): Character button to select
            skip_first (bool):
        """
        # Track the card interior while the selection border changes. Tap away from its edges.
        if getattr(self.device, 'image', None) is None:
            self.device.screenshot()
            skip_first = True
        click_area = area_pad(button.button, pad=ISLAND_DOCK_CARD_SIZE[0] // 4)
        target = Button(area=area_pad(button.area, pad=4), color=(), button=click_area, name=button.name)
        target.load_color(self.device.image)
        target._match_init = True
        for _ in self.loop(skip_first=skip_first, timeout=5):
            if not target.match(self.device.image, offset=(0, ISLAND_DOCK_CARD_SIZE[1] // 4)):
                continue
            current = button.move((0, target.button[1] - click_area[1]))
            if self.is_button_selected(current, color=(19, 181, 231)):
                logger.info(f'Button {button.name} is selected')
                return True
            # A second tap deselects the card, wait longer than game lag before tapping again
            if self.appear(ISLAND_DOCK_CHECK, offset=(20, 20), interval=3):
                self.device.click(target)
        logger.warning(f'Failed to select dock button {button.name}')
        return False

    def island_dock_select_confirm(self, check_button, skip_first=True):
        """
        Args:
            check_button (callable, Button):
            skip_first (bool):
        """
        for _ in self.loop(skip_first=skip_first):
            if self.ui_process_check_button(check_button):
                self._dock_boundary_page = None
                break

            if self.appear_then_click(ISLAND_DOCK_CHARACTER_CONFIRM, offset=(20, 20), interval=2):
                continue

    def _read_dock_cards(self, grid, disabled):
        scanner = CharacterScanner(grid, identity=None, emotion=None,
                                   emotion_limit=None, grade=None, status=None,
                                   identity_scanner=self._dock_identity_scanner)
        scanner.disable(*disabled)
        return scanner.scan(self.device.image)[:grid.card_count]

    def _scan_dock_after_drag(self, disabled):
        grid = self.dock_grid
        if not grid.card_count or self.island_dock_at_top() or self.island_dock_at_bottom():
            return []
        # Use the recognition time to observe the list. A second screenshot supplies live button positions.
        page = self.dock_page
        characters = self._read_dock_cards(grid, disabled)
        if not characters or not all(_dock_card_ready(c, disabled) for c in characters):
            return []
        self.device.screenshot()
        current = self.dock_page
        if (not current.same_cards(page, max_shift=ISLAND_DOCK_MAX_PAGE_SHIFT)
                or self.island_dock_at_top() or self.island_dock_at_bottom()):
            return []
        statuses = StatusScanner(current.grid).scan(self.device.image)[:current.grid.card_count]
        if statuses != [c.status for c in characters]:
            return []
        return [replace(c, button=b) for c, b in zip(characters, current.grid.buttons)]

    def island_dock_scan_page(self, disabled=(), after_drag=False):
        """Recognize a live page without hiding occupied or filtered characters."""
        if 'status' in disabled:
            raise ValueError('Dock searches require status recognition')
        if after_drag:
            characters = self._scan_dock_after_drag(disabled)
            if characters:
                return characters
        characters = []
        for grid in self._stable_dock_frames():
            if grid is None:
                characters = []
                continue
            characters = self._read_dock_cards(grid, disabled)
            # Portraits can appear before any of the card labels finish loading.
            loaded = sum(_dock_card_labels_loaded(c, disabled) for c in characters)
            if loaded < len(characters):
                if not loaded:
                    characters = []
                continue
            if 'identity' in disabled or all(c.identity not in UNKNOWN_IDENTITIES for c in characters):
                break
        return characters

    def island_dock_search(self, handle_page, descending=True, timeout=40, disabled=(), reverse=False):
        """Search from the current page, processing each live page before scrolling.

        Reverse searches move toward the top and process each page in reverse
        card order. Set descending=None to preserve the current sort order.
        A handler returns None to continue, or a result to stop immediately.
        Return (result, completed); incomplete recognition and timeouts cannot
        establish that a requested character is absent. Handlers must click
        current-page buttons before returning None, never cache them for later.
        """
        self.device.click_record_remove('ISLAND_DOCK_NEXT_PAGE_SWIPE')
        self.device.click_record_remove('ISLAND_DOCK_PREV_PAGE_SWIPE')
        self._dock_boundary_page = None
        if descending is not None:
            self.island_dock_sort_method_dsc_set(enable=descending, wait_loading=False)
        unchanged = 0
        incomplete = False
        seen_third_row = False
        after_drag = False
        previous = None
        for page_index, _ in enumerate(self.loop(timeout=timeout)):
            characters = self.island_dock_scan_page(disabled=disabled, after_drag=after_drag)
            if not characters:
                return None, False
            if page_index:
                unchanged = unchanged + 1 if self.dock_page.same_cards(previous) else 0
            # A handler may select a card and take another screenshot.
            # Determine the boundary from the same frame as these characters.
            at_top = self.island_dock_at_top()
            at_bottom = self.island_dock_at_bottom()
            empty_tail = len(characters) < len(self.dock_grid.buttons)
            if reverse:
                characters.reverse()
                at_end = at_top and unchanged >= 1
            else:
                # Empty trailing slots establish the bottom; a full grid needs another drag.
                at_end = at_bottom and (empty_tail or unchanged >= 1)

            # Short docks align to the top and count as both ends.
            if at_top:
                seen_third_row = seen_third_row or self.island_dock_has_third_row()
                if not seen_third_row:
                    at_end = at_end or empty_tail or unchanged >= 2

            result = handle_page(characters)
            if result is not None:
                return result, True
            incomplete |= any(not _dock_card_ready(c, disabled) for c in characters)
            if at_end:
                return None, not incomplete

            # A handler may have selected a card or taken another screenshot.
            previous = self.dock_page
            # An outward drag at a known boundary can bounce back through its starting position.
            if reverse:
                after_drag = not at_top
                self.prev_dock_page(wait_loading=False)
            else:
                after_drag = not at_bottom and (not at_top or seen_third_row)
                self.next_dock_page(wait_loading=False)
            if not after_drag:
                self._dock_boundary_page = previous
        return None, False

    def island_dock_select_character(self, predicate, descending=True, disabled=()):
        """Select the first free, unselected character accepted by predicate.

        The caller supplies eligibility rules and disables unused scan fields.
        Return the selected character after verification, or None on failure.
        """

        def match_page(characters):
            for character in characters:
                if (character.status == 'free' and predicate(character)
                        and not self.is_button_selected(character.button, color=(19, 181, 231))):
                    return character
            return None

        character, _ = self.island_dock_search(
            match_page, descending=descending, disabled=disabled)
        if character and self.island_dock_select_one(character.button):
            return character
        return None

    def island_dock_select_workerjuu(self, descending=False):
        """Select Workerjuu on the current page; descending=None keeps its sort order."""
        def select_page(characters):
            for character in characters:
                if dock_character_matches(character, identity='Workerjuu'):
                    if self.island_dock_select_one(character.button):
                        return character
                    return False
            return False

        character, _ = self.island_dock_search(
            select_page, descending=descending, disabled=('emotion', 'emotion_limit', 'grade'))
        if character:
            return character
        logger.warning('Failed to find Workerjuu in dock')
        return None
