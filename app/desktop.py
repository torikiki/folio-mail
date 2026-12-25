"""Portable x64 Windows host. Win32 and WebView2 run on the main STA thread."""
import ctypes as c
from ctypes import wintypes as w
import json, queue, threading, time, uuid, winreg
from pathlib import Path
from urllib.parse import urlsplit
from engine import check, start_sync
import recovery, reminders

BASE = Path(__file__).resolve().parents[1]
P, I, U, W = c.c_void_p, c.c_int32, c.c_uint32, c.c_wchar_p
L, Q = c.c_ssize_t, c.c_size_t
REF = c.byref
CALL = c.WINFUNCTYPE
user, shell, ole = c.windll.user32, c.windll.shell32, c.windll.ole32
WM_TRAY, TIMER = 0x8001, 21
RUN_KEY = r'Software\Microsoft\Windows\CurrentVersion\Run'
EXE = BASE/'Folio.exe'
STARTUP = '"'+str(EXE)+'" --tray'
UNKNOWN = uuid.UUID('00000000-0000-0000-c000-000000000046').bytes_le

def bind(lib, name, result, *args):
    fn = getattr(lib, name)
    fn.argtypes, fn.restype = args, result
    return fn

proc = CALL(L, P, U, Q, L)
class Class(c.Structure):
    _fields_ = [('style',U),('callback',proc),('extra',I),('windowExtra',I),
                ('instance',P),('icon',P),('cursor',P),('brush',P),('menu',W),('name',W)]

class Tray(c.Structure):
    _fields_ = [('size',U),('hwnd',P),('id',U),('flags',U),('message',U),('icon',P),
                ('tip',c.c_wchar*128),('state',U),('mask',U),('info',c.c_wchar*256),
                ('timeout',U),('title',c.c_wchar*64),('kind',U),('guid',c.c_byte*16),('balloon',P)]

default = bind(user,'DefWindowProcW',L,P,U,Q,L)
show = bind(user,'ShowWindow',I,P,I)
notify = bind(shell,'Shell_NotifyIconW',I,U,P)
foreground = bind(user,'SetForegroundWindow',I,P)
post = bind(user,'PostMessageW',I,P,U,Q,L)
destroy = bind(user,'DestroyWindow',I,P)
getrect = bind(user,'GetWindowRect',I,P,P)
getclient = bind(user,'GetClientRect',I,P,P)
iconic = bind(user,'IsIconic',I,P)
zoomed = bind(user,'IsZoomed',I,P)
create_menu = bind(user,'CreatePopupMenu',P)
append_menu = bind(user,'AppendMenuW',I,P,U,Q,W)
popup = bind(user,'TrackPopupMenu',I,P,U,I,I,I,P,P)
free_menu = bind(user,'DestroyMenu',I,P)
dispatch = bind(user,'DispatchMessageW',L,P)
free = bind(ole,'CoTaskMemFree',None,P)
open_uri = bind(shell,'ShellExecuteW',L,P,W,W,W,W,I)

def checked(code):
    if code < 0:
        raise OSError('Windows error 0x%08X' % (code & 0xffffffff))

def method(obj, index, types=(), *args):
    table = c.cast(obj,c.POINTER(c.POINTER(P))).contents
    fn = CALL(I,P,*types)(table[index])
    result = fn(obj,*args)
    if index > 2: checked(result)
    return result

class Handler:
    """COM callbacks are retained by the window until the controller is closed."""
    def __init__(self, host, iid, fn, completion=False):
        self.refs = 1
        supported = (UNKNOWN, uuid.UUID(iid).bytes_le)
        @CALL(U,P)
        def add(this):
            self.refs += 1
            return self.refs
        @CALL(U,P)
        def release(this):
            self.refs = max(0,self.refs-1)
            return self.refs
        @CALL(I,P,P,c.POINTER(P))
        def query(this, guid, out):
            out[0] = None
            if c.string_at(guid,16) not in supported: return -2147467262
            out[0] = this
            self.refs += 1
            return 0
        @CALL(I,P,I if completion else P,P)
        def invoke(this, first, second):
            try:
                if completion: checked(first)
                if not second: raise RuntimeError('Empty WebView2 result')
                fn(second)
                return 0
            except Exception as exc:
                host.error = exc
                post(host.hwnd,0x8002,0,0)
                return -2147467259
        self.callbacks = query,add,release,invoke
        self.table = (P*4)(*(c.cast(cb,P) for cb in self.callbacks))
        self.obj = P(c.addressof(self.table))
        self.ptr = REF(self.obj)
        host.handlers.append(self)

def startup_active():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,RUN_KEY) as key:
            return winreg.QueryValueEx(key,'Folio')[0] == STARTUP
    except FileNotFoundError: return False

def option(store, p):
    test = store.desktop_test
    if 'startup' in p:
        check(not test and type(p['startup']) is bool,'Unavailable in test mode.')
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER,RUN_KEY,0,winreg.KEY_SET_VALUE) as k:
            if p['startup']:
                check(EXE.is_file() and len(STARTUP)<260,'Keep Folio in a shorter, permanent folder.')
                winreg.SetValueEx(k,'Folio',0,winreg.REG_SZ,STARTUP)
            elif startup_active(): winreg.DeleteValue(k,'Folio')
    if 'notifications' in p:
        check(type(p['notifications']) is bool,'Invalid preference.')
        store.set('desktopNotifications',p['notifications'])
    if 'reminders' in p:
        check(type(p['reminders']) is bool,'Invalid preference.')
        store.set('desktopReminders',p['reminders'])
    return dict(test=test,startup=not test and startup_active(),notifications=store.get('desktopNotifications',True),
                reminders=store.get('desktopReminders',True))

class Host:
    def __init__(self, server, directory, url, tray_start):
        self.srv,self.store,self.home,self.url = server,server.store,directory,url
        self.store.desktop_test = server.test_profile
        self.caption = 'Folio TEST' if server.test_profile else 'Folio'
        self.signal = directory/'reopen'
        self.start_hidden = tray_start
        self.handlers = []
        self.queue = queue.SimpleQueue()
        self.hidden = threading.Event()
        self.hwnd = self.controller = self.web = self.error = None
        self.tray_ok = False
        self.closing = False
        self.geometry = directory/'window.json'
        self.rect = None
        self.maximized = False
        self.taskbar = bind(user,'RegisterWindowMessageW',U,W)('TaskbarCreated')
        self.ready_by = time.monotonic()+60

    def init_window(self):
        try: bind(user,'SetProcessDpiAwarenessContext',I,P)(-4)
        except AttributeError: user.SetProcessDPIAware()
        bind(shell,'SetCurrentProcessExplicitAppUserModelID',I,W)('Folio.Mail.Test' if self.srv.test_profile else 'Folio.Mail')
        module = bind(c.windll.kernel32,'GetModuleHandleW',P,W)(None)
        icon = bind(user,'LoadImageW',P,P,W,U,I,I,U)(None,str(BASE/'native'/'folio.ico'),1,32,32,0x10)
        if not icon: icon=bind(user,'LoadIconW',P,P,P)(None,32512)
        cursor = bind(user,'LoadCursorW',P,P,P)(None,32512)
        self.wproc = proc(self.window_proc)
        cls = Class(0,self.wproc,0,0,module,icon,cursor,6,None,'FolioMailHost')
        if not bind(user,'RegisterClassW',w.WORD,P)(REF(cls)): raise c.WinError()
        width,height = min(1440,user.GetSystemMetrics(0)),min(940,user.GetSystemMetrics(1)-48)
        x,y = max(0,(user.GetSystemMetrics(0)-width)//2),max(0,(user.GetSystemMetrics(1)-height)//2)
        try:
            a,b,d,e,m = json.loads(self.geometry.read_text())
            test = w.RECT(a,b,a+150,b+32)
            if 460<=d<=16000 and 300<=e<=16000 and bind(user,'MonitorFromRect',P,P,U)(REF(test),0):
                x,y,width,height,self.maximized = a,b,d,e,bool(m)
        except (OSError,ValueError,TypeError,OverflowError): pass
        self.rect = [x,y,width,height]
        create = bind(user,'CreateWindowExW',P,U,W,W,U,I,I,I,I,P,P,P,P)
        self.hwnd = create(0,cls.name,self.caption,0x00cf0000,x,y,width,height,None,None,module,None)
        if not self.hwnd: raise c.WinError()
        self.tray = Tray(c.sizeof(Tray),self.hwnd,1,7,WM_TRAY,icon,self.caption)
        self.add_tray()
        if self.start_hidden and self.tray_ok: self.hidden.set()
        else: show(self.hwnd,3 if self.maximized else 5)
        if not bind(user,'SetTimer',Q,P,Q,U,P)(self.hwnd,TIMER,500,None): raise c.WinError()

    def add_tray(self):
        self.tray.flags = 7
        self.tray_ok = bool(notify(0,REF(self.tray)) or notify(1,REF(self.tray)))
        if not self.tray_ok and self.hidden.is_set(): self.restore()

    def message(self,info):
        self.tray.flags,self.tray.title,self.tray.info,self.tray.kind = 16,self.caption,info,1
        notify(1,REF(self.tray))

    def restore(self):
        self.hidden.clear()
        show(self.hwnd,3 if self.maximized else 9)
        foreground(self.hwnd)
        if self.controller:
            method(self.controller,4,(I,),1)
            self.resize()
            self.focus_view()
        if self.web:
            self.event('folioRestore')

    def event(self,name):
        method(self.web,29,(W,P),"window.dispatchEvent(new Event('"+name+"'))",None)

    def minimize(self):
        if not self.tray_ok:
            show(self.hwnd,6)
            return
        if self.controller: method(self.controller,4,(I,),0)
        show(self.hwnd,0)
        self.hidden.set()

    def menu(self):
        point=w.POINT()
        user.GetCursorPos(REF(point))
        menu=create_menu()
        try:
            append_menu(menu,0,1,'Open '+self.caption)
            append_menu(menu,0,2,'Quit Folio')
            foreground(self.hwnd)
            action=popup(menu,0x102,point.x,point.y,0,self.hwnd,None)
        finally: free_menu(menu)
        post(self.hwnd,0,0,0)
        if action==1: self.restore()
        if action==2:
            self.restore()
            if self.web: self.event('folioQuit')
            else: self.srv.stop.set()

    def resize(self):
        if not self.controller or iconic(self.hwnd): return
        bounds=w.RECT()
        if getclient(self.hwnd,REF(bounds)):
            method(self.controller,6,(w.RECT,),bounds)

    def save_geometry(self):
        if self.rect:
            try: self.geometry.write_text(json.dumps(self.rect+[self.maximized]))
            except OSError: pass

    def monitor(self):
        # Keep mail current when Chromium suspends a hidden page. Avoid a
        # second scheduled job while the visible window owns the sync timer.
        last_sync = last_backup = last_check = 0
        last_id = None
        while not self.srv.stop.wait(2):
            try:
                now=time.monotonic()
                if self.signal.exists():
                    self.signal.unlink(missing_ok=True)
                    self.queue.put('open')
                if now-last_backup>=3600 or not last_backup:
                    last_backup=now
                    recovery.daily(self.store)
                if not last_check or now-last_check>=30:
                    last_check=now
                    self.remind()
                if self.hidden.is_set() and (not last_sync or now-last_sync>=120):
                    last_sync=now
                    if not self.store.progress.snapshot()['running']:
                        ids=[a['id'] for a in self.store.accounts() if a.get('kind')=='imap' and a['unlocked']]
                        if ids and not self.srv.stop.is_set(): start_sync(self.store,ids)
                with self.store.db() as db:
                    top=db.execute('select coalesce(max(id),0) from message').fetchone()[0]
                    if last_id is not None and top>last_id:
                        count=db.execute("""select count(*) from message where id>? and id<=?
                            and box like 'imap:%' and stamp>=?
                            and coalesce(json_extract(local,'$.folder'),json_extract(data,'$.folder'))='Inbox'
                            and coalesce(json_extract(local,'$.unread'),json_extract(data,'$.unread'))=1""",
                            (last_id,top,int(time.time())-900)).fetchone()[0]
                        if count and self.store.get('desktopNotifications',True): self.queue.put(count)
                    last_id=max(last_id or 0,top)
            except Exception:
                # A transient sync or database error must not strand the tray.
                continue

    def remind(self):
        with self.store.db() as db: reminders.wake(self.store,db)
        count=reminders.take_woken(self.store)
        if count and self.store.get('desktopNotifications',True):
            self.queue.put('A snoozed email is back in your inbox' if count==1 else f'{count} snoozed emails are back in your inbox')
        text=reminders.daily(self.store)
        if text: self.queue.put(text)

    def close_view(self):
        # Closing moves the focus and sends window messages back to us. Forget the
        # view first, so that none of them reaches a closed controller.
        self.closing=True
        controller,web,self.controller,self.web=self.controller,self.web,None,None
        if controller:
            try: method(controller,24)
            except OSError: pass
        if web: method(web,2)
        if controller: method(controller,2)

    def focus_view(self):
        # A hidden or closing view refuses the focus. That is not a failure.
        if not self.controller: return
        try: method(self.controller,12,(I,),0)
        except OSError: pass

    def tick(self):
        if self.closing: return
        if self.srv.stop.is_set():
            self.closing=True
            self.save_geometry()
            self.close_view()
            destroy(self.hwnd)
            return
        if not self.web and time.monotonic()>self.ready_by:
            raise TimeoutError('WebView2 startup took too long.')
        while not self.queue.empty():
            change=self.queue.get_nowait()
            if change=='open': self.restore()
            elif self.tray_ok and isinstance(change,str): self.message(change)
            elif self.tray_ok: self.message('New mail in your inbox' if change==1 else f'{change} new messages in your inbox')

    def window_proc(self,h,msg,a,b):
        try:
            if msg==2:
                if self.tray_ok: notify(2,REF(self.tray))
                user.PostQuitMessage(0)
                return 0
            if not self.hwnd: return default(h,msg,a,b)
            if msg==self.taskbar and self.taskbar:
                self.add_tray()
                return 0
            if msg==WM_TRAY:
                if b in (0x202,0x205,0x405): post(h,0x8003,b,0)
                return 0
            if msg==0x8003:
                if a==0x205: self.menu()
                else: self.restore()
                return 0
            if msg==0x8002 and self.error: raise self.error
            if msg==0x113:
                if a==TIMER: self.tick()
                return 0
            if msg==0x10 or (msg==0x112 and a&0xfff0==0xf020 and self.tray_ok):
                self.minimize()
                return 0
            if msg in (3,5) and not iconic(h):
                r=w.RECT()
                self.maximized=bool(zoomed(h))
                if not self.maximized and getrect(h,REF(r)):
                    self.rect=[r.left,r.top,r.right-r.left,r.bottom-r.top]
                if msg==5: self.resize()
                elif self.controller: method(self.controller,23)
            if msg==0x2e0:
                r=c.cast(b,c.POINTER(w.RECT)).contents
                bind(user,'SetWindowPos',I,P,P,I,I,I,I,U)(h,None,r.left,r.top,r.right-r.left,r.bottom-r.top,0x14)
                return 0
            if msg==7: self.focus_view()
            if msg==0x16 and a: self.save_geometry()
        except Exception as exc:
            self.error=exc
            user.PostQuitMessage(1)
            return 0
        return default(h,msg,a,b)

    def webview(self):
        self.loader=c.WinDLL(str(BASE/'native'/'WebView2Loader.dll'))
        init=bind(self.loader,'CreateCoreWebView2EnvironmentWithOptions',I,W,W,P,P)
        cb=Handler(self,'4e8a3389-c9d8-4bd2-b6b5-124fee6cc14d',self.environment,True)
        checked(init(None,str(self.home/'WebView2'),None,cb.ptr))

    def environment(self,env):
        cb=Handler(self,'6c4819f3-c9b7-4260-8127-c9f5bde7f68c',self.created,True)
        method(env,3,(P,P),self.hwnd,cb.ptr)

    def created(self,controller):
        method(controller,1)
        self.controller=controller
        web=P()
        method(controller,25,(P,),REF(web))
        self.web=web.value
        for index,iid,fn in [
            (7,'9adbe429-f36d-432b-9ddc-f8881fbd76e3',self.navigating),
            (44,'d4c185fe-c81c-4989-97af-2d3fa7ab5651',self.new_window)]:
            cb=Handler(self,iid,fn)
            token=c.c_int64()
            method(self.web,index,(P,P),cb.ptr,REF(token))
        self.resize()
        method(controller,4,(I,),int(not self.hidden.is_set()))
        method(self.web,5,(W,),self.url)

    def uri(self,args):
        string=P()
        method(args,3,(P,),REF(string))
        try: return c.wstring_at(string) if string.value else ''
        finally: free(string)

    def navigating(self,args):
        url=self.uri(args)
        if url.startswith('blob:'+self.url.split('#',1)[0]): return
        if url.split('#',1)[0]!=self.url.split('#',1)[0]:
            method(args,8,(I,),1)

    def new_window(self,args):
        method(args,6,(I,),1)
        user_click=I()
        method(args,8,(P,),REF(user_click))
        if not user_click.value: return
        url=self.uri(args)
        try: parsed=urlsplit(url)
        except ValueError: return
        if parsed.scheme in ('http','https') and parsed.hostname and parsed.hostname not in ('127.0.0.1','localhost','::1'):
            open_uri(self.hwnd,'open',url,None,None,1)
        elif parsed.scheme in ('mailto','tel') and not any(ch in url for ch in '\r\n"'):
            open_uri(self.hwnd,'open',url,None,None,1)

    def run(self):
        checked(ole.CoInitializeEx(None,2))
        try:
            self.init_window()
            self.webview()
            threading.Thread(target=self.monitor,daemon=True).start()
            msg=w.MSG()
            while True:
                ret=user.GetMessageW(REF(msg),None,0,0)
                if ret<=0: break
                user.TranslateMessage(REF(msg))
                dispatch(REF(msg))
            if ret==-1: raise c.WinError()
            if self.error: raise self.error
        finally:
            self.srv.stop.set()
            if self.tray_ok: notify(2,REF(self.tray))
            self.tray_ok=False
            closed=self.closing
            self.close_view()
            if self.hwnd and not closed: destroy(self.hwnd)
            ole.CoUninitialize()
