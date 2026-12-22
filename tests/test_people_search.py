"""Synthetic contact search fixtures. No live mailbox or model required."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import askmail
import folio
from engine import parse
from test_update import account


class ContactSearch(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store=folio.Store(Path(tmp.name)/'synthetic.db')
        self.store.set('settings',{'model':'qwen-test'})
        self.question='search for an Ada with an example email address'
        self.address='blue@example.nl'
        self.sender='Ada Vale <blue@example.nl>'

    def add(self, sender='Sam <sam@home.test>', to='user@home.test', cc='', **kwargs):
        raw=f'From: {sender}\r\nTo: {to}\r\nCc: {cc}\r\nSubject: Update\r\n\r\nAda at Example'.encode()
        message,parts=parse(raw)
        message.update(folder='Inbox',unread=True)
        message.update(kwargs)
        return self.store.put(1,'local','eml',self.next_id(),message,parts)

    def next_id(self):
        self.counter=getattr(self,'counter',0)+1
        return str(self.counter)

    def search(self,q=None,account_id=0):
        return folio.dispatch(self.store,'askSearch',dict(question=q or self.question,account=account_id))

    def test_same_identity_and_cached_alias(self):
        with patch.object(askmail,'ollama') as local:
            a=self.add(self.sender)
            b=self.add(to=self.address,folder='Sent')
            c=self.add(cc='Alex <abc@home.test>, "Vale, Ada" <blue@example.nl>',partial=4000)
            self.add('Jo <green@example.nl>',to='Ada <ada@another.test>')
            self.add('Adaline <other@example.nl>')
            self.add('Ada <ada@notexample.test>')
            self.add('Ada <ada@example-shop.test>')
            for q in (self.question, 'trova Ada di Example', 'Cerca Ada con un indirizzo email Example',
                      'Ada at example.nl','Ada @example.nl','Ada from example','blue@example.nl'):
                result=self.search(q)
                self.assertEqual({m['id'] for m in result['hits']},{a,b,c},q)
                self.assertEqual(len(result['contacts']),1)
                self.assertTrue(next(m['headerOnly'] for m in result['hits'] if m['id']==c))
                self.assertEqual({p['role'] for m in result['hits'] for p in m['people']},{'From','To','Cc'})
            self.assertEqual([x['id'] for x in self.search('from Ada at example')['hits']],[a])
            self.assertEqual(len(self.search('unread Ada at example')['hits']),3)
            local.assert_not_called()

    def test_refresh_and_scope(self):
        self.assertFalse(self.search()['hits'])
        i=self.add(self.sender)
        self.assertEqual(self.search()['hits'][0]['id'],i)
        other=self.store.register(account(),'fake')
        self.assertFalse(self.search(account_id=other)['contacts'])
        self.store.update(i,dict(folder='Trash'))
        self.assertFalse(self.search()['hits'])
        self.store.update(i,dict(folder='Archive'))
        self.assertTrue(self.search()['hits'])
        self.store=folio.Store(self.store.path)
        self.assertTrue(self.search()['hits'])
        with self.store.db() as c:
            c.execute('delete from message where id=?',(i,))
            self.assertEqual(c.execute('select count(*) from people_ref').fetchone()[0],0)
        self.assertFalse(self.search()['hits'])

    def test_update_and_exclusions(self):
        self.add(self.sender,folder='Trash')
        self.add(self.sender,folder='Drafts')
        i=self.add(self.sender)
        self.assertEqual(len(self.search()['hits']),1)
        self.store.put(1,'local','eml','3',dict(name='New',address='a@test.test',folder='Inbox',
            stamp=10,title='Changed',body='',files=[]),[])
        self.assertFalse(self.search()['hits'])
        self.assertEqual(self.search('a@test.test')['hits'][0]['id'],i)

    def test_interpretation_is_grounded(self):
        self.add(self.sender)
        q='Which contact at the company Example goes by Ada?'
        with patch.object(askmail,'ollama',return_value='{"intent":"contact","name":"Ada","domain":"Example"}') as model:
            r=self.search(q)
            self.assertEqual(r['contacts'][0]['address'],self.address)
            self.assertEqual(model.call_args.args[0]['text'],q)
        with patch.object(askmail,'ollama',return_value='{"intent":"contact","address":"blue@example.nl"}'):
            self.assertNotIn('contact',self.search(q))
        with patch.object(askmail,'ollama',side_effect=folio.Problem('No model')):
            self.assertNotIn('contact',self.search(q))

    def test_does_not_replace_topic_queries(self):
        for q in ('Unread invoices from Marco last month','Who asked for samples?', 'Emails with attachments',
                  'Messaggi con allegati', 'PDF di ieri', 'Who last asked me to place an order?'):
            self.assertNotIn('contact',self.search(q))


if __name__=='__main__':
    unittest.main()
