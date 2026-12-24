"""Install Windows ADB and its DLLs separately from the Python adbutils package."""
import hashlib
import os
import subprocess
import sys
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

# adbutils 2.12.0 requires Python >= 3.8. Read only its Windows platform tools,
# keeping the installer's Python 3.7 and adbutils 0.11.0 API intact.
WHEEL = 'adbutils-2.12.0-py3-none-win_amd64.whl'
SHA256 = 'e7629bb5783f4aa40942889da1455c879b21f9d1cc057596003b42f3371543be'
FILES = ('adb.exe', 'AdbWinApi.dll', 'AdbWinUsbApi.dll')
DEST = Path('toolkit/adb-36.0.0')


def stage_adb(wheel, destination):
    payload = wheel.read_bytes()
    if hashlib.sha256(payload).hexdigest() != SHA256:
        raise ValueError(f'Expected the unmodified {WHEEL}')
    with ZipFile(BytesIO(payload)) as archive:
        binaries = {name: archive.read(f'adbutils/binaries/{name}') for name in FILES}
    if destination.exists():
        if all((destination / name).is_file() and (destination / name).read_bytes() == data
               for name, data in binaries.items()):
            return
        raise FileExistsError(f'Refusing to overwrite {destination}')

    # Publish the executable and its DLLs together, never over a running copy.
    with TemporaryDirectory(dir=str(destination.parent)) as temp:
        folder = Path(temp) / 'adb'
        folder.mkdir()
        for name, data in binaries.items():
            (folder / name).write_bytes(data)
        folder.rename(destination)


def main():
    if os.name != 'nt' or not Path('deploy/template').is_file():
        raise SystemExit('Run from the Alas root directory on Windows.')
    DEST.parent.mkdir(exist_ok=True)
    with TemporaryDirectory() as temp:
        subprocess.run([
            sys.executable, '-m', 'pip', 'download', '--no-deps', '--only-binary=:all:',
            '--platform', 'win_amd64', '--python-version', '38', '--dest', temp, 'adbutils==2.12.0'
        ], check=True)
        stage_adb(Path(temp) / WHEEL, DEST)
    subprocess.run([str(DEST / 'adb.exe'), 'version'], check=True)
    print('To use this version without copying adb.exe over emulator installations, run:')
    print(f'python -m deploy.set AdbExecutable=./{DEST.as_posix()}/adb.exe ReplaceAdb=false')


if __name__ == '__main__':
    main()
