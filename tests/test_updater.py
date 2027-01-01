"""The update from GitHub and the file swap, with a made-up release and a stand-in for Folio.exe."""
import io,json,os,tempfile,unittest,zipfile
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch
import test_update
import engine,recovery,update

def release(version='9.9.9',extra=(),**change):
    data=io.BytesIO();top=update.package(version)+'/'
    with zipfile.ZipFile(data,'w') as z:
        for n in update.NEEDED:z.writestr(top+n,f"VERSION='{version}'" if n=='app/update.py' else 'new')
        for n in extra:z.writestr(n,'x')
    raw=data.getvalue();name=update.package(version)+'.zip';base=f'https://github.com/{update.REPO}/releases/download/v{version}/'
    info=dict(tag_name='v'+version,body='What is new.\n\nSmall print.',assets=[dict(name=name,size=len(raw),browser_download_url=base+name,digest='sha256:'+sha256(raw).hexdigest()),
        dict(name=name+'.sha256',size=96,browser_download_url=base+name+'.sha256')])
    info.update(change)
    return {f'https://api.github.com/repos/{update.REPO}/releases/latest':json.dumps(info).encode(),base+name:raw,base+name+'.sha256':(sha256(raw).hexdigest()+'  '+name).encode()}

class Updater(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.base=Path(tmp.name)/'app folder';self.profile=Path(tmp.name)/'profile';self.profile.mkdir()
        for n in update.NEEDED+('mine.txt','runtime/LICENSE.txt'):
            (self.base/n).parent.mkdir(parents=True,exist_ok=True);(self.base/n).write_text('old')
        self.s=engine.Store(self.profile/'mail.db');self.s.desktop_test=True
        self.pages=release()
        def fetch(url,limit,sink=None):
            raw=self.pages[url];engine.check(len(raw)<=limit,'larger')
            return sink(raw) if sink else raw
        for p in (patch.object(update,'BASE',self.base),patch.object(update,'fetch',fetch),patch.object(update,'supported',lambda s:True)):
            p.start();self.addCleanup(p.stop)
    def text(self,n):return (self.base/n).read_text()
    def test_offers_only_newer_versions(self):
        r=update.info(self.s);self.assertEqual((r['newer'],r['version'],r['notes']),(True,'9.9.9','What is new.'))
        for v in (update.VERSION,'0.9.99'):
            self.pages=release(v);self.assertFalse(update.info(self.s)['newer']);self.assertRaises(engine.Problem,update.prepare,self.s,v)
        for bad in (dict(draft=True),dict(prerelease=True),dict(tag_name='nightly'),dict(assets=[])):
            self.pages=release(**bad);self.assertRaises(engine.Problem,update.info,self.s)
    def test_prepare_leaves_the_running_version(self):
        update.prepare(self.s,'9.9.9')
        self.assertEqual(self.text('app/ui.js'),'old');self.assertEqual(self.text('_new/app/ui.js'),'new')
        self.assertTrue((self.profile/'update/helper.py').is_file());self.assertTrue((self.profile/'update/runtime/pythonw.exe').is_file())
        self.assertEqual(len(list(recovery.location(self.s).glob('Folio-*.db'))),1)
    def refuse(self,text):
        with self.assertRaisesRegex(engine.Problem,text):update.prepare(self.s,'9.9.9')
        self.assertFalse((self.base/'_new').exists());self.assertEqual(self.text('app/ui.js'),'old');self.assertFalse(self.s.update_lock.locked())
    def test_damaged_or_strange_downloads(self):
        url=next(u for u in self.pages if u.endswith('.zip'));good=self.pages[url]
        self.pages[url]=good[:-1]+b'?';self.refuse('damaged')
        self.pages=release();self.pages[url+'.sha256']=b'0'*64+b'  x';self.refuse('damaged')
        top=update.package('9.9.9')+'/'
        for name in ('other/app.py',top+'../out.txt',top+'a/../../out.txt',top+'C:/x',top+'_previous/x','/etc/x'):
            self.pages=release(extra=[name]);self.refuse('unexpected file')
        self.pages=release()
        with patch.object(update,'NEEDED',update.NEEDED+('app/missing.py',)):self.refuse('not a complete')
        self.assertFalse((self.base.parent/'out.txt').exists())
    def test_only_github(self):
        for p in ('http://github.com/a','https://github.com.example.test/a','https://example.test/a','https://github.com:8443/a'):
            with self.assertRaisesRegex(engine.Problem,'unexpected address'):REAL_FETCH(p,10)
        self.pages=release();key=next(iter(self.pages));d=json.loads(self.pages[key]);d['assets'][0]['browser_download_url']='https://github.com/other/x.zip'
        self.pages[key]=json.dumps(d).encode();self.assertRaises(engine.Problem,update.info,self.s)
    @unittest.skipIf(os.name=='nt','A stand-in script. tools/check_windows_update.py uses the real program.')
    def test_swap_start_and_return(self):
        home=self.profile/'update'
        def go(script):
            self.pages=release();update.prepare(self.s,'9.9.9')
            for folder,text in ((self.base,'echo old >> opened'),(self.base/'_new',script)):
                (folder/'Folio.exe').write_text('#!/bin/sh\n'+text+'\n');(folder/'Folio.exe').chmod(0o755)
            return update.apply(self.base,home,'9.9.9',wait=2,seconds=1)
        # A version that does not open: the old one returns, with an explanation.
        self.assertFalse(go('sleep 30'));self.assertEqual(self.text('app/ui.js'),'old');self.assertEqual(self.text('mine.txt'),'old')
        self.assertIn('previous version is back',update.result(self.s)['error']);self.assertFalse((self.base/'_new').exists());self.assertFalse((self.base/'_previous').exists())
        # A version that opens reports it. The old one is kept beside it.
        self.assertTrue(go(f'printf 9.9.9 > "{home}/started"; sleep 1'))
        self.assertEqual(self.text('app/ui.js'),'new');self.assertEqual(self.text('mine.txt'),'old');self.assertEqual(self.text('_previous/app/ui.js'),'old')
        self.assertEqual(update.result(self.s),dict(version='9.9.9'));self.assertIsNone(update.result(self.s))
        self.s.update_ready='';update.loaded(self.s);self.assertFalse(home.exists())
    def test_a_blocked_file_undoes_the_swap(self):
        update.prepare(self.s,'9.9.9');real=os.rename
        def rename(a,b):
            if Path(a).name=='runtime' and Path(b).parent.name=='_previous':raise PermissionError('in use')
            real(a,b)
        with patch.object(update.os,'rename',rename):self.assertRaises(OSError,update.swap,self.base,.1)
        self.assertEqual([self.text(n) for n in update.NEEDED],['old']*len(update.NEEDED))
    def test_leftovers_of_an_earlier_update(self):
        # Behave like Windows, which refuses to delete a read-only folder.
        real=os.rmdir
        def rmdir(path,**kw):
            if not os.stat(path,**kw).st_mode&0o200:raise PermissionError(13,'read-only')
            real(path,**kw)
        left=self.profile/'update'/'runtime';left.mkdir(parents=True);left.chmod(0o555)
        for folder in (self.base/'_previous',self.base/'_new'):folder.mkdir();folder.chmod(0o555)
        with patch.object(os,'rmdir',rmdir):
            update.prepare(self.s,'9.9.9');update.swap(self.base,.1)
        self.assertEqual(self.text('app/ui.js'),'new');self.assertEqual(self.text('_previous/app/ui.js'),'old');self.assertFalse((self.base/'_new').exists())
        # Files that are really in use: say so before the download, and change nothing.
        def busy(path,**kw):raise PermissionError(13,'in use')
        with patch.object(os,'rmdir',busy):self.assertRaisesRegex(engine.Problem,'still in use',update.prepare,self.s,'9.9.9')
        self.assertEqual(self.text('app/ui.js'),'new');self.assertFalse(self.s.update_lock.locked())
    @unittest.skipUnless(os.name=='nt','Only Windows refuses to delete read-only folders.')
    def test_read_only_folders_do_not_block_the_next_update(self):
        # OneDrive marks the folders it syncs as read-only, and a copy of the runtime folder keeps the mark.
        for folder in [self.base,*self.base.rglob('*')]:
            if folder.is_dir():os.chmod(folder,0o555)
        for _ in range(2):
            update.prepare(self.s,'9.9.9');update.swap(self.base,1)
            self.assertEqual(self.text('app/ui.js'),'new');self.s.update_ready=''
            for folder in (self.base/'_previous').rglob('*'):
                if folder.is_dir():os.chmod(folder,0o555)
        update.loaded(self.s);self.assertFalse((self.profile/'update').exists())
    def test_window_reports_only_during_an_update(self):
        home=self.profile/'update';update.loaded(self.s);self.assertFalse(home.exists())
        home.mkdir();(home/'result.json').write_text('{"version":"1"}');update.loaded(self.s)
        self.assertEqual((home/'started').read_text(),update.VERSION)

REAL_FETCH=update.fetch
if __name__=='__main__':unittest.main()
