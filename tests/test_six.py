from test_update import account,Store,Problem,folio,engine,Path,tempfile,unittest
from unittest.mock import patch
from contextlib import contextmanager
class Folders(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.s=Store(Path(tmp.name)/'test.db')
        self.i=self.s.register(account(),'example')
        self.names=['INBOX','Sent','Work','Work.Old','Full']
        @contextmanager
        def server(*args):yield self
        f=patch.object(engine,'imap',server)
        f.start()
        self.addCleanup(f.stop)
    def list(self):
        return 'OK',[('() "." "'+n+'"').encode() for n in self.names]
    def create(self,name):
        self.names.append(name.strip('"'))
        return 'OK',[]
    def status(self,name,attrs):
        return 'OK',[b'"Full" (MESSAGES 12)' if name=='"Full"' else b'folder (MESSAGES 0)']
    def delete(self,name):
        self.names.remove(name.strip('"'))
        return 'OK',[]
    def edit(self,op,target,**params):
        return folio.dispatch(self.s,'folders',dict(account=self.i,action=op,target=target,**params))
    def test_create_and_remove(self):
        name=self.edit('create','Work',name='Caffè & tè')
        self.assertEqual(engine.displaybox(name),'Work.Caffè & tè')
        self.assertIn(name,self.s.account(self.i)['selected'])
        self.edit('delete',name,confirm=name)
        self.assertNotIn(name,self.names)
        self.assertNotIn(name,self.s.account(self.i)['selected'])
    def test_guards(self):
        for name in ['INBOX','Work','Sent','Full']:
            with self.assertRaises(Problem):self.edit('delete',name,confirm=name)
            self.assertIn(name,self.names)
        with self.assertRaises(Problem):self.edit('delete','Work.Old')
        with self.assertRaises(Problem):self.edit('create','Work',name='Bad.Sub')
        with self.assertRaises(Problem):self.edit('create','',name='Work')
        self.s.progress.begin([self.i])
        with self.assertRaises(Problem):self.edit('delete','Work.Old',confirm='Work.Old')
if __name__=='__main__':unittest.main(verbosity=2)
