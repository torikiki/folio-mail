from pathlib import Path
import tempfile,unittest,sys,time,threading,copy
from contextlib import contextmanager
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import folio, engine, transfer
from engine import Store,Problem,dumps,Progress

def account(n=1):
    return dict(name='Work '+str(n),address=f'me{n}@demo.test',user=f'me{n}@demo.test',host='imap.demo.test',port=143,smtp='smtp.demo.test',
                smtpPort=465,signature='<b>Example</b>',limit=100,kind='imap',selected=['INBOX','Sent'],
                boxes=[dict(id='INBOX',name='Inbox',role='Inbox'),dict(id='Sent',name='Sent',role='Sent')])

raw=b'From: test@example.test\r\nSubject: Example\r\n\r\nSample'
class Simulated:
    def __init__(self): self.opened=0;self.gate=threading.Event();self.half=threading.Event();self.n=0
    @contextmanager
    def connect(self,a,pw):
        self.opened+=1
        yield self
    def select(self,name,readonly=False):
        assert readonly
        self.box=name
        return 'OK',[]
    def response(self,key):return key,[b'12']
    def uid(self,op,key,*fields):
        if op=='SEARCH':return 'OK',[b'1 2 3 4' if self.box=='"INBOX"' else b'5']
        if 'SIZE' in fields[0]:
            return 'OK',[('1 (UID '+uid+' FLAGS () RFC822.SIZE '+('3100000' if uid=='2' else '42')+')').encode() for uid in key.split(',')]
        self.n+=1
        if self.n==3:
            self.half.set()
            assert self.gate.wait(5)
        return 'OK',[(f'1 (UID {key} BODY[]'.encode(),raw)]
class Update(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory()
        self.a=Store(Path(self.t.name)/'original.db')
        self.b=Store(Path(self.t.name)/'new.db')
        self.ident=self.a.register(account(),'fake-password')
    def tearDown(self): self.t.cleanup()
    def test_move_settings_between_profiles(self):
        self.a.ingest(raw)
        self.b.ingest(raw)
        self.a.set('cal',{'hello':dict(name='Cal',url='https://cal.demo.test/a/',user='me',secret='fake-calendar-secret'),
                          'token':dict(name='Hidden',url='https://cal.demo.test/a/?token=private',user='me')})
        self.a.set('settings',dict(appearance=dict(size='Extra small',density='Dense',faces=False),layout=dict(nav=193,list=331,mini=True),
                                   model='qwen3:8b',labels={'Work':'#334455'},custom={'Clients':'from:example'},password='other-secret'))
        x=transfer.export_settings(self.a)
        self.assertEqual(x['omittedCalendars'],1)
        for t in ('fake-password','fake-calendar-secret','private','Sample','other-secret','message','fake-secret'):
            self.assertNotIn(t,dumps(x))
        self.assertEqual(transfer.transfer(self.b,x)['added'],1)
        self.assertEqual(len(self.b.accounts()),1)
        s=transfer.transfer(self.b,x,True)
        self.assertEqual(s['added'],1)
        self.assertEqual(s['calendars'],1)
        self.assertEqual(len(self.b.snapshot()['messages']),1)
        self.assertEqual(self.b.get('settings'),dict(x['settings'],smartQuestions=[]))
        self.assertEqual(self.b.accounts()[1]['selected'],['INBOX','Sent'])
        self.assertFalse(self.b.accounts()[1]['unlocked'])
        self.assertEqual(self.b.accounts()[1]['signature'],'<b>Example</b>')
        self.assertEqual(next(iter(self.b.get('cal').values()))['secret'],'')
        self.assertEqual(transfer.transfer(self.b,x,True)['existing'],1)
        self.assertEqual(transfer.transfer(self.a,x,True)['existing'],1)
        self.assertEqual(self.a.password(self.ident),'fake-password')
    def test_import_rejects_bad_file_without_writes(self):
        x=transfer.export_settings(self.a)
        for path,val in [('host','https://foo'),('smtpPort',999),('address','bad')]:
            y=copy.deepcopy(x);y['accounts'][0][path]=val
            with self.assertRaises(Problem):transfer.transfer(self.b,y,True)
        x['settings']['labels']['Bad']='"><img>'
        with self.assertRaises(Problem):transfer.transfer(self.b,x,True)
        self.assertEqual(len(self.b.accounts()),1)
        self.assertIsNone(self.b.get('settings'))
    def test_concurrent_progress_and_cache(self):
        second=self.a.register(account(2),'session')
        sim=Simulated()
        with patch.object(engine,'imap',sim.connect):
            ids=[self.ident,second]
            r=folio.dispatch(self.a,'sync',{'ids':ids})
            try:
                self.assertTrue(sim.half.wait(4))
                p=folio.dispatch(self.a,'progress',{})
                self.assertTrue(p['running'])
                self.assertEqual(p['total'],10)
                self.assertEqual(p['done'],2)
                self.assertEqual(p['scanned'],4)
                self.assertGreater(p['eta'],0)
                self.assertEqual(p['folder'],'Inbox')
                self.assertEqual(engine.start_sync(self.a,ids)['job'],r['job'])
            finally:sim.gate.set()
            # Slow test machines need more than a few seconds for the disk writes.
            until=time.monotonic()+60
            while self.a.progress.snapshot()['running'] and time.monotonic()<until:time.sleep(.02)
            p=self.a.progress.snapshot()
            self.assertEqual(p['phase'],'complete',p)
            self.assertEqual(p['headers'],2)
            self.assertEqual(p['added'],10)
            self.assertEqual(p['bytes'],10*len(raw))
            self.assertEqual(p['eta'],None)
            engine.sync(self.a,self.ident)
            p=self.a.progress.snapshot()
            self.assertEqual(p['total'],0)
            self.assertEqual(p['checked'],5)
            self.assertEqual(sim.n,10)
    def test_estimate_and_stall(self):
        j=Progress()
        with patch.object(engine.time,'monotonic',return_value=10) as clock:
            j.begin([1]);j.step(phase='downloading',total=12)
            j.item(8,100,False,True)
            self.assertIsNone(j.snapshot()['eta'])
            j.item(8,100,False,True)
            self.assertEqual(j.snapshot()['eta'],20)
            clock.return_value=24
            self.assertIsNone(j.snapshot()['eta'])
            j.issue('Offline');j.finish()
            self.assertEqual(j.snapshot()['phase'],'partial')
            self.assertFalse(j.snapshot()['running'])
if __name__=='__main__':unittest.main(verbosity=2)
