import sys,tempfile,unittest,sqlite3
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import folio,engine,recovery
from test_engine import draftdata
class Reliability(unittest.TestCase):
 def setUp(self):
    self.tmp=tempfile.TemporaryDirectory()
    self.addCleanup(self.tmp.cleanup)
    self.s=engine.Store(Path(self.tmp.name)/'mail.db')
    a=self.s.register(dict(address='me@example.test',host='imap.example.test',smtp='smtp.example.test'),'dummy')
    self.p=dict(draftdata(a),revision='one',previous='')
    self.i=engine.draft(self.s,self.p)
 def test_stale(self):
    with self.assertRaises(engine.Problem):engine.draft(self.s,self.p)
    with self.assertRaises(engine.Problem):folio.dispatch(self.s,'discard',self.p)
    engine.draft(self.s,dict(self.p,previous='one',revision='two'))
    with self.assertRaises(engine.Problem):engine.deliver(self.s,self.p)
 def test_backup(self):
    recovery.backup(self.s)
    recovery.backup(self.s)
    recovery.backup(self.s,True)
    self.assertEqual(len(recovery.info(self.s)['copies']),2)
    src=next(recovery.location(self.s).glob('*auto.db'))
    import shutil
    dst=Path(self.tmp.name)/'restored.db'
    shutil.copyfile(src,dst)
    db=engine.Store(dst)
    self.assertEqual(db.attachment(self.i,0),('paper.csv',b'1,2'))
 def test_unknown(self):
    with patch.object(engine,'smtp') as mock:
        client=mock.return_value.__enter__.return_value
        client.sendmail.side_effect=OSError()
        for _ in range(2):
            with self.assertRaises(engine.Problem):engine.deliver(self.s,self.p)
        self.assertEqual(client.sendmail.call_count,1)
        self.assertEqual(recovery.history(self.s)[0]['status'],'Check delivery')
 def test_failure_retry(self):
    with patch.object(engine,'smtp') as mock:
        client=mock.return_value.__enter__.return_value
        client.sendmail.side_effect=[engine.smtplib.SMTPRecipientsRefused({}),{'x@example.test':(550,b'bad')}]
        with self.assertRaises(engine.smtplib.SMTPRecipientsRefused):engine.deliver(self.s,self.p)
        self.assertEqual(recovery.history(self.s)[0]['status'],'Failed')
        engine.deliver(self.s,self.p)
        self.assertEqual(recovery.history(self.s)[0]['status'],'Partly accepted')
