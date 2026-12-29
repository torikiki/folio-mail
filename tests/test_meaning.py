"""Search by meaning. Synthetic mail and a simulated embedding model only."""
import json,sqlite3,sys,tempfile,time,unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import askmail,folio,meaning,recovery
from engine import Store,Problem,cache_preview

TOPICS=[('ritardo','later','delay'),('malato','febbre','sick'),('sconto','discount','ten percent'),('vetro','glass')]
class Meaning(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.s=Store(Path(tmp.name)/'mail.db')
        self.s.set('settings',dict(meaning=True));self.s.ai_used=-99
        self.asked=[];self.broken=None;self.n=0
        def request(path,p,timeout=120):
            if self.broken:raise Problem(self.broken)
            self.asked+=p['input']
            return dict(embeddings=[[.1]*32+[float(any(w in t.lower() for w in g)) for g in TOPICS for _ in range(32)] for t in p['input']])
        p=patch.object(meaning,'request',request);p.start();self.addCleanup(p.stop)
        self.worker=meaning.Worker(self.s)
    def add(self,body,subject='Work',name='Ada',extra=''):
        self.n+=1
        return self.s.ingest(f'From: {name} <{name.lower()}@example.test>\r\nDate: {self.n} Dec 2026 10:00:00 +0100\r\nSubject: {subject}\r\nMessage-ID: <{self.n}@example.test>\r\n{extra}\r\n{body}'.encode())
    def run_worker(self):
        self.s.ai_used=-99  # A search pauses the worker for a moment.
        while self.worker.step():pass
    def search(self,q,**p): return folio.dispatch(self.s,'askSearch',dict(question=q,near=True,**p))
    def index(self):
        # Windows cannot remove a file that is still open.
        with closing(sqlite3.connect(Path(self.s.path).parent/'search.db')) as c:return dict(c.execute('select id,count(*) from passage group by id'))
    def test_finds_other_words(self):
        late=self.add('Il corriere arriva con dieci giorni di ritardo');self.add('Domani sono a casa, ho la febbre')
        self.add('Ordine confermato')
        self.run_worker();self.assertEqual(self.s.meaning['state'],'idle');self.assertEqual(self.s.meaning['done'],3)
        r=self.search('who said the goods come later?')
        self.assertEqual(r['hits'],[]);self.assertEqual(r['near'][0]['id'],late);self.assertIn('ritardo',r['near'][0]['excerpt'])
        self.assertEqual(json.loads(json.dumps(r))['near_error'],'')
        # Filters still apply, and an exact word outranks a similar meaning.
        self.assertNotIn(late,[x['id'] for x in self.search('later yesterday')['near']])
        self.assertEqual(self.search('confermato')['near'][0]['title'],'Work')
        self.assertIn('Ordine confermato',self.search('confermato')['near'][0]['excerpt'])
    def test_only_new_text_is_read(self):
        i=self.add('Sconto del dieci');self.add('Hello');self.run_worker();self.asked.clear()
        self.s.update(i,dict(label='Orders'));self.run_worker();self.assertEqual(self.asked,[])
        self.s.update(i,dict(folder='Trash'));self.run_worker()
        self.assertNotIn(i,[x['id'] for x in self.search('discount')['near']])
        with self.s.db() as c:
            m=dict(json.loads(self.s.row(i)['data']),body='Ora in vetro')
            c.execute('update message set data=? where id=?',(json.dumps(m),i));cache_preview(c,i,m)
        self.s.update(i,dict(folder='Inbox'));self.asked.clear();self.run_worker();self.assertEqual(len(self.asked),1)
        self.assertEqual(self.search('glass')['near'][0]['id'],i)
        with self.s.db() as c:c.execute('delete from message where id=?',(i,))
        self.run_worker();self.assertNotIn(i,self.index());self.assertNotIn(i,[x['id'] for x in self.search('glass')['near']])
        # A restart keeps the index.
        self.asked.clear();self.worker=meaning.Worker(self.s);self.run_worker();self.assertEqual(self.asked,[])
    def test_long_and_bulk_mail(self):
        long=self.add('parola '*300+'ora parliamo di vetro riciclato '+'parola '*300)
        bulk=self.add('news '*2000,extra='List-ID: ads\r\n')
        self.run_worker();n=self.index();self.assertGreater(n[long],4);self.assertEqual(n[bulk],1)
        hit=self.search('glass')['near'][0];self.assertEqual(hit['id'],long);self.assertIn('vetro',hit['excerpt'])
        self.assertTrue(all(len(x)<=1200 for x in self.asked))
    def test_quoted_mail_is_not_repeated(self):
        a=self.add('Facciamo uno sconto?');b=self.add('Va bene.\nIl 3 dicembre Ada ha scritto:\nFacciamo uno sconto?')
        self.run_worker();near=self.search('discount')['near']
        self.assertEqual(near[0]['id'],a);self.assertGreater(near[0]['score'],next(x['score'] for x in near if x['id']==b)+.3)
    def test_off_and_errors(self):
        i=self.add('Consegna in ritardo');self.s.set('settings',{});self.assertFalse(self.worker.step());self.assertEqual(self.asked,[])
        self.assertEqual(self.search('later')['near'],[]);self.assertEqual(self.asked,[])
        self.s.set('settings',dict(meaning=True));self.broken='Cannot reach local Ollama';self.s.ai_used=-99
        self.assertFalse(self.worker.step());self.assertEqual(self.s.meaning['state'],'error')
        r=self.search('ritardo');self.assertEqual([x['id'] for x in r['hits']],[i]);self.assertIn('Ollama',r['near_error'])
        # The worker waits after a failure, and a retry from Settings starts it at once.
        self.broken=None;self.s.ai_used=-99;self.assertFalse(self.worker.step());self.assertEqual(self.index(),{})
        folio.dispatch(self.s,'meaning',dict(retry=True));self.run_worker();self.assertEqual(self.index(),{i:1})
    def test_waits_for_sync_and_ai(self):
        self.add('Hello');self.s.ai_active=1;self.assertFalse(self.worker.step());self.assertEqual(self.asked,[])
        self.s.ai_active=0;self.s.ai_used=time.monotonic();self.assertFalse(self.worker.step());self.assertEqual(self.asked,[])
    def test_restore_starts_a_new_index(self):
        self.add('Consegna in ritardo');self.run_worker();recovery.backup(self.s,True)
        path=max(recovery.location(self.s).glob('*.db'))
        self.assertNotIn(b'search',path.name.encode())
        # Put the backup in place. The next message gets the ID of another one that the index knows.
        old=self.add('Ho la febbre');self.run_worker();self.assertIn(old,self.index())
        for f in Path(self.s.path).parent.glob('mail.db*'):f.unlink()
        Path(self.s.path).write_bytes(path.read_bytes())
        self.s=Store(self.s.path);self.s.ai_used=-99;self.worker=meaning.Worker(self.s)
        self.assertEqual(self.add('Bottiglie in vetro'),old);self.run_worker()
        self.assertEqual(self.search('glass')['near'][0]['id'],old)
        sick=next((x for x in self.search('sick')['near'] if x['id']==old),None);self.assertLess(sick['score'],.5)
    def test_other_language(self):
        ids=[self.add(f'Voglio uno sconto {n}') for n in range(30)];glass=self.add('Glass, please');self.run_worker()
        self.s.set('settings',dict(meaning=True,model='qwen3.5:9b'))
        q='chi vuole sconto o altro'
        self.assertNotIn(glass,[x['id'] for x in self.search(q)['near']])
        with patch('services.chat',return_value=('who wants glass',False)) as m:
            near=self.search(q,translate=True)['near'];self.assertIn(glass,[x['id'] for x in near[:2]])
            self.assertIn(near[0]['id'],[glass,*ids])
            self.search(q,translate=True);self.assertEqual(m.call_count,1)
            self.search('sconto',translate=True);self.assertEqual(m.call_count,1)  # A single word stays as it is.
        with patch('services.chat',side_effect=Problem('No model')):
            r=self.search('chi vuole un altro sconto',translate=True);self.assertTrue(r['near']);self.assertEqual(r['near_error'],'')
    def test_answers_name_the_real_sender(self):
        a=self.add('Consegna in ritardo di dieci giorni. Ci scusiamo.',name='Lucia',subject='Merce');b=self.add('Tutto bene',name='Mark')
        self.s.set('settings',dict(meaning=True,model='qwen3.5:9b'))
        p=dict(question='who is late',ids=[b,a],excerpts=['Tutto bene','Consegna in ritardo di dieci giorni. Ci scusiamo.'],related={},near=True)
        def ask(*matches,raw=None):
            with patch.object(askmail,'chat',return_value=(raw or json.dumps(dict(matches=[dict(number=n,quote=q) for n,q in matches])),False)) as m:
                r=folio.dispatch(self.s,'askSummary',p);self.sent=m.call_args.args;return r
        r=ask((2,'consegna in  ritardo di dieci giorni'))
        self.assertIn('[2] Lucia <lucia@example.test> · 1 Dec 2026',r);self.assertIn('“consegna in ritardo di dieci giorni”',r);self.assertNotIn('Mark',r)
        # The model never sees or writes names, and an invented quote is not shown.
        self.assertNotIn('lucia@',self.sent[2])
        r=ask((2,'I will never deliver'),(2,'again'),(9,'x'));self.assertNotIn('never',r);self.assertIn('Merce',r);self.assertEqual(r.count('['),1)
        self.assertIn('None of these',ask())
        with self.assertRaisesRegex(Problem,'unusable'):ask(raw='sorry')
        with patch.object(askmail,'ollama',return_value='Ada [1]') as m:
            self.assertEqual(folio.dispatch(self.s,'askSummary',dict(p,near=False)),'Ada [1]');self.assertEqual(m.call_args.args[0]['task'],'evidence')
    def test_download(self):
        lines=[dict(status='pulling',total=600*2**20,completed=300*2**20),dict(status='success')]
        with patch.object(meaning,'HTTPConnection') as conn:
            r=conn.return_value.getresponse.return_value;r.status=200;r.__iter__=lambda x:iter([json.dumps(l).encode() for l in lines])
            folio.dispatch(self.s,'meaning',dict(pull=True))
            for _ in range(100):
                if not self.s.meaning_pull['running']:break
                time.sleep(.01)
            self.assertEqual(self.s.meaning_pull,dict(running=False,percent=100,error=''))
            self.assertEqual(json.loads(conn.return_value.request.call_args.args[2])['model'],'embeddinggemma')
            r.__iter__=lambda x:iter([b'{"error":"no space"}']);folio.dispatch(self.s,'meaning',dict(pull=True))
            for _ in range(100):
                if not self.s.meaning_pull['running']:break
                time.sleep(.01)
            self.assertIn('could not download',self.s.meaning_pull['error'])
if __name__=='__main__':unittest.main()
