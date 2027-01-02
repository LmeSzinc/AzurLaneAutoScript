from module.base.template import Template
from module.base.utils import area_offset, area_pad, crop, rgb2luma
from module.shipyard.ui_globals import SHIPYARD_FACE_GRID

# Shared with dev_tools.shipyard_portrait. Crop relative to a selected cell,
# then extend the search to include both heights above the level and BP overlays.
PORTRAIT_AREA = (52, -9, 128, 55)
PORTRAIT_LIFT = 17
PORTRAIT_PADDING = 5
PORTRAIT_SEARCH_AREA = area_pad((*PORTRAIT_AREA[:3], PORTRAIT_AREA[3] + PORTRAIT_LIFT), pad=-PORTRAIT_PADDING)

# Fully unlocked shipyard rows, ordered by blueprint ID. PR and DR share the same row.
SHIPYARD_SERIES = {
    1: (('PR', 'neptune'), ('PR', 'monarch'), ('PR', 'ibuki'),
        ('PR', 'izumo'), ('PR', 'roon'), ('PR', 'saintlouis')),
    2: (('PR', 'seattle'), ('PR', 'georgia'), ('PR', 'kitakaze'),
        ('DR', 'azuma'), ('DR', 'friedrich'), ('PR', 'gascogne')),
    3: (('PR', 'cheshire'), ('DR', 'drake'), ('PR', 'mainz'), ('PR', 'odin'), ('PR', 'champagne')),
    4: (('PR', 'anchorage'), ('DR', 'hakuryu'), ('DR', 'agir'), ('PR', 'august'), ('PR', 'marcopolo')),
    5: (('DR', 'plymouth'), ('PR', 'rupprecht'), ('PR', 'harbin'), ('PR', 'chkalov'), ('DR', 'brest')),
    6: (('DR', 'kearsarge'), ('PR', 'shimanto'), ('PR', 'schultz'), ('DR', 'hindenburg'), ('PR', 'flandre')),
    7: (('PR', 'halford'), ('PR', 'daisen'), ('DR', 'napoli'), ('DR', 'nakhimov'), ('PR', 'bayard')),
    8: (('PR', 'kansas'), ('DR', 'mecklenburg'), ('PR', 'vittorio'), ('PR', 'dmitri'), ('DR', 'goudenleeuw')),
    9: (('PR', 'duncan'), ('PR', 'takahashi'), ('DR', 'maximmelmann'), ('PR', 'orage'), ('DR', 'valparaiso')),
}

SHIPYARD_SHIPS = {
    name: (rarity, series)
    for series, ships in SHIPYARD_SERIES.items()
    for rarity, name in ships
}
SHIPYARD_PORTRAITS = {
    name: Template(f'assets/shipyard/{rarity}{series}_{name}.png')
    for name, (rarity, series) in SHIPYARD_SHIPS.items()
}


def find_shipyard_portrait(image, ship_name):
    """Locate a ship by name and check the vertical offset of its portrait.

    Args:
        image (np.ndarray): Current shipyard screenshot.
        ship_name (str): Ship name from the shipyard settings.

    Returns:
        tuple: Slot button and True for a raised portrait or False for a lowered
            one. Returns (None, False) for a missing, moving or duplicate portrait.
    """
    template = SHIPYARD_PORTRAITS[ship_name]
    found = None
    for button in SHIPYARD_FACE_GRID.buttons:
        area = area_offset(PORTRAIT_SEARCH_AREA, button.area[:2])
        score, face = template.match_result(rgb2luma(crop(image, area, copy=False)))
        if score < 0.85:
            continue
        if found is not None:
            return None, False
        # The selected portrait sits 17 pixels above the rest of the row.
        dy = face.area[1] - PORTRAIT_PADDING
        if abs(dy) <= 3:
            found = button, True
        elif abs(dy - PORTRAIT_LIFT) <= 3:
            found = button, False
        else:
            return None, False
    return found or (None, False)
