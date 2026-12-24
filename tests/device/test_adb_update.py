import hashlib
from zipfile import ZipFile

import pytest

from deploy.Windows import adb_update


def test_stage_matching_files_only(tmp_path, monkeypatch):
    wheel = tmp_path / adb_update.WHEEL
    with ZipFile(wheel, 'w') as archive:
        for name in adb_update.FILES:
            archive.writestr('adbutils/binaries/' + name, name)
        archive.writestr('adbutils/__init__.py', 'other package contents')

    dest = tmp_path / 'adb'
    with pytest.raises(ValueError):
        adb_update.stage_adb(wheel, dest)
    assert not dest.exists()

    monkeypatch.setattr(adb_update, 'SHA256', hashlib.sha256(wheel.read_bytes()).hexdigest())
    adb_update.stage_adb(wheel, dest)
    adb_update.stage_adb(wheel, dest)
    assert {file.name: file.read_bytes() for file in dest.iterdir()} == {
        name: name.encode() for name in adb_update.FILES
    }

    (dest / 'adb.exe').write_bytes(b'custom')
    with pytest.raises(FileExistsError):
        adb_update.stage_adb(wheel, dest)
    assert (dest / 'adb.exe').read_bytes() == b'custom'
