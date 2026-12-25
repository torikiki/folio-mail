"""Portable launcher, mock Windows callbacks and desktop startup contract."""
from pathlib import Path
import ctypes as c
import importlib.util
import os,struct,sys,tempfile,types,unittest,uuid,zipfile
from unittest.mock import patch,MagicMock
BASE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(BASE/'app'))
import folio,launch

def fake_host():
    # A Linux test harness for the callback plumbing, not a Windows UI test.
    spec=importlib.util.spec_from_file_location('desktop_test',BASE/'app'/'desktop.py')
    module=importlib.util.module_from_spec(spec)
    with patch.object(c,'WINFUNCTYPE',c.CFUNCTYPE,create=True),patch.object(c,'windll',MagicMock(),create=True),patch.dict(sys.modules,{'winreg':MagicMock()}):
        spec.loader.exec_module(module)
    return module

class Desktop(unittest.TestCase):
    def test_tracked_windows_launcher(self):
        for name in ('Folio.exe','native/WebView2Loader.dll'):
            data=(BASE/name).read_bytes()
            p=struct.unpack_from('<I',data,60)[0]
            self.assertEqual(data[p:p+6],b'PE\x00\x00\x64\x86')
            if name=='Folio.exe':
                self.assertEqual(struct.unpack_from('<H',data,p+24+68)[0],2)
                self.assertIn(b'#!<launcher_dir>\\runtime\\pythonw.exe -B\nPK',data)
        with zipfile.ZipFile(BASE/'Folio.exe') as exe:
            self.assertEqual(exe.namelist(),['__main__.py'])
            with patch.object(launch,'main') as entry:
                exec(exe.read('__main__.py'),{})
                entry.assert_called_once()
        self.assertIn(b'CreateCoreWebView2EnvironmentWithOptions',(BASE/'native/WebView2Loader.dll').read_bytes())

    def test_cli_profiles(self):
        for args,test,tray in [([],False,False),(['--test-profile'],True,False),(['--tray'],False,True)]:
            with patch.object(sys,'argv',['Folio.exe']+args),patch.object(folio,'run') as run:
                launch.main()
                run.assert_called_once_with(test_profile=test,desktop_mode=True,tray=tray)

    def test_callback_identity_and_lifetime(self):
        d=fake_host()
        host=types.SimpleNamespace(handlers=[])
        iid=uuid.uuid4()
        seen=[]
        cb=d.Handler(host,str(iid),seen.append,True)
        ptr=c.cast(cb.ptr,c.c_void_p)
        self.assertIs(host.handlers[0],cb)
        out=c.c_void_p()
        for guid in (iid.bytes_le,d.UNKNOWN):
            self.assertEqual(d.method(ptr,0,(c.c_void_p,c.c_void_p),guid,c.byref(out)),0)
            self.assertEqual(out.value,ptr.value)
            self.assertEqual(d.method(ptr,2),1)
        self.assertLess(d.method(ptr,0,(c.c_void_p,c.c_void_p),uuid.uuid4().bytes_le,c.byref(out)),0)
        self.assertIsNone(out.value)
        self.assertEqual(d.method(ptr,3,(d.I,d.P),0,1234),0)
        self.assertEqual(seen,[1234])

    def test_navigation(self):
        d=fake_host()
        host=object.__new__(d.Host)
        host.url='http://127.0.0.1:8123/#private'
        host.hwnd=1
        host.uri=lambda arg:arg
        with patch.object(d,'method') as call:
            host.navigating('http://127.0.0.1:8123/')
            call.assert_not_called()
            host.navigating('https://example.test')
            self.assertEqual(call.call_args.args[1],8)
        def event(obj,index,types,*args):
            if index==8: c.cast(args[0],c.POINTER(d.I))[0]=1
        with patch.object(d,'method',event), patch.object(d,'open_uri') as external:
            for uri in ['file:///C:/test','javascript:void(0)','http://127.0.0.1:8123/','data:text/html,test']:
                host.new_window(uri)
            external.assert_not_called()
            host.new_window('https://example.test/')
            external.assert_called_once()

    def test_test_profile_cannot_change_startup(self):
        d=fake_host()
        store=MagicMock(desktop_test=True)
        with self.assertRaises(folio.Problem):d.option(store,dict(startup=True))
        d.winreg.CreateKeyEx.assert_not_called()

    def test_quit_ignores_a_closing_view(self):
        # Closing WebView2 moves the focus back to the window, and the view refuses it.
        d=fake_host()
        with tempfile.TemporaryDirectory() as tmp:
            host=d.Host(MagicMock(test_profile=True),Path(tmp),'http://127.0.0.1:8123/',False)
            host.hwnd,host.controller,host.web,host.tray_ok=1,11,22,True
            host.srv.stop.is_set.return_value=True
            calls=[]
            def method(obj,index,types=(),*args):
                calls.append((obj,index))
                if index==24: host.window_proc(1,7,0,0);host.window_proc(1,5,0,0)
                if index in (12,24): raise OSError('Windows error 0x8007139F')
            with patch.object(d,'method',method),patch.object(d,'destroy') as destroy:
                host.window_proc(1,0x113,d.TIMER,0)
                host.window_proc(1,7,0,0)
                host.close_view()
                destroy.assert_called_once_with(1)
            self.assertIsNone(host.error)
            self.assertEqual(calls,[(11,24),(22,2),(11,2)])
        # A hidden window can also refuse the focus while Folio keeps running.
        host.closing,host.controller=False,11
        with patch.object(d,'method',side_effect=OSError): host.window_proc(1,7,0,0)
        self.assertIsNone(host.error)

    def test_geometry_and_tray(self):
        d=fake_host()
        with tempfile.TemporaryDirectory() as tmp:
            server=MagicMock(test_profile=True)
            host=d.Host(server,Path(tmp),'http://127.0.0.1:8123/',False)
            host.hwnd=1
            host.tray_ok=True
            host.rect=[10,20,900,700]
            host.save_geometry()
            self.assertTrue(host.geometry.is_file())
            host.window_proc(1,16,0,0)
            self.assertTrue(host.hidden.is_set())
            host.restore()
            self.assertFalse(host.hidden.is_set())
