"""Offline concurrency regression cases for the Windows preview."""
from test_update import account, engine, Store, patch, tempfile, Path, unittest, threading, time
from contextlib import nullcontext
import mail_sync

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
