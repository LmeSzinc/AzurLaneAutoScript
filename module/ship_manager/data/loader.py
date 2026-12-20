import base64
import binascii
import json
from pathlib import Path
from typing import Optional

from module.base.decorator import cached_property
from module.exception import ScriptError


_DATA_DIR = Path(__file__).resolve().parent


class ShipInfo:
    def __init__(self, dataset: Optional[str] = None):
        if dataset is None:
            self._directory = _DATA_DIR
        else:
            if not dataset or dataset in ('.', '..') or Path(dataset).name != dataset:
                raise ValueError(f'Invalid ship dataset: {dataset!r}')
            self._directory = _DATA_DIR / dataset

    @cached_property
    def ship_data(self):
        with (self._directory / 'index.json').open(encoding='utf-8') as file:
            return json.load(file)

    @cached_property
    def hash_info(self):
        with (_DATA_DIR / 'metadata.json').open(encoding='utf-8') as file:
            info = json.load(file)
        if not isinstance(info, dict):
            raise ScriptError('Invalid ship hash metadata')
        if info.get('method') != 'pHash':
            raise ScriptError(f"Unsupported ship hash method: {info.get('method')!r}")
        if info.get('encoding') != 'base64':
            raise ScriptError(f"Unsupported ship hash encoding: {info.get('encoding')!r}")
        size = info.get('size')
        if type(size) is not int or size < 2:
            raise ScriptError('Invalid ship hash size')
        icon_types = info.get('icon_types')
        if (not isinstance(icon_types, list) or not icon_types
                or any(not isinstance(kind, str) or not kind or kind == 'skin_id' for kind in icon_types)
                or len(set(icon_types)) != len(icon_types)):
            raise ScriptError('Invalid ship hash icon types')
        return info

    def _read_hash_columns(self, file):
        columns = file.readline().decode('utf-8').rstrip('\r\n').split(',')
        icon_types = set(columns) - {'skin_id'}
        if ('skin_id' not in columns or not icon_types
                or len(set(columns)) != len(columns)
                or not icon_types.issubset(self.hash_info['icon_types'])):
            raise ScriptError('Unexpected ship hash CSV header')
        return columns

    @cached_property
    def icon_types(self):
        with (self._directory / 'hash.csv').open('rb') as file:
            columns = self._read_hash_columns(file)
        return tuple(kind for kind in columns if kind != 'skin_id')

    def load_hashes(self, icon_type):
        return self._load_hashes_file(self._directory / 'hash.csv', icon_type)

    def load_loading_hashes(self):
        return self._load_hashes_file(_DATA_DIR / 'loading_hash.csv', 'shipyardicon')

    def _load_hashes_file(self, path, icon_type):
        # pHash packs any remaining bits into a final byte.
        hash_size = (self.hash_info['size'] ** 2 + 7) // 8
        hashes = {}
        # Generated CSV uses one unquoted record per line.
        with path.open('rb') as file:
            columns = self._read_hash_columns(file)
            if icon_type == 'skin_id' or icon_type not in columns:
                raise ValueError(f"Unknown icon type: {icon_type}")
            skin_column = columns.index('skin_id')
            hash_column = columns.index(icon_type)
            for line_number, line in enumerate(file, 2):
                line = line.rstrip(b'\r\n')
                if not line:
                    continue
                row = line.split(b',')
                if len(row) != len(columns) or b'"' in line:
                    raise ScriptError(f'Invalid ship hash CSV row at line {line_number}')
                skin_id = row[skin_column].decode('utf-8')
                if not skin_id or skin_id in hashes:
                    raise ScriptError(f'Empty or duplicate ship hash skin_id: {skin_id!r}')
                hashes[skin_id] = self._decode_hash(row[hash_column], hash_size, skin_id, icon_type)
        return hashes

    @staticmethod
    def _decode_hash(value, hash_size, skin_id, icon_type):
        if not value:
            return None
        try:
            # The upstream CSV omits Base64 padding.
            digest = base64.b64decode(value + b'=' * (-len(value) % 4), validate=True)
        except (ValueError, binascii.Error) as error:
            raise ScriptError(f'Invalid Base64 hash for {skin_id}/{icon_type}') from error
        if len(digest) != hash_size:
            raise ScriptError(f'Invalid hash length for {skin_id}/{icon_type}: {len(digest)} bytes')
        return digest

    def get_ship(self, ship_id):
        return self.ship_data.get(str(ship_id))

    @staticmethod
    def is_research(code: int) -> bool:
        """PR and DR ships share the 2xxxx collection code range."""
        return code // 10000 == 2

    def iter_ships(self):
        return iter(self.ship_data.values())
