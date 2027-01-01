"""Update the packaged app for real on Windows, once to a working and once to a broken version.

Driver:  python tools\\check_windows_update.py <package.zip>
Inside the app: runtime\\python.exe tools\\check_windows_update.py --inside <app folder> <new zip>
"""
from hashlib import sha256
from http.client import HTTPConnection
from pathlib import Path
import json, os, subprocess, sys, tempfile, threading, time, traceback, zipfile

NEXT = '9.9.9'


def inside(root, archive):
    sys.path[:0] = [str(root / 'app'), str(root / 'vendor')]
    import desktop, folio, update
    raw = archive.read_bytes()
    name = update.package(NEXT) + '.zip'
    base = f'https://github.com/{update.REPO}/releases/download/v{NEXT}/'
    info = dict(tag_name='v' + NEXT, body='Test', assets=[
        dict(name=name, size=len(raw), browser_download_url=base + name, digest='sha256:' + sha256(raw).hexdigest()),
        dict(name=name + '.sha256', size=96, browser_download_url=base + name + '.sha256')])

    def fetch(url, limit, sink=None):
        data = json.dumps(info).encode() if url.startswith('https://api.github.com/') else raw if url.endswith('.zip') \
            else f'{sha256(raw).hexdigest()}  {name}\n'.encode()
        return sink(data) if sink else data
    update.fetch = fetch
    hosts = []

    class Host(desktop.Host):
        def __init__(self, *args):
            super().__init__(*args)
            hosts.append(self)

    def post(srv, **body):
        conn = HTTPConnection(srv.addr, timeout=180)
        conn.request('POST', '/api', json.dumps(body), {'Content-Type': 'application/json', 'X-Folio': srv.key, 'Origin': 'http://' + srv.addr})
        answer = json.loads(conn.getresponse().read())
        print(body, '->', str(answer)[:300], flush=True)
        if 'error' in answer:
            os._exit(4)
        return answer['result']

    def click():
        while not (hosts and hosts[0].web and hosts[0].srv.loaded):
            time.sleep(.2)
        srv = hosts[0].srv
        srv.store.set('marker', 'kept')
        found = post(srv, opName='update')
        if not (found['newer'] and found['can']):
            os._exit(5)
        post(srv, opName='update', install=found['version'])
        post(srv, opName='quit', update=True)
    desktop.Host = Host
    threading.Thread(target=click, daemon=True).start()
    try:
        folio.run(test_profile=True, desktop_mode=True)
    except BaseException:
        traceback.print_exc()
        sys.exit(1)


def make(source, target, broken):
    old = source.stem
    with zipfile.ZipFile(source) as a, zipfile.ZipFile(target, 'w', zipfile.ZIP_DEFLATED) as b:
        for i in a.infolist():
            if i.is_dir():
                continue
            data = a.read(i)
            rel = i.filename.split('/', 1)[1]
            if rel == 'app/update.py':
                data = data.replace(f"VERSION='{old.split('-')[1]}'".encode(), f"VERSION='{NEXT}'".encode())
            if broken and rel == 'app/folio.py':
                data = b"raise RuntimeError('Broken on purpose')\n"
            b.writestr(f'Folio-{NEXT}-Windows-x64/{rel}', data)


def running(root):
    script = "Get-CimInstance Win32_Process | ForEach-Object { \"$($_.ProcessId)|$($_.ExecutablePath)\" }"
    out = subprocess.run(['powershell', '-NoProfile', '-Command', script], capture_output=True, text=True, timeout=60).stdout
    return [line.split('|')[0] for line in out.splitlines() if str(root).lower() in line.lower()]


def case(directory, source, broken, failures):
    label = 'broken' if broken else 'working'
    try:
        # A folder name with a space, as in many real paths.
        place = directory / (label + ' copy')
        with zipfile.ZipFile(source) as z:
            z.extractall(place)
        root, profile = place / source.stem, directory / ('profile ' + label)
        profile.mkdir()
        (root / 'my notes.txt').write_text('mine')
        # OneDrive marks folders as read-only. Earlier versions could not delete such leftovers of an update.
        for left in (profile / 'Folio-Test/update/runtime', root / '_previous/app'):
            left.mkdir(parents=True)
            left.chmod(0o555)
        for folder in root.rglob('*'):
            if folder.is_dir():
                folder.chmod(0o555)
        new = directory / (label + '.zip')
        make(source, new, broken)
        before = (root / 'app/update.py').read_text(encoding='utf-8')
        version = source.stem.split('-')[1]
        done = subprocess.run([str(root / 'runtime/python.exe'), '-B', str(Path(__file__).resolve()), '--inside', str(root), str(new)],
                              cwd=root, env=dict(os.environ, LOCALAPPDATA=str(profile)), timeout=240, check=False, capture_output=True, text=True)
        print(label, 'exit', done.returncode, done.stdout, done.stderr, flush=True)
        assert done.returncode == 0, 'Folio did not close cleanly for the update'
        data = profile / 'Folio-Test'
        want = version if broken else NEXT
        until = time.monotonic() + 300
        while time.monotonic() < until:
            try:
                if (data / 'update/started').read_text() == want:
                    break
            except OSError:
                pass
            time.sleep(1)
        else:
            raise AssertionError(f'{want} did not report that it opened. ' + str([p.name for p in data.glob('update/*')]))
        time.sleep(3)
        text = (root / 'app/update.py').read_text(encoding='utf-8')
        assert (f"VERSION='{NEXT}'" in text) != broken, 'Wrong program files'
        assert not broken or text == before
        assert (root / 'my notes.txt').read_text() == 'mine'
        assert not (root / '_new').exists(), 'Leftover files'
        assert (root / '_previous').exists() != broken
        assert running(root), 'Folio is not open after the update'
        import sqlite3
        from contextlib import closing
        with closing(sqlite3.connect(data / 'mail.db')) as db:
            assert db.execute("select v from config where k='marker'").fetchone() == ('"kept"',), 'Profile was not kept'
        print(label, 'update passed', flush=True)
    except Exception:
        failures.append(label)
        traceback.print_exc()
    finally:
        for pid in running(directory / (label + ' copy')):
            subprocess.run(['taskkill', '/PID', pid, '/T', '/F'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)


def main():
    source = Path(sys.argv[1]).resolve()
    failures = []
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
        directory = Path(temp).resolve()
        cases = [threading.Thread(target=case, args=(directory, source, broken, failures)) for broken in (False, True)]
        for t in cases:
            t.start()
        for t in cases:
            t.join()
    if failures:
        raise SystemExit('Update check failed: ' + ', '.join(failures))


if __name__ == '__main__':
    if sys.argv[1] == '--inside':
        inside(Path(sys.argv[2]).resolve(), Path(sys.argv[3]).resolve())
    else:
        main()
