import tempfile,unittest,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import folio,engine

class Selection(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store=engine.Store(Path(tmp.name)/'test.db')
        self.ids=[self.store.ingest(f'From: office@example.com\r\nSubject: msg {i}\r\n\r\nHello'.encode()) for i in range(4)]
    def test_only_selected_and_preserve_flags(self):
        self.store.update(self.ids[2],{'flag':True})
        folio.dispatch(self.store,'patchMany',dict(ids=self.ids[1:3],values={'folder':'Archive','label':'Test','unread':False}))
        items={m['id']:m for m in self.store.snapshot(compact=True)['messages']}
        self.assertTrue(items[self.ids[2]]['flag'])
        self.assertEqual([items[i]['folder'] for i in self.ids],['Inbox','Archive','Archive','Inbox'])
        self.assertEqual([items[i]['unread'] for i in self.ids],[True,False,False,True])
    def test_atomic(self):
        for ids in [self.ids+[999999],[],[True],[None]]:
            with self.assertRaises(engine.Problem):
                self.store.update_many(ids,{'folder':'Trash'})
        self.assertTrue(all(x['folder']=='Inbox' for x in self.store.snapshot()['messages']))
