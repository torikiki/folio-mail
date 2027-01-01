"""Offline concurrency regression cases for the Windows preview."""
from test_update import account, engine, Store, patch, tempfile, Path, unittest, threading, time
from contextlib import nullcontext
import http.client,json
import folio,mail_sync

class QueueTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store=Store(Path(temp.name)/'test.db')
        self.ids=[self.store.register(account(n),'demo') for n in (1,2)]

    def edit(self,idx,**values):
        a=self.store.account(idx)
        with patch.object(engine,'imap',return_value=nullcontext(None)),patch.object(engine,'list_boxes',return_value=a['boxes']):
            return engine.register(self.store,dict(a,smtp='',signature='New',**values))

    def test_save_while_active(self):
        s=self.store
        a,b=self.ids
        batches=[]
        entered=threading.Event()
        allowed=threading.Event()
        def fake(store,ids):
            batches.append([(i,store.account(i)['signature']) for i in ids])
            if len(batches)==1:
                entered.set()
                allowed.wait(3)
                raise engine.Problem('Synthetic interruption')
        with patch.object(engine,'sync_batch',fake):
            engine.start_sync(s,[a])
            try:
                self.assertTrue(entered.wait(2))
                for i in [b,a]:
                    self.assertEqual(self.edit(i),i)
                    self.assertEqual(s.account(i)['signature'],'New')
                    for _ in range(2):engine.start_sync(s,[i])
                self.assertEqual(s.progress.snapshot()['queued'],[b,a])
            finally:allowed.set()
            for _ in range(200):
                if not s.progress.snapshot()['running']:break
                time.sleep(.01)
            self.assertEqual(s.progress.snapshot()['phase'],'partial')
            self.assertEqual(batches[1:],[[(b,'New'),(a,'New')]])

    def test_deferred_upload_permission(self):
        s=self.store
        a=self.ids[0]
        def fake(*args):
            self.assertTrue(self.edit(a,twoWay=True)['pending'])
            self.assertFalse(s.account(a)['twoWay'])
            self.assertEqual(s.account(a)['signature'],'New')
        with patch.object(mail_sync,'flush',fake):
            engine.flush_current(s,None,s.account(a))
        self.assertTrue(s.account(a)['twoWay'])
        self.assertFalse(s.pending_config)

class QuitTests(unittest.TestCase):
    """Quitting during a sync, through the same request as Settings > Quit Folio."""
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        self.srv=folio.create(Path(temp.name));self.s=self.srv.store
        threading.Thread(target=self.srv.serve_forever,daemon=True).start()
        self.addCleanup(self.srv.server_close);self.addCleanup(self.srv.shutdown)
        self.i=self.s.register(account(),'demo')
        self.entered=threading.Event();self.allowed=threading.Event();self.addCleanup(self.allowed.set)
    def quit(self,**more):
        c=http.client.HTTPConnection(self.srv.addr,timeout=30)
        c.request('POST','/api',json.dumps(dict(more,opName='quit')),{'Content-Type':'application/json','Origin':'http://'+self.srv.addr,'X-Folio':self.srv.key})
        r=json.loads(c.getresponse().read());c.close();return r
    def run_sync(self,name,fake,owner=engine):
        p=patch.object(owner,name,fake);p.start();self.addCleanup(p.stop)
        engine.start_sync(self.s,[self.i]);self.assertTrue(self.entered.wait(5))
    def test_a_slow_download_does_not_hold_folio_open(self):
        def stuck(*a):self.entered.set();self.allowed.wait(30)
        self.run_sync('sync_batch',stuck)
        start=time.monotonic();self.assertEqual(self.quit(),{'result':True})
        self.assertLess(time.monotonic()-start,8);self.assertTrue(self.srv.stop.wait(2))
        job=self.s.progress.snapshot()['job'];engine.start_sync(self.s,[self.i])
        self.assertEqual(self.s.progress.snapshot()['job'],job);self.assertFalse(self.s.sync_queue)
    def test_a_change_to_the_server_finishes_first(self):
        def busy(s,cl,a):self.entered.set();self.allowed.wait(30)
        def batch(store,ids):engine.flush_current(store,None,store.account(ids[0]))
        p=patch.object(mail_sync,'flush',busy);p.start();self.addCleanup(p.stop)
        self.run_sync('sync_batch',batch)
        answer=[];t=threading.Thread(target=lambda:answer.append(self.quit()));t.start()
        t.join(6.5);self.assertTrue(t.is_alive());self.assertFalse(self.srv.stop.is_set())
        self.allowed.set();t.join(5);self.assertEqual(answer,[{'result':True}]);self.assertTrue(self.srv.stop.wait(2))
        self.assertFalse(self.s.progress.snapshot()['running'])
    def test_a_failed_update_leaves_folio_usable(self):
        def quick(store,ids):
            self.entered.set()
            while not store.progress.halt.wait(.05):pass
        self.run_sync('sync_batch',quick)
        self.assertIn('Prepare the update again',self.quit(update=True)['error']);self.assertFalse(self.srv.stop.is_set())
        self.assertEqual(self.s.progress.snapshot()['phase'],'partial')
        with patch.object(engine,'sync_batch',lambda *a:None):self.assertTrue(engine.start_sync(self.s,[self.i])['job'])
