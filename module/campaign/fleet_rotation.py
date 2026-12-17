"""
Rotate ships in the first fleet of a hard-mode event map when its emotion is low.

Instead of delaying the whole task, replace the ships of fleet 1 with other
limit-broken, not-max-level, fresh-emotion ships from the dock.

Candidate ships are found by using the in-game dock filters (one rarity at a
time, sorted by level descending, with the "not level max" filter). The dock
is only read on the first visible page: scrolling the dock does not keep the
card grid aligned with CARD_GRIDS.

Limit break status is not exposed by ShipScanner, so the number of gold stars
at the bottom of each card is counted as a simple image check. A ship counts
as "limit broken to max" when its star count equals the maximum for its
rarity: common 4, rare 5, elite 5, super_rare 6, ultra 6.
"""
import cv2
import numpy as np

from module.base.button import Button
from module.equipment.assets import *
from module.logger import logger
from module.map.assets import FLEET_PREPARATION
from module.retire.assets import DOCK_CHECK
from module.retire.scanner import ShipScanner

# First fleet slots on the hard-mode event "fleet select" screen.
# (index filter for the dock, slot button)
_ROTATION_SLOTS = [
    ('main', FLEET_1_BACKLINE_1),
    ('main', Button(area=(514, 195, 558, 239), color=(76, 67, 66),
                    button=(514, 195, 558, 239), name='ROTATION_BACKLINE_2')),
    ('main', FLEET_1_BACKLINE_3),
    ('vanguard', FLEET_1_VANGUARD_1),
    ('vanguard', Button(area=(830, 195, 872, 237), color=(54, 57, 63),
                        button=(830, 195, 872, 237), name='ROTATION_VANGUARD_2')),
    ('vanguard', FLEET_1_VANGUARD_3),
]

# The user's definition of "not max level" is below 120 (max level is 125).
_LEVEL_MIN = 1
_LEVEL_MAX = 119
_EMOTION_MIN = 100

# Rarity pools to try in order, with the star count that means "fully limit broken".
_RARITY_POOLS = [
    ('ultra', 6),
    ('super_rare', 6),
    ('elite', 5),
    ('rare', 5),
    ('common', 4),
]

# Gold star connected-component size (px) inside the card (138 x 204).
_STAR_AREA_MIN = 45
_STAR_AREA_MAX = 115
_STAR_SIDE_MIN = 8
_STAR_SIDE_MAX = 18
_STAR_BAND_TOP = 168
_STAR_BAND_BOTTOM = 204


def _ship_key(ship):
    return (ship.level, ship.emotion, ship.rarity)


def _count_stars(image, button):
    """
    Count the gold stars at the bottom of a dock card.

    Args:
        image: RGB screenshot (numpy array).
        button: The card button (grid cell) on the dock.

    Returns:
        int: Number of stars.
    """
    x0, y0, x1, y1 = button.area
    band = image[y0 + _STAR_BAND_TOP:y0 + _STAR_BAND_BOTTOM, x0:x1]
    if band.size == 0:
        return 0
    r = band[:, :, 0].astype(np.int16)
    g = band[:, :, 1].astype(np.int16)
    b = band[:, :, 2].astype(np.int16)
    mask = ((r > 200) & (g > 150) & (b < 180)).astype(np.uint8)
    count, _labels, stats, _centroids = cv2.connectedComponentsWithStats(mask, 8)
    stars = 0
    for i in range(1, count):
        area = stats[i, cv2.CC_STAT_AREA]
        width = stats[i, cv2.CC_STAT_WIDTH]
        height = stats[i, cv2.CC_STAT_HEIGHT]
        if (_STAR_AREA_MIN <= area <= _STAR_AREA_MAX
                and _STAR_SIDE_MIN <= width <= _STAR_SIDE_MAX
                and _STAR_SIDE_MIN <= height <= _STAR_SIDE_MAX):
            stars += 1
    return stars


def _pool_candidates(main, index_filter, rarity, max_stars, chosen_keys):
    """
    Scan the visible dock page for one rarity pool, best first.

    The in-game filter is set to that rarity, sorted by level descending, with
    the "not level max" filter. Only the first page is read since scrolling
    breaks the fixed card grid used by ShipScanner.
    """
    scanner = ShipScanner(rarity='any', level=(_LEVEL_MIN, _LEVEL_MAX),
                          emotion=(_EMOTION_MIN, 150), fleet=None, status='free')

    main.dock_filter_set(sort='level', index=index_filter, faction='all',
                         rarity=rarity, extra='not_level_max')
    main.device.screenshot()
    image = main.device.image
    ships = scanner.scan(image, output=False)
    candidates = []
    for ship in ships:
        if _ship_key(ship) in chosen_keys:
            continue
        stars = _count_stars(image, ship.button)
        if stars != max_stars:
            continue
        candidates.append(ship)
    candidates.sort(key=lambda s: (s.emotion, s.level), reverse=True)
    for ship in candidates[:5]:
        logger.info(f'Rotation candidate: level={ship.level} emotion={ship.emotion}')
    return candidates


def _try_select(main, candidate):
    """
    Click a candidate card and check whether the game actually selected it.

    Ships that are already in the event fleet (or otherwise unavailable) just
    ignore the click, so a candidate has to be verified before confirming.
    """
    from module.retire.dock import OCR_DOCK_SELECTED
    import time

    main.device.click(candidate.button)
    for _ in range(6):
        time.sleep(0.25)
        main.device.screenshot()
        current, _, total = OCR_DOCK_SELECTED.ocr(main.device.image)
        if current > 0:
            return True
    return False


def rotate_hard_fleet1(main):
    """
    Replace ships of fleet 1 on the hard-mode event fleet-select screen.

    Args:
        main: The campaign module (has Dock and UI methods mixed in).

    Returns:
        int: Number of ships replaced.
    """
    logger.hr('Rotate hard fleet 1', level=1)
    chosen_keys = set()
    new_emotions = []
    changed = 0
    old_value = 0
    try:
        old_value = int(main.config.Emotion_Fleet1Value or 0)
    except Exception:
        old_value = 0

    for index, (index_filter, slot_button) in enumerate(_ROTATION_SLOTS, 1):
        main.ship_info_enter(click_button=slot_button, check_button=DOCK_CHECK,
                             long_click=False, skip_first_screenshot=False)
        main.dock_favourite_set(False, wait_loading=False)
        main.dock_sort_method_dsc_set(True, wait_loading=False)
        picked = None
        for rarity, max_stars in _RARITY_POOLS:
            candidates = _pool_candidates(main, index_filter, rarity,
                                          max_stars, chosen_keys)
            for candidate in candidates:
                if _try_select(main, candidate):
                    picked = candidate
                    break
                logger.info(f'Rotation slot {index}: level={candidate.level} '
                            f'emotion={candidate.emotion} cannot be selected, try next')
            if picked is not None:
                break
        if picked is None:
            logger.warning(f'Rotation slot {index}: no candidate found')
            main.dock_reset()
            main.ui_back(check_button=FLEET_PREPARATION)
            continue

        logger.info(f'Rotation slot {index}: level={picked.level} '
                    f'emotion={picked.emotion}')
        main.dock_reset()
        main.dock_select_confirm(check_button=FLEET_PREPARATION)

        chosen_keys.add(_ship_key(picked))
        new_emotions.append(picked.emotion)
        changed += 1

    if new_emotions:
        new_min = min(new_emotions)
        if changed == len(_ROTATION_SLOTS):
            value = new_min
        else:
            # Unchanged slots still hold the old ships, keep the conservative min.
            value = min(old_value, new_min) if old_value else new_min
        main.config.set_record(Emotion_Fleet1Value=value)
        logger.info(f'Rotation done: {changed}/{len(_ROTATION_SLOTS)} ships replaced, '
                    f'fleet emotion value={value}')
    else:
        logger.warning('Rotation failed: no ship replaced')
    return changed
