import argparse
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image


def load_samples(source, grids, rows, padding):
    if source.is_dir():
        paths = sorted(path for path in source.glob('*.png') if path.is_file())
    else:
        paths = [source]

    samples = []
    for path in paths:
        with Image.open(str(path)) as image:
            image = np.array(image.convert('RGB'))

        for row in range(rows):
            for column in range(int(grids.grid_shape[0])):
                left, top, right, bottom = map(int, grids[column, row].area)
                if left < 0 or top < 0 or right > image.shape[1] or bottom > image.shape[0]:
                    raise ValueError(
                        'Level grid outside image: {} row={} column={}'.format(path, row, column)
                    )

                level = image[top:bottom, left:right]
                search_top = max(0, top - padding)
                search_bottom = min(image.shape[0], bottom + padding)
                search = image[search_top:search_bottom, left:right].astype(np.float32)
                samples.append((level, search))

    if not samples:
        raise ValueError('No input images')
    return samples


def create_seed(samples, ocr, is_jp):
    width = 23 if is_jp else 17
    for level, _ in samples:
        digits = ocr.pre_process(level.copy())
        if digits.shape == (1, 1):
            continue

        # JP preprocessing adds a two-pixel border around the digit image.
        digit_width = digits.shape[1] - (4 if is_jp else 0)
        left = level.shape[1] - digit_width - width
        if 0 <= left and left + width <= level.shape[1]:
            return level[:, left:left + width].astype(np.float32)

    raise ValueError('LevelOcr could not locate L in any level grid')


def refine_template(template, samples, threshold, max_rounds):
    height, width = template.shape[:2]
    previous_positions = None
    seen_positions = set()
    stable_rounds = 0

    for _ in range(max_rounds):
        crops = []
        positions = []
        for _, image in samples:
            result = cv2.matchTemplate(image, template, cv2.TM_CCOEFF_NORMED)
            _, score, _, position = cv2.minMaxLoc(result)
            if not np.isfinite(score) or score <= threshold:
                positions.append(None)
                continue

            positions.append(position)
            x, y = position
            crops.append(image[y:y + height, x:x + width])

        if not crops:
            raise ValueError('No samples matched the current template')

        template = np.mean(np.stack(crops), axis=0, dtype=np.float32)
        positions = tuple(positions)
        stable_rounds = stable_rounds + 1 if positions == previous_positions else 0
        if stable_rounds >= 2:
            break
        if positions in seen_positions and positions != previous_positions:
            raise ValueError('Template iteration entered a cycle')

        seen_positions.add(positions)
        previous_positions = positions

    return template


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('input', type=Path)
    parser.add_argument('--server', choices=('cn', 'en', 'jp', 'tw'), required=True)
    parser.add_argument('--rows', type=int, default=3)
    parser.add_argument('--vertical-padding', type=int, default=2)
    parser.add_argument('--threshold', type=float, default=0.65)
    parser.add_argument('--max-rounds', type=int, default=20)
    args = parser.parse_args()
    if args.max_rounds < 1 or args.rows < 1 or args.vertical_padding < 0:
        parser.error('Rounds and rows must be positive; padding must be non-negative')

    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root))
    # Select the server before importing server-dependent grids.
    import module.config.server as server
    server.server = args.server
    from module.combat.level import LevelOcr
    from module.retire.dock import CARD_LEVEL_GRIDS

    samples = load_samples(args.input, CARD_LEVEL_GRIDS, args.rows, args.vertical_padding)
    seed = create_seed(samples, LevelOcr(buttons=[]), args.server == 'jp')
    template = refine_template(seed, samples, args.threshold, args.max_rounds)

    output = root / 'assets' / args.server / 'ship_manager' / 'TEMPLATE_LEVEL.png'
    output.parent.mkdir(parents=True, exist_ok=True)
    pixels = np.clip(np.rint(template), 0, 255).astype(np.uint8)
    Image.fromarray(pixels).save(str(output))


if __name__ == '__main__':
    main()
