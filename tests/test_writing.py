"""Summaries, reply drafts and polishing. Synthetic mail and a simulated model only."""
import json,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import folio,services,writing
from engine import Store,Problem

class Writing(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.s=Store(Path(tmp.name)/'mail.db')
        self.s.set('settings',dict(model='qwen3.5:9b'))
        self.acct=self.s.register(dict(address='me@example.test',host='imap.example.test',name='Sam Verdi'),'fake')
        self.n=0
        p=patch.object(services,'HTTPConnection');self.conn=p.start();self.addCleanup(p.stop)
        self.answer('Va bene.')
    def answer(self,text,reason='stop'):
        r=self.conn.return_value.getresponse.return_value
        r.status=200;r.read.return_value=json.dumps(dict(message=dict(content=text),done_reason=reason)).encode()
    def add(self,body,address='ada@example.test',title='Order',folder='Inbox',**extra):
        self.n+=1
        m=dict(title=title,address=address,name=address.split('@')[0].title(),recipients='me@example.test',cc='',body=body,mid=f'<{self.n}@example.test>',refs=[],files=[],folder=folder,stamp=1797900000+self.n*3600,**extra)
        with self.s.db() as c:
            return c.execute('insert into message(acct,box,validity,uid,data,stamp) values(?,?,?,?,?,?)',(self.acct,'imap:INBOX','1',str(self.n),json.dumps(m),m['stamp'])).lastrowid
    def write(self,task='reply',**p): return folio.dispatch(self.s,'write',dict(task=task,**p))
    def sent(self):
        body=json.loads(self.conn.return_value.request.call_args.args[2])
        system,user=(m['content'] for m in body['messages'])
        return system,user,body['options']
    def test_reply_knows_the_conversation(self):
        a=self.add('Could you send 40 jars please? We need them for the shop.')
        b=self.add('Ciao Ada, te li mando.\n\nIl 3 dicembre Ada ha scritto:\nCould you send 40 jars',address='me@example.test',folder='Sent')
        c=self.add('Ciao Sam, grazie. Per quando sono pronti? Ti chiedo anche il prezzo.\n> Ciao Ada, te li mando.')
        self.assertEqual(self.write(ids=[c,b,a],note='Yes, but only from Tuesday'),dict(text='Va bene.',cut=False))
        system,user,options=self.sent()
        mail=json.loads(user)['messages']
        self.assertEqual([m['mine'] for m in mail],[False,True,False])
        self.assertEqual(mail[-1]['sender'],'Ada <ada@example.test>')
        self.assertRegex(mail[-1]['date'],r'^\w+day 20\d\d-')
        self.assertNotIn('te li mando',mail[-1]['text']);self.assertNotIn('40 jars',mail[1]['text'])
        self.assertIn('Io sono Sam Verdi <me@example.test>',system)
        self.assertIn('Scrivi in italiano',system)
        # Instructions are mine. They never travel with the untrusted mail.
        self.assertIn('Yes, but only from Tuesday',system);self.assertNotIn('but only from',user)
        self.assertIn('Termina con il mio nome, Sam Verdi.',system)
        self.assertEqual(options['num_ctx'],8192)
        # Names in the mail are written by others, so they stay out of the instructions too.
        self.assertEqual([m.get('reply_to_this') for m in mail],[None,None,True]);self.assertNotIn('Ada',system)
    def test_signature_and_follow_up(self):
        with self.s.db() as c:c.execute("update account set data=json_set(data,'$.signature','Sam') where id=?",(self.acct,))
        i=self.add('Did you see my quote? Thanks',address='me@example.test',folder='Sent')
        self.write(ids=[i])
        system=self.sent()[0]
        self.assertIn('follow-up',system);self.assertIn('adds my signature',system);self.assertNotIn('my notes on',system)
    def test_english_reply(self):
        i=self.add('Hi Sam, can you send the contract to me by Friday? Thanks')
        self.write(ids=[i],note='ok {soon}')
        system=self.sent()[0]
        self.assertIn('Write in English',system);self.assertIn('I am Sam Verdi',system);self.assertTrue(system.endswith('ok {soon}'))
    def test_long_conversation(self):
        ids=[self.add(f'Part {n} '+'word '*1500) for n in range(14)][::-1]
        self.assertTrue(self.write('summary',ids=ids)['cut'])
        system,user,options=self.sent()
        mail=json.loads(user)['messages']
        self.assertTrue(mail[-1]['text'].startswith('Part 13'),'the newest message always comes first')
        self.assertLess(sum(len(m['text']) for m in mail),writing.LIMIT+100)
        # The request and its answer fit even when a token is as short as in dense Italian text.
        self.assertLess((len(system)+len(user))/2.8+options['num_predict'],options['num_ctx'])
    def test_unfinished_answers(self):
        i=self.add('Hello, can you confirm the order?')
        self.answer('Half a sen','length')
        with self.assertRaisesRegex(Problem,'did not finish'):self.write(ids=[i])
        with self.assertRaisesRegex(Problem,'Nothing was changed'):self.write('polish',text='My draft')
        self.assertEqual(self.write('summary',ids=[i])['text'],'Half a sen …')
    def test_polish_limits(self):
        self.write('polish',text='x'*writing.DRAFT)
        system,user,options=self.sent()
        self.assertEqual(len(user),writing.DRAFT);self.assertGreaterEqual(options['num_predict'],6000);self.assertEqual(options['num_ctx'],16384)
        with self.assertRaisesRegex(Problem,'too long'):self.write('polish',text='x'*(writing.DRAFT+1))
        with self.assertRaises(Problem):self.write('polish',text='  ')
    def test_boundaries(self):
        i=self.add('Hello')
        trash=self.add('Secret old text',folder='Trash');other=self.s.ingest(b'From: x@example.test\r\nSubject: Other\r\n\r\nOther account')
        self.write(ids=[i,trash,other])
        self.assertEqual(len(json.loads(self.sent()[1])['messages']),1)
        partial=self.add('Header',partial=99)
        with self.assertRaisesRegex(Problem,'Download'):self.write(ids=[partial])
        for ids in (None,[],['1'],[True],[0],list(range(1,60))):
            with self.assertRaises(Problem):self.write(ids=ids)
        with self.assertRaises(Problem):self.write(ids=[i],note='x'*2001)
        self.s.set('settings',dict(model='big:cloud'))
        with self.assertRaises(Problem):self.write(ids=[i])
        self.conn.return_value.request.side_effect=TimeoutError
        self.s.set('settings',dict(model='qwen3.5:9b'))
        with self.assertRaisesRegex(Problem,'five minutes'):self.write(ids=[i])
    def test_quotes(self):
        self.assertEqual(writing.unquoted('On 3 Dec Ada wrote:\n> Can you come?\n\nYes, I can.\n> And Bob?\nNo.'),'Yes, I can.\nNo.')
        self.assertEqual(writing.unquoted('Fine.\n\nFrom: Ada\nSent: Monday\nOld text'),'Fine.')
        self.assertEqual(writing.unquoted('> only a quote'),'> only a quote')
    def test_language(self):
        self.assertEqual(writing.language('Buongiorno, le confermo che la merce è pronta per il ritiro.'),'Italian')
        self.assertEqual(writing.language('Hi, the goods are ready and you can collect them.'),'English')
        self.assertEqual(writing.language('OK','Grazie, ci sentiamo per la consegna'),'Italian')
        self.assertEqual(writing.language('Guten Tag, die Ware ist bereit und kann abgeholt werden.'),'')
    def test_clean(self):
        self.assertEqual(writing.clean('Subject: Re: Order\n\nHi Ada'),'Hi Ada')
        self.assertEqual(writing.clean('```\nHi Ada\n```'),'Hi Ada')
        self.assertEqual(writing.clean('*   **Who:** Ada\n- 3 * 4 ** 2\n2 - 1'),'• Who: Ada\n• 3 * 4 ** 2\n2 - 1')
if __name__=='__main__':unittest.main()
