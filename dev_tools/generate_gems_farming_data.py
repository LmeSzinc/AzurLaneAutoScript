import csv
import json
from pathlib import Path

from module.ship_manager.query.filter import RARITY_FILTER_MAP, TYPE_FILTER_MAP


DATA_DIR = Path(__file__).resolve().parents[1] / "module" / "ship_manager" / "data"


def generate():
    output = DATA_DIR / 'gems_farming'
    common = RARITY_FILTER_MAP['common']
    ship_types = TYPE_FILTER_MAP['cv'] | TYPE_FILTER_MAP['dd']
    with (DATA_DIR / 'index.json').open(encoding='utf-8') as file:
        ships = json.load(file)

    selected = {}
    skin_ids = set()
    for ship_id, ship in ships.items():
        for form in (ship, ship.get('retrofit', {})):
            types = form.get('type', ship['type'])
            if form.get('rarity', ship['rarity']) in common and ship_types.intersection(
                    types if isinstance(types, list) else (types,)):
                selected[ship_id] = {key: value for key, value in ship.items() if key != 'tech'}
                skin_ids.update(ship['skins'])
                break

    output.mkdir(exist_ok=True)
    with (output / 'index.json').open('w', encoding='utf-8', newline='\n') as file:
        file.write('{\n')
        file.write(',\n'.join(
            '  {}: {}'.format(json.dumps(ship_id), json.dumps(ship, ensure_ascii=False, separators=(',', ':')))
            for ship_id, ship in selected.items()
        ))
        file.write('\n}\n')
    with (DATA_DIR / 'hash.csv').open(encoding='utf-8', newline='') as source:
        with (output / 'hash.csv').open('w', encoding='utf-8', newline='') as target:
            writer = csv.writer(target, lineterminator='\n')
            writer.writerow(('skin_id', 'shipyardicon'))
            writer.writerows(
                (row['skin_id'], row['shipyardicon'])
                for row in csv.DictReader(source) if row['skin_id'] in skin_ids
            )


if __name__ == '__main__':
    generate()
