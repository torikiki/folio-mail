"""Open the desktop window with an empty test profile, quit it, and fail on any error.

Runs inside the packaged app: runtime\\python.exe tools\\check_windows_quit.py <settings|tray> <app folder>
"""
import json, os, sys, threading, time, traceback
from http.client import HTTPConnection
from pathlib import Path

ROOT = Path(sys.argv[2]).resolve()
sys.path[:0] = [str(ROOT / 'app'), str(ROOT / 'vendor')]
import desktop, folio

hosts = []


class Host(desktop.Host):
    def __init__(self, *args):
        super().__init__(*args)
        hosts.append(self)


def quit_app(way):
    while not (hosts and hosts[0].web):
        time.sleep(.2)
    host = hosts[0]
    time.sleep(5)
    # Put the keyboard focus in the page, as after a click.
    desktop.post(host.hwnd, 0x8003, 0x405, 0)
    time.sleep(2)
    if way == 'tray':
        # Hide the window, then choose Quit Folio in the tray menu.
        desktop.popup = lambda *_: 2
        desktop.post(host.hwnd, 0x10, 0, 0)
        time.sleep(2)
        desktop.post(host.hwnd, 0x8003, 0x205, 0)
    else:
        conn = HTTPConnection(host.srv.addr, timeout=10)
        conn.request('POST', '/api', json.dumps({'opName': 'quit'}),
                     {'Content-Type': 'application/json', 'X-Folio': host.srv.key, 'Origin': 'http://' + host.srv.addr})
        print('quit request', conn.getresponse().status, flush=True)


def give_up():
    print('Folio did not close in time', flush=True)
    os._exit(3)


if __name__ == '__main__':
    desktop.Host = Host
    threading.Thread(target=quit_app, args=(sys.argv[1],), daemon=True).start()
    timer = threading.Timer(90, give_up)
    timer.daemon = True
    timer.start()
    try:
        folio.run(test_profile=True, desktop_mode=True)
    except BaseException:
        traceback.print_exc()
        sys.exit(1)
    print('Quit from', sys.argv[1], 'closed without errors.')
