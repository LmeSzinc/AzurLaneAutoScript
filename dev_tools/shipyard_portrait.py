"""Collect a whole research series from one settled shipyard screen.

    python -m dev_tools.shipyard_portrait --series 7 --image shipyard.png
    python -m dev_tools.shipyard_portrait --series 7 --serial emulator-5554

Open the requested series before capturing. ADB only takes a screenshot.
Check preview.png, then rename unknown crops like S7_slot01.png to PR7_bayard.png
or DR7_napoli.png according to the actual ship. Copy reviewed files into
assets/shipyard/, update SHIPYARD_SERIES in module/shipyard/portrait.py in
blueprint ID order, and add newly purchasable ships to the config options.
"""
import argparse
import io
import subprocess
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from module.base.utils import area_offset, color_mask, crop, rgb2luma, save_image
from module.shipyard.portrait import PORTRAIT_AREA, PORTRAIT_LIFT, SHIPYARD_SERIES, find_shipyard_portrait
from module.shipyard.ui_globals import SHIPYARD_FACE_GRID

UNSELECTED_AREA = area_offset(PORTRAIT_AREA, (0, PORTRAIT_LIFT))

# The blue part of the BP icon is visible even on locked ships, but absent
# from EMPTY cells. The coin and red notification badge are outside this crop.
BLUEPRINT_GRID = SHIPYARD_FACE_GRID.crop((104, 86, 117, 102))


def read_screen(image, serial):
    if serial:
        from adbutils import adb_path

        data = subprocess.check_output([adb_path(), '-s', serial, 'exec-out', 'screencap', '-p'], timeout=15)
        image = io.BytesIO(data)

    with Image.open(image) as source:
        w, h = source.size
        if w * 9 != h * 16 or w < 1280:
            raise ValueError(f'Expected a full 16:9 game screenshot of at least 1280x720, got {w}x{h}')
        screen = np.asarray(source.convert('RGB'))
    if w != 1280:
        screen = cv2.resize(screen, (1280, 720), interpolation=cv2.INTER_AREA)
    return screen


def detect_slots(image, selected=None):
    slots = [i for i, button in enumerate(BLUEPRINT_GRID.buttons, 1)
             if cv2.countNonZero(color_mask(crop(image, button.area), (69, 145, 218), threshold=45)) >= 100]
    # Current series have five or six consecutive portraits from the left.
    if len(slots) < 5 or slots[-1] != len(slots):
        raise ValueError(f'Incomplete shipyard row (BP icons at {slots}). Wait for the shipyard to finish loading.')

    if selected is None:
        # Identify the raised portrait without needing any existing templates.
        active = []
        for i in slots:
            cell = crop(image, SHIPYARD_FACE_GRID.buttons[i - 1].area)
            # Kansas and Takahashi cover almost the entire highlight. Sample
            # both ends of its blue gradient along the exposed side edges.
            edges = np.concatenate((cell[:, :8], cell[:, -8:]), axis=1)
            blue = color_mask(edges, (41, 85, 165)) | color_mask(edges, (33, 113, 222))
            if cv2.countNonZero(blue) >= 80:
                active.append(i)
        if len(active) != 1:
            raise ValueError(f'Ambiguous blue highlight at {active}. Specify the raised slot with --selected N.')
        selected = active[0]
    if selected not in slots:
        raise ValueError(f'Selected slot {selected} is outside the occupied slots {slots}.')
    return slots, selected


def collect(image, series, selected=None):
    slots, selected = detect_slots(image, selected)
    faces = {slot: SHIPYARD_FACE_GRID.buttons[slot - 1] for slot in slots}
    names = {}
    for rarity, ship_name in SHIPYARD_SERIES.get(series, ()):
        button, raised = find_shipyard_portrait(image, ship_name)
        if button is None:
            continue
        if button not in faces.values() or raised != (button == faces[selected]) or button in names:
            raise ValueError(f'Conflicting portrait at {button}. Check the selection and capture a stable frame.')
        names[button] = f'{rarity}{series}_{ship_name}'

    portraits = {}
    for slot, button in faces.items():
        area = PORTRAIT_AREA if slot == selected else UNSELECTED_AREA
        name = names.get(button, f'S{series}_slot{slot:02d}')
        portraits[name] = rgb2luma(crop(image, area_offset(area, button.area[:2])))
    return portraits, selected


def save_collection(image, portraits, selected, series, output):
    folder = output / f'S{series}_{datetime.now():%Y%m%d_%H%M%S_%f}'
    folder.mkdir(parents=True)
    preview = np.full((255, 1280, 3), (23, 32, 51), dtype=np.uint8)
    preview[:150] = image[570:]
    for slot, (name, face) in enumerate(portraits.items(), 1):
        save_image(face, folder / f'{name}.png')
        left, _, right, _ = SHIPYARD_FACE_GRID.buttons[slot - 1].area
        x = (left + right - face.shape[1]) // 2
        preview[160:160 + face.shape[0], x:x + face.shape[1]] = face[:, :, None]
        color = (84, 213, 255) if slot == selected else (235, 239, 250)
        cv2.putText(preview, f'{slot}. {name}', (left + 5, 245), cv2.FONT_HERSHEY_SIMPLEX, 0.48, color, 1, cv2.LINE_AA)
    save_image(preview, folder / 'preview.png')
    return folder


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--image', type=Path, help='Full shipyard screenshot')
    source.add_argument('--serial', help='ADB serial of a device already displaying the shipyard')
    parser.add_argument('--series', type=int, required=True, help='Research series visible on screen')
    parser.add_argument('--selected', type=int, help='Override highlight detection with the 1-based raised slot')
    parser.add_argument('--output', type=Path, default=Path('screenshots/shipyard'), help='Parent of capture folders')
    args = parser.parse_args()
    if args.series < 1:
        parser.error('--series must be positive')
    try:
        image = read_screen(args.image, args.serial)
        portraits, selected = collect(image, args.series, args.selected)
        folder = save_collection(image, portraits, selected, args.series, args.output)
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
        parser.error(str(exc))
    print(f'Saved {len(portraits)} portraits (selected slot {selected}) to {folder}')
    print('Check preview.png and rename any slot files before copying templates to assets/shipyard/.')


if __name__ == '__main__':
    main()
