from test_update import tempfile,Path,unittest,patch,Store,account,folio
import askmail,json
class MailQuestions(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.s=Store(Path(tmp.name)/'t.db')
        self.p={'question':'Who last mentioned about making an order?','account':1}
        self.s.set('settings',{'model':'qwen3.5:9b'})
    def add(self,n,text,subject='Work',extra=''):
        return self.s.ingest(f'From: Person{n} <p{n}@example.org>\r\nDate: {n} Dec 2026 10:00:00 +0100\r\nSubject: {subject}\r\nMessage-ID: <{n}@example.org>\r\n{extra}\r\n{text}'.encode())
    def search(self,**params):
        return folio.dispatch(self.s,'askSearch',{**self.p,**params})
    def test_orders(self):
        self.add(1,'Please place an order for 10 jars.')
        self.add(2,'Mi ordini i flaconi?')
        self.add(3,'Puoi fare un ordine di 80 vasetti?',subject='Fornitore')
        self.add(4,'Grazie!\nIl 3 dicembre Mario ha scritto:\nPuoi fare un ordine di 80 vasetti?',extra='In-Reply-To: <3@example.org>\r\n')
        self.add(5,'Your order has shipped.')
        self.add(6,'Non ordinare altri pezzi.')
        self.add(7,'Please confirm order #123.')
        self.add(8,'Could you order these?',extra='List-ID: ads\r\n')
        for q in (self.p['question'],'Chi mi ha chiesto di fare un ordine?'):
            result=self.search(question=q)
            self.assertEqual([m['id'] for m in result['hits'] if m['likely']],[3,2,1])
            self.assertEqual(next(m for m in result['hits'] if m['id']==3)['related'],[4])
            self.assertFalse(any(m['id']==4 for m in result['hits']))
    def test_late_and_archived(self):
        i=self.add(1,'x'*2900+'. Please order 42 items.')
        self.s.update(i,dict(folder='Archive'))
        self.assertIn('42 items',self.search()['hits'][0]['excerpt'])
        self.s.update(i,dict(folder='Trash'))
        self.assertEqual(self.search()['hits'],[])
    def test_scope_and_expansion(self):
        self.add(1,'Possiamo rifare il packaging?')
        accountid=self.s.register(account(),'fake')
        self.assertFalse(self.search(account=accountid)['hits'])
        with patch.object(askmail,'ollama',return_value='["packaging"]'):
            self.assertTrue(self.search(question='who mentioned a redesign',expand=True)['hits'])
    def test_prompt(self):
        self.add(1,'Puoi ordinare 70 pezzi?')
        self.add(2,'Ho fatto.',extra='In-Reply-To: <1@example.org>\r\n')
        with patch.object(askmail,'ollama',return_value='[1] 70') as mock:
            x=self.search()['hits'][0]
            self.assertEqual(folio.dispatch(self.s,'askSummary',dict(**self.p,ids=[1],excerpts=[x['excerpt']],related={'1':x['related']})),'[1] 70')
            self.assertIn('Ho fatto.',mock.call_args.args[0]['text'])
if __name__=='__main__':unittest.main(verbosity=2)
