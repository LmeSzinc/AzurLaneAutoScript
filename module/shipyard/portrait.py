import cv2

from module.base.template import Template
from module.base.utils import area_offset, area_pad, crop, rgb2luma
from module.shipyard.ui_globals import SHIPYARD_FACE_GRID

# Shared with dev_tools.shipyard_portrait. Crop relative to a selected cell,
# then extend the search to include both heights above the level and BP overlays.
PORTRAIT_AREA = (52, -9, 128, 55)
PORTRAIT_LIFT = 17
PORTRAIT_PADDING = 5
PORTRAIT_SEARCH_AREA = area_pad((*PORTRAIT_AREA[:3], PORTRAIT_AREA[3] + PORTRAIT_LIFT), pad=-PORTRAIT_PADDING)


class ShipyardPortrait(Template):
    def __init__(self, file, series):
        super().__init__(file)
        self.series = series

    def locate(self, image):
        """Return the matching portrait button and whether it is raised."""
        found = None
        for button in SHIPYARD_FACE_GRID.buttons:
            area = area_offset(PORTRAIT_SEARCH_AREA, button.area[:2])
            face = rgb2luma(crop(image, area, copy=False))
            result = cv2.matchTemplate(face, self.image, cv2.TM_CCOEFF_NORMED)
            _, score, _, (_, y) = cv2.minMaxLoc(result)
            if score < 0.85:
                continue
            if found is not None:
                # Duplicate icons can appear while a series is loading.
                return None, False
            y -= PORTRAIT_PADDING
            if abs(y) <= 3:
                found = button, True
            elif abs(y - PORTRAIT_LIFT) <= 3:
                found = button, False
            else:
                # Still moving between the two states.
                return None, False
        return found or (None, False)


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

SHIPYARD_PORTRAITS = {
    (rarity, name): ShipyardPortrait(f'assets/shipyard/{rarity}{series}_{name}.png', series)
    for series, ships in SHIPYARD_SERIES.items()
    for rarity, name in ships
}
