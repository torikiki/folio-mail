"""Folio desktop launcher and authenticated loopback transport."""
import argparse
import os, sys, time, threading, secrets, json, subprocess, webbrowser, traceback
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
BASE=Path(__file__).resolve().parent
sys.path.insert(0,str(BASE.parent/'vendor'))
sys.path.insert(0,str(BASE))
from engine import Store,register,start_sync,stop_sync,fetch_body,original,draft,deliver,Problem,check,decoded,encoded,err,dumps,MIB
from services import calendar
from transfer import export_settings,transfer

import recovery
def dispatch(store,op,p):
    if op in ('write','askSearch','askSummary','reviewFollow'):
        import assistant
        with assistant.interactive(store): return handle(store,op,p)
    return handle(store,op,p)

def handle(store,op,p):
    if op in ('changes','cancelChange','keepLocal'):
        import mail_sync
        if op!='changes':mail_sync.cancel(store,p['ticket'],op=='keepLocal')
        return mail_sync.review(store)
    if op=='reviewFollow':
        import assistant
        from review import review,Unavailable
        try: result=review(store,p)
        except Unavailable: raise
        except Problem as e:
            # One unusable answer must not stop a longer review.
            assistant.save(store,p['id'],p['ids'],None,True,None)
            return dict(status='failed',reason=str(e))
        assistant.save(store,p['id'],p['ids'],result)
        return result
    if op=='assistant':
        import assistant
        if 'id' in p: assistant.decide(store,p['id'],p.get('accept'))
        if p.get('retry') is True: store.ai_retry=True
        return assistant.info(store)
    if op=='desktop':
        check(hasattr(store,'desktop_test'),'Open Folio.exe for desktop settings.')
        from desktop import option
        return option(store,p)
    if op=='pulse':
        import watcher
        return watcher.pulse(store)
    if op=='history':return recovery.history(store)
    if op=='backups':
        if 'folder' in p:recovery.configure(store,p)
        if p.get('manual'):recovery.backup(store,True)
        return recovery.info(store)
    if op=='folders':
        from engine import folder_edit
        return folder_edit(store,p)
    if op in ('askSearch','askSummary'):
        import askmail
        return askmail.search(store,p) if op=='askSearch' else askmail.analyze(store,p)
    if op=='state':
        if p.get('incremental'):
            import fast
            return fast.state(store,p)
        return store.snapshot(compact=True)
    if op=='detail': return store.detail(int(p['id']))
    if op=='searchBody': return store.body_search(p['terms'])
    if op=='exportSettings': return export_settings(store)
    if op in ('previewSettings','importSettings'): return transfer(store,p['data'],op=='importSettings')
    if op=='settings':
        store.set('settings',p)
        return True
    if op=='register': return register(store,p)
    if op=='forget': return store.forget(int(p['id']))
    if op=='sync': return start_sync(store,p['ids'])
    if op=='progress': return store.progress.snapshot()
    if op=='fetch': return fetch_body(store,int(p['id']))
    if op=='logos':
        import logos
        return logos.logos(store,p['hosts'])
    if op=='original': return original(store,int(p['id']))
    if op=='patchMany': return store.update_many(p['ids'],p['values'])
    if op=='patch': return store.update(int(p['id']),p['values'])
    if op=='draft': return draft(store,p)
    if op=='discard':
        from engine import check_edit
        with store.edit_lock:
            check_edit(store,p)
            with store.db() as c: c.execute("delete from message where box='draft' and uid=?",(p['key'],))
        return True
    if op=='send': return deliver(store,p)
    if op=='import': return store.ingest(decoded(p['data']))
    if op=='file':
        n,content=store.attachment(int(p['id']),int(p['index']))
        return dict(name=n,data=encoded(content))
    if op=='meaning':
        import meaning
        if p.get('pull') is True: meaning.pull(store)
        if p.get('retry') is True: store.meaning_retry=True
        return meaning.info(store)
    if op=='write':
        import writing
        return writing.write(store,p)
    if op=='calendar': return calendar(store,p)
    if op=='update':
        import update
        if p.get('install'): return update.prepare(store,p['install'])
        return update.result(store) if p.get('result') is True else update.info(store)
    if op=='ping': return True
    raise Problem('Unknown operation.')

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*a): pass
    def reply(self,status,data=b'',mime='application/json'):
        self.send_response(status)
        self.send_header('Content-Type',mime)
        self.send_header('Content-Length',str(len(data)))
        self.send_header('Cache-Control','no-store')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Cross-Origin-Resource-Policy','same-origin')
        self.send_header('Content-Security-Policy',"default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; font-src data:; connect-src 'self'; img-src data: https:; base-uri 'none'; frame-ancestors 'none'; form-action 'none'")
        self.end_headers()
        if data: self.wfile.write(data)
    def do_GET(self):
        if self.headers.get('Host')!=self.server.addr: return self.reply(403)
        if self.path=='/':
            page = (BASE/'index.html').read_bytes()
            if self.server.test_profile:
                page = page.replace(b'<title>Folio', b'<title>TEST | Folio', 1)
                page = page.replace(b'</svg>Folio<span', b'</svg>Folio TEST<span', 1)
            return self.reply(200,page,'text/html; charset=utf-8')
        if self.path=='/ui.js':
            return self.reply(200,(BASE/'ui.js').read_bytes(),'application/javascript; charset=utf-8')
        return self.reply(404)
    def do_POST(self):
        host=self.server.addr
        if self.path!='/api' or self.headers.get('Host')!=host or self.headers.get('Origin')!='http://'+host or not secrets.compare_digest(self.headers.get('X-Folio',''),self.server.key):
            return self.reply(403)
        if self.headers.get_content_type()!='application/json': return self.reply(415)
        self.server.last=time.monotonic()
        try:
            n=int(self.headers.get('Content-Length','0'))
            check(0<n<=46*MIB,'Request size outside limits.')
            p=json.loads(self.rfile.read(n))
            op=p.pop('opName')
            if op=='quit':
                stop_sync(self.server.store)
                try:
                    check(not self.server.store.pending_config,'Wait for pending write settings before quitting.')
                    if p.get('update') is True:
                        import update
                        update.hand_over(self.server.store)
                except Exception:
                    self.server.store.progress.halt.clear()  # Folio stays open.
                    raise
                self.reply(200,b'{"result":true}')
                self.server.stop.set()
                return
            result=dispatch(self.server.store,op,p)
            data=dumps(dict(result=result)).encode()
            if op=='state' and not self.server.loaded:
                self.server.loaded=True
                import update
                try:update.loaded(self.server.store)
                except OSError:pass
        except Exception as e:
            data=dumps(dict(error=err(e))).encode()
        self.server.last=time.monotonic()
        self.reply(200,data)

def create(directory, *, test_profile=False):
    directory.mkdir(exist_ok=True,parents=True,mode=0o700)
    srv=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    srv.test_profile = test_profile
    srv.loaded = False
    srv.addr='127.0.0.1:'+str(srv.server_port)
    srv.key=secrets.token_urlsafe(32)
    srv.store=Store(directory/'mail.db')
    srv.stop=threading.Event()
    srv.last=time.monotonic()
    return srv

def profile_directory(test_profile=False):
    if os.name == 'nt':
        root = Path(os.environ['LOCALAPPDATA'])
        return root / ('Folio-Test' if test_profile else 'Folio')
    return Path.home() / '.local' / 'share' / ('folio-test' if test_profile else 'folio')


def main(argv=None):
    parser = argparse.ArgumentParser(description='Launch Folio Mail', allow_abbrev=False)
    parser.add_argument('--test-profile', action='store_true',
                        help='Use a separate, persistent profile for development')
    run(test_profile=parser.parse_args(argv).test_profile)


def run(*, test_profile=False, desktop_mode=False, tray=False):
    data = profile_directory(test_profile)
    if test_profile:
        if data.resolve() == profile_directory().resolve():
            raise RuntimeError('Test profile resolves to the regular profile.')
        print('TEST profile | Use synthetic data only. Network access is enabled.')
    data.mkdir(exist_ok=True,parents=True,mode=0o700)
    with open(data/'instance.lock','a+b') as handle:
        if os.name=='nt':
            import msvcrt
            handle.seek(0)
            try: msvcrt.locking(handle.fileno(),msvcrt.LK_NBLCK,1)
            except OSError:
                (data/'reopen').touch()
                return
        srv=create(data, test_profile=test_profile)
        import assistant
        threading.Thread(target=assistant.loop,args=(srv.store,srv.stop),daemon=True,name='Follow-up suggestions').start()
        import meaning
        threading.Thread(target=meaning.loop,args=(srv.store,srv.stop),daemon=True,name='Search by meaning').start()
        backup_check=time.monotonic()-3580
        threading.Thread(target=srv.serve_forever,daemon=True).start()
        url='http://'+srv.addr+'/#'+srv.key
        import update
        print('Folio '+update.VERSION+'  |  Local mail engine running. Keep this window open.')
        print('Use Settings > Quit Folio when finished. Ctrl+C also stops the server.')
        try:
            if desktop_mode:
                from desktop import Host
                (data/'reopen').unlink(missing_ok=True)
                Host(srv,data,url,tray).run()
                return
            browser=None
            if os.name=='nt':
                for folder in ('ProgramFiles(x86)','ProgramFiles','LOCALAPPDATA'):
                    for prog in ('Microsoft/Edge/Application/msedge.exe','Google/Chrome/Application/chrome.exe'):
                        path=Path(os.environ.get(folder,'C:/Program Files'))/prog
                        if path.is_file():
                            browser=path
                            break
                    if browser: break
            def show():
                if browser:
                    subprocess.Popen([str(browser),'--app='+url,'--window-size=1440,940','--no-first-run'])
                else: webbrowser.open(url)
            signal=data/'reopen'
            signal.unlink(missing_ok=True)
            show()
            while not srv.stop.wait(1):
                if time.monotonic()-backup_check>3600:
                    backup_check=time.monotonic()
                    recovery.daily(srv.store)
                if signal.exists():
                    signal.unlink(missing_ok=True)
                    srv.last=time.monotonic()
                    show()
                # A suspended WebView or sleeping PC can miss heartbeats. Quit explicitly.
        except KeyboardInterrupt: pass
        finally:
            srv.shutdown()
            srv.server_close()
if __name__=='__main__': main()
