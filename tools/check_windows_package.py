"""Verify the actual portable Windows ZIP, then exercise the unpacked executable.

Run on Windows x64 only, in an isolated synthetic profile, without mailbox accounts.
"""
from pathlib import Path
import ctypes as c
from ctypes import wintypes as w
import os
import struct
import subprocess
import sys
import tempfile
import time
import zipfile


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def inspect_notices(root):
    terms = (root / 'LICENSE').read_text(encoding='utf-8')
    for marker in ('Folio Source-Available License', 'License Condition v1.0',
                   'Licensor: Massimiliano Caudullo', 'END OF TERMS AND CONDITIONS'):
        require(marker in terms, f'Missing licence text: {marker}')
    for path in ('NOTICE', 'licenses/GPL-3.0.txt', 'runtime/LICENSE.txt',
                 'native/launcher-LICENSE.txt', 'native/distlib-LICENSE.txt',
                 'native/Microsoft.Web.WebView2.LICENSE.md'):
        require((root / path).stat().st_size > 0, f'Empty notice: {path}')
    for name in ('recurring_ical_events', 'x_wr_timezone'):
        require(any((root / 'vendor').glob(f'{name}-*.dist-info/licenses/LICENSE*')),
                f'Missing library licence: {name}')


def inspect_package(root):
    inspect_notices(root)
    for name in ('Folio.exe', 'native/WebView2Loader.dll', 'runtime/pythonw.exe', 'runtime/python.exe'):
        data = (root / name).read_bytes()
        offset = struct.unpack_from('<I', data, 60)[0]
        require(data[offset:offset+6] == b'PE\x00\x00\x64\x86', f'{name}: not x64 PE')
    with zipfile.ZipFile(root / 'runtime/python314.zip') as archive:
        require('ctypes/wintypes.pyc' in archive.namelist(), 'Missing Windows ctypes runtime')
    path_config = (root / 'runtime/python314._pth').read_text().splitlines()
    require('..\\app' in path_config and '..\\vendor' in path_config, 'Runtime search paths incomplete')
    require((root / 'vendor').is_dir(), 'Missing vendor dependencies')
    with zipfile.ZipFile(root / 'Folio.exe') as exe:
        require(exe.namelist() == ['__main__.py'], 'Invalid desktop launcher payload')
    subprocess.run([str(root / 'runtime/python.exe'), '-B', 'app/folio.py', '--help'], cwd=root, check=True, timeout=30)


def find_ready_window():
    user = c.WinDLL('user32', use_last_error=True)
    callback = c.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
    user.EnumWindows.argtypes = [callback, w.LPARAM]
    user.EnumChildWindows.argtypes = [w.HWND, callback, w.LPARAM]
    user.GetWindowTextW.argtypes = [w.HWND, w.LPWSTR, c.c_int]
    user.GetClassNameW.argtypes = [w.HWND, w.LPWSTR, c.c_int]
    user.IsWindowVisible.argtypes = [w.HWND]
    ready = []

    @callback
    def window(hwnd, _):
        title = c.create_unicode_buffer(256)
        user.GetWindowTextW(hwnd, title, len(title))
        if title.value != 'Folio TEST' or not user.IsWindowVisible(hwnd):
            return True
        children = []
        @callback
        def child(handle, _):
            name = c.create_unicode_buffer(256)
            user.GetClassNameW(handle, name, len(name))
            children.append(name.value)
            return True
        user.EnumChildWindows(hwnd, child, 0)
        if any('Chrome_RenderWidgetHostHWND' in name or name.startswith('Chrome_WidgetWin') for name in children):
            ready.append(hwnd)
        return True
    user.EnumWindows(window, 0)
    return bool(ready)


def smoke(root, profile):
    env = dict(os.environ, LOCALAPPDATA=str(profile))
    profile.mkdir()
    proc = subprocess.Popen([str(root / 'Folio.exe'), '--test-profile'], cwd=root, env=env)
    try:
        for _ in range(90):
            if proc.poll() is not None:
                raise RuntimeError(f'Portable launcher exited early ({proc.returncode})')
            if (profile / 'Folio-Test' / 'instance.lock').exists() and find_ready_window():
                require(not (profile / 'Folio').exists(), 'Regular profile must not be used')
                time.sleep(3)
                require(proc.poll() is None and find_ready_window(), 'Desktop failed after starting')
                print('Portable launcher opened a visible Folio TEST WebView2 window in an empty profile.')
                return
            time.sleep(1)
        raise TimeoutError('No initialized Folio TEST WebView2 window after 90 seconds')
    finally:
        subprocess.run(['taskkill', '/PID', str(proc.pid), '/T', '/F'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
        try: proc.wait(timeout=10)
        except subprocess.TimeoutExpired: proc.kill(); proc.wait()


def quit_cleanly(root, directory):
    """Quit from Settings, from the tray menu and during a sync. None may end in the error dialog."""
    failed = []
    for way in ('settings', 'tray', 'sync'):
        profile = directory / ('quit-' + way)
        profile.mkdir()
        script = Path(__file__).resolve().with_name('check_windows_quit.py')
        result = subprocess.run([str(root / 'runtime/python.exe'), '-B', str(script), way, str(root)], cwd=root,
                                env=dict(os.environ, LOCALAPPDATA=str(profile)), timeout=150, check=False)
        if result.returncode: failed.append(way)
    require(not failed, 'Folio reported an error after quitting from: ' + ', '.join(failed))


def main():
    require(sys.platform == 'win32' and sys.maxsize > 2**32, 'Run on Windows x64')
    archive_path = Path(sys.argv[1]).resolve()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
        directory = Path(temp)
        with zipfile.ZipFile(archive_path) as archive:
            require(archive.testzip() is None, 'Corrupt artifact')
            archive.extractall(directory)
        root = directory / archive_path.stem
        inspect_package(root)
        smoke(root, directory / 'profile')
        quit_cleanly(root, directory)


if __name__ == '__main__':
    main()
