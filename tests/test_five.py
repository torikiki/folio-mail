from pathlib import Path
import tempfile,unittest,sys,time,json,re
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
sys.path.insert(0,str(Path(__file__).resolve().parent))
import engine,services,folio,transfer
from test_update import Simulated,account
from test_engine import draftdata
from xml.etree import ElementTree
class History(Simulated):
    def list(self):return 'OK',[b'() "/" INBOX',b'(\\Sent) "/" Sent',b'() "/" "Fornitori/Etichette"',b'(\\Noselect) "/" Root']
    def uid(self,op,key,*fields):
        if op=='SEARCH':
            if 'INBOX' in self.box:return 'OK',[b' '.join(str(i).encode() for i in range(1,1003))]
            return 'OK',[b'2']
        return super().uid(op,key,*fields)

class Five(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.s=engine.Store(Path(d.name)/'test.db')
    def test_select_all(self):
        sim=History()
        sim.gate.set()
        with patch.object(engine,'imap',sim.connect):
            i=engine.register(self.s,{**account(), 'smtp':'','password':'test-only','limit':'25','allFolders':False})
            engine.sync(self.s,i)
            self.assertEqual(len(self.s.snapshot()['messages']),25)
            engine.register(self.s,{**account(),'id':i,'smtp':'','limit':'0','allFolders':True})
            self.assertEqual(self.s.account(i)['limit'],0)
            self.assertEqual(len(self.s.account(i)['selected']),3)
            self.assertEqual(engine.sync(self.s,i)['added'],979)
            self.assertEqual(len(self.s.snapshot()['messages']),1004)
            self.assertEqual(self.s.progress.snapshot()['headers'],0)
            self.assertEqual(engine.sync(self.s,i)['added'],0)
            self.assertTrue(transfer.export_settings(self.s)['accounts'][0]['allFolders'])
            folders=sim.list()[1]+[b'() "/" "Future"']
            with patch.object(sim,'list',return_value=('OK',folders)):
                self.assertEqual(engine.sync(self.s,i)['added'],1)
                self.assertIn('Future',self.s.account(i)['selected'])
                self.assertEqual(engine.sync(self.s,i)['added'],0)
    def test_existing_profile(self):
        i=self.s.ingest(b'Subject: Saved mail\r\n\r\n'+b'a'*5000)
        self.s.set('settings',{'custom':{'Important':'is:flagged'}})
        before=self.s.snapshot()
        with self.s.db() as c:
            c.execute('drop trigger clear_old_preview')
            c.execute('drop table preview')
        reopened=engine.Store(self.s.path)
        self.assertEqual(before,reopened.snapshot())
        self.assertEqual(len(reopened.detail(i)['body']),5000)
        self.assertEqual(len(reopened.snapshot(True)['messages'][0]['body']),1600)

    def test_partial(self):
        sim=Simulated();sim.gate.set()
        i=self.s.register(account(),'demo')
        with patch.object(engine,'imap',sim.connect):
            engine.sync(self.s,i)
            self.assertEqual(self.s.progress.snapshot()['headers'],1)
            self.s.register({**account(),'limit':0},'demo',idx=i)
            engine.sync(self.s,i)
            self.assertEqual(self.s.progress.snapshot()['added'],1)
            self.assertEqual(self.s.progress.snapshot()['headers'],0)
    def test_logos(self):
        # Six distinct 1x1 PNGs exercise the original multi-image round trip.
        import base64, struct, zlib
        def chunk(name, data):
            return struct.pack('>I',len(data))+name+data+struct.pack('>I',zlib.crc32(name+data))
        def pixel(red):
            header=struct.pack('>IIBBBBB',1,1,8,2,0,0,0)
            raw=b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',header)
            raw+=chunk(b'IDAT',zlib.compress(bytes([0,red,0,0])))+chunk(b'IEND',b'')
            return 'data:image/png;base64,'+base64.b64encode(raw).decode('ascii')
        imgs={n:pixel(n*40) for n in range(6)}
        self.assertEqual(len(imgs),6)
        p=draftdata()
        p['html']=''.join('<img src="'+u+'" width="50">' for u in imgs.values())
        mime,_=engine.build(account(),p,[('check.pdf',b'PDF')])
        self.assertEqual(len([x for x in mime.walk() if x.get_content_type()=='image/png']),6)
        data,files=engine.parse(mime.as_bytes())
        self.assertEqual(files,[('check.pdf',b'PDF')])
        self.assertEqual(set(data['inline'].values()),set(imgs.values()))
        self.assertEqual(data['rich'].count('cid:'),6)
        idx=self.s.ingest(mime.as_bytes())
        state=folio.dispatch(self.s,'state',{})['messages'][0]
        self.assertTrue(state['lazy']);self.assertNotIn('inline',state)
        self.assertEqual(len(self.s.detail(idx)['inline']),6)
    def test_auto(self):
        i=self.s.register(account(),'demo')
        self.assertRaises(engine.Problem,services.trusted_url,'imap.demo.test','https://imap.demo.test/','https://elsewhere.test/')
        root=ElementTree.fromstring
        items=[('https://imap.demo.test/',root('<x xmlns:d="DAV:"><d:current-user-principal><d:href>/max</d:href></d:current-user-principal></x>')),
               ('https://imap.demo.test/max',root('<x xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav"><c:calendar-home-set><d:href>/events/</d:href></c:calendar-home-set></x>')),
               ('https://imap.demo.test/events/',root('<x xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav"><d:response><d:href>/events/main</d:href><d:displayname>Work</d:displayname><d:resourcetype><c:calendar/></d:resourcetype></d:response></x>'))]
        with patch.object(services,'propfind',side_effect=items),patch.object(services,'cal_read',return_value=[dict(title='Meeting')]) as reads:
            req=dict(op='auto',year=2026,month=12)
            r=services.calendar(self.s,req)
            self.assertEqual(r['calendars'][0]['name'],'Work')
            self.assertEqual(r['events'][0]['linked'],i)
            services.calendar(self.s,req)
            self.assertEqual(reads.call_count,1)
            services.calendar(self.s,{**req,'month':11})
            self.assertEqual(reads.call_count,2)
    def test_long_search(self):
        self.s.ingest(b'Subject: Large\r\n\r\n'+b'x'*4000+b'needle')
        self.assertEqual(self.s.body_search(['needle']),{'needle':[1]})
if __name__=='__main__':unittest.main(verbosity=2)
