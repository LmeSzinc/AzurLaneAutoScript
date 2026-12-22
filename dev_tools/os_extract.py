import cv2
import numpy as np

from dev_tools.utils import LuaLoader
from module.base.utils import load_image, location2node
from module.logger import logger  # Change folder automatically
from module.os.map_data import DIC_OS_MAP


def zone_id(index):
    # Lua numbers the eight ports from 1, ALAS from 0.
    return index - 1 if index < 10 else index


def tap_position(mask, area, color, port):
    """Find an interior click in world/map/colormask, using Lua's bottom-left origin."""
    x, y = area[0], mask.shape[0] - area[1]
    # Bound the search to the pin's neighborhood. ASTC introduces small color errors.
    left, top = max(x - 80, 0), max(y - 80, 0)
    patch = mask[top:y + 80, left:x + 80]
    region = cv2.inRange(patch, tuple(c - 5 for c in color), tuple(c + 5 for c in color))
    if not region[y - top, x - left]:
        raise ValueError(f'Color mask does not match the zone at {area}')
    if port:
        # Ports are circular. Place the tap at the centroid of the target pixels.
        rows, cols = np.nonzero(region)
        return round(float(left + cols.mean() + 0.5)), round(float(mask.shape[0] - top - rows.mean() - 0.5))

    region = cv2.morphologyEx(region, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8),
                              borderType=cv2.BORDER_CONSTANT, borderValue=0)
    distance = cv2.distanceTransform(region, cv2.DIST_L2, 5)
    if distance[y - top, x - left] >= 15:
        return area
    # Move a coastal pin only as far as needed to clear the boundary.
    for margin in (20, 15):
        rows, cols = np.nonzero(distance > margin)
        if len(rows):
            i = np.argmin((cols + left - x) ** 2 + (rows + top - y) ** 2)
            return int(cols[i] + left), int(mask.shape[0] - top - rows[i])
    raise ValueError(f'No interior tap near {area}')


class OSChapter:
    def __init__(self):
        self.chapter = {}
        data = LOADER.load('sharecfg/world_chapter_random.lua')
        for index, chapter in data.items():
            if not isinstance(index, int) or index >= 200:
                continue
            self.chapter[zone_id(index)] = {'cn': chapter['name'], 'hazard_level': chapter['hazard_level']}

        for index, name in self.extract_chapter_name('zh-CN').items():
            self.chapter[index]['cn'] = name
        for index, name in self.extract_chapter_name('en-US').items():
            self.chapter[index]['en'] = name
        for index, name in self.extract_chapter_name('ja-JP').items():
            self.chapter[index]['jp'] = name
        for index, name in self.extract_chapter_name('zh-TW').items():
            self.chapter[index]['tw'] = name
        for index, shape in self.extract_map_size().items():
            self.chapter[index]['shape'] = shape
        # hazard_level
        new = {}
        for index, chapter in self.chapter.items():
            new[index] = {
                # The structure of world_chapter_template.lua has changed, so load the old map data
                'shape': chapter.get('shape', DIC_OS_MAP[index]['shape']),
                'hazard_level': chapter['hazard_level'],
                'cn': chapter['cn'],
                'en': chapter['en'],
                'jp': chapter['jp'],
                'tw': chapter['tw'],
            }
        self.chapter = new

        for index, data in self.extract_map_position().items():
            self.chapter[index].update(data)

    def extract_chapter_name(self, server):
        LOADER.server = server
        data = LOADER.load('sharecfg/world_chapter_random.lua')
        out = {}
        for index, chapter in data.items():
            if not isinstance(index, int) or index >= 200:
                continue
            name = chapter['name']
            name = name.replace('é', 'e')  # OCR can't recognize letter "é"
            out[zone_id(index)] = name

        # Zone 40000 is zone 154
        for index, chapter in data.items():
            if index == 40000:
                print(server, chapter['name'])
                out[154] = chapter['name']

        return out

    def extract_map_size(self, server='zh-CN'):
        LOADER.server = server
        data = LOADER.load('sharecfgdata/world_chapter_template.lua')
        out = {}
        for full_index, chapter in data.items():
            if not full_index // 1000000 == 1 or not chapter['map_sight']:
                continue
            index = (full_index % 1000000) // 1000
            index = zone_id(index)
            shape = self.parse_map_data(chapter['grids'])
            out[index] = location2node(shape)

        return out

    def parse_map_data(self, grids):
        y = [grid[0] for grid in grids.values()]
        x = [grid[1] for grid in grids.values()]
        return (max(x) - min(x), max(y) - min(y))

    def extract_map_position(self, server='zh-CN'):
        LOADER.server = server
        data = LOADER.load('sharecfg/world_chapter_colormask.lua')
        mask = load_image(COLORMASK) if COLORMASK else None
        out = {}
        for chapter in data.values():
            if 'serial_number' not in chapter:
                continue
            index = zone_id(int(chapter['serial_number']))
            out[index] = {}

            area = chapter['area_pos']
            out[index]['area_pos'] = (area[0], area[1])
            offset = chapter['offset_pos']
            out[index]['offset_pos'] = (offset[0], offset[1])
            out[index]['region'] = chapter['regions']
            pin = out[index]['area_pos']
            if mask is None:
                tap = DIC_OS_MAP.get(index, {}).get('tap_pos', pin)
            else:
                color = tuple(chapter['color'].values())
                tap = tap_position(mask, pin, color, chapter['port_map_icon'])
            if tap != pin:
                out[index]['tap_pos'] = tap

        return out

    def encode(self):
        lines = []
        lines.append('# This file was automatically generated by dev_tools/os_extract.py.')
        lines.append("# Don't modify it manually.")
        lines.append('')
        lines.append('DIC_OS_MAP = {')
        for index, chapter in self.chapter.items():
            lines.append(f'    {index}: {str(chapter)},')
        lines.append('}')
        return lines

    def write(self, file):
        print(f'writing {file}')
        with open(file, 'w', encoding='utf-8') as f:
            for text in self.encode():
                f.write(text + '\n')


"""
This an auto-tool to extract map data for operation siren.

Git clone https://github.com/AzurLaneTools/AzurLaneLuaScripts, to get the decrypted scripts.
Arguments:
    COLORMASK: Optional world/map/colormask sprite PNG. Omit to keep existing tap targets.
    FOLDER: Path to repository, such as 'xxx/AzurLaneLuaScripts'
    SAVE:  File to save, 'module/os/map_data.py'
"""
FOLDER = ''
COLORMASK = ''
SAVE = 'module/os/map_data.py'

LOADER = LuaLoader(FOLDER)
if __name__ == '__main__':
    OSChapter().write(SAVE)
