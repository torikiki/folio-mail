import sys,tempfile,unittest,sqlite3
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import time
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
 def test_backup_folder(self):
    root=Path(self.tmp.name)/'drive';root.mkdir()
    chosen=root/'Folio copies'
    save=lambda folder,keep=2,s=self.s:folio.dispatch(s,'backups',dict(folder=str(folder),keep=keep))
    def settle():
        # Choosing a folder starts a copy in the background.
        for _ in range(500):
            if recovery.copies(recovery.location(self.s)) and not self.s.backup_lock.locked():return
            time.sleep(.01)
        self.fail('No backup')
    recovery.backup(self.s)
    old=recovery.location(self.s)
    for bad in ('relative/folder',str(root/'missing'/'deep'),'a\0b'):
        with self.assertRaises(engine.Problem):save(bad)
    for keep in (0,3,True,'2'):
        with self.assertRaises(engine.Problem):save(chosen,keep)
    self.assertEqual(recovery.location(self.s),old)
    save('"'+str(chosen)+'"');settle()
    info=recovery.info(self.s)
    self.assertEqual((info['directory'],info['error'],len(info['copies'])),(str(chosen),'',1))
    self.assertEqual((info['previous']['directory'],info['previous']['count']),(str(old),1))
    self.assertEqual(len(list(old.glob('*.db'))),1)
    # The rotation removes only the oldest daily copies.
    def daily(keep):
        save(chosen,keep)
        for f in chosen.glob('*'+time.strftime('%Y%m%d')+'-auto.db'):f.unlink()
        recovery.backup(self.s)
        return sorted(f.name for f in chosen.glob('*.db') if f.name[:9]=='Folio-200')
    for d in range(1,10):(chosen/f'Folio-2000010{d}-auto.db').write_bytes(b'')
    (chosen/'Folio-20000101-manual-101010.db').write_bytes(b'')
    self.assertEqual(daily(7),['Folio-20000101-manual-101010.db']+[f'Folio-2000010{d}-auto.db' for d in range(4,10)])
    self.assertEqual(daily(1),['Folio-20000101-manual-101010.db'])
    # Another profile must not rotate these copies away.
    other=engine.Store(Path(self.tmp.name)/'other.db')
    with self.assertRaises(engine.Problem):save(chosen,s=other)
    # A disconnected drive gives a warning. Folio never recreates the folder or falls back silently.
    chosen.rename(root/'unplugged')
    recovery.backup(self.s)
    self.assertFalse(chosen.exists())
    self.assertIn('not available',recovery.info(self.s)['error'])
    with self.assertRaises(engine.Problem):recovery.backup(self.s,True)
    chosen.mkdir()
    self.assertIn('not available',recovery.info(self.s)['error'])
    chosen.rmdir();(root/'unplugged').rename(chosen)
    recovery.backup(self.s,True)
    self.assertEqual(recovery.info(self.s)['error'],'')
    save('');settle()
    self.assertEqual(recovery.location(self.s),old)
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
