"""Follow-up signals in the incremental UI feed. Never connect to a real mailbox."""
import sys
import tempfile
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import engine, fast

class Signals(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store=engine.Store(Path(tmp.name)/'synthetic.db')

    def test_preview_and_local_choice(self):
        msg=b'From: me@example.test\r\nSubject: Test\r\n\r\n'+b'a'*410+b'\nPlease confirm.\nOn Thursday Ada wrote:\nCan you read this?'+b'b'*2400
        i=self.store.ingest(msg)
        state=fast.state(self.store,{})
        row=state['messages'][0]
        self.assertEqual(len(row['body']),320)
        self.assertNotIn('followTail',row)
        self.assertIn('Can you',self.store.detail(i)['body'])
        self.assertFalse(self.store.update(i,{'trackReply':True}))
        changes=fast.state(self.store,{'instance':state['instance'],'cursor':state['cursor']})
        self.assertTrue(changes['messages'][0]['trackReply'])
        self.assertEqual(changes['pending'],0)

    def test_auto_submitted(self):
        for value,expected in [('no',False),('auto-replied',True),('auto-generated; owner=x',True)]:
            data,_=engine.parse(('From: client@example.test\r\nAuto-Submitted: '+value+'\r\n\r\nPlease check.').encode())
            self.assertEqual(data['automated'],expected)

    def test_read_only_model_review(self):
        from unittest.mock import patch
        import review,json
        i=self.store.ingest(b'To: me@example.test\r\nFrom: a@example.test\r\nSubject: Order\r\n\r\nMi confermi la data?')
        self.store.set('settings',{'model':'qwen3.5:9b'})
        before=self.store.snapshot()
        answer=dict(status='open',reason='Direct request',quote='Mi confermi la data?')
        with patch.object(review,'post',side_effect=[{'model_info':{'general.architecture':'qwen'}},
                {'message':{'content':json.dumps(answer)}}]) as http:
            self.assertEqual(review.review(self.store,{'id':i,'ids':[i]}),answer)
            request=http.call_args.args[1]
            self.assertFalse(request['stream'])
            self.assertFalse(request['think'])
            self.assertNotIn('files',request['messages'][1]['content'])
        self.assertEqual(self.store.snapshot(),before)
        with patch.object(review,'post',return_value={'remote_host':'example.test'}) as http:
            with self.assertRaises(engine.Problem):review.review(self.store,{'id':i,'ids':[i]})
            self.assertEqual(http.call_count,1)
        self.store.set('settings',{'model':'qwen:cloud'})
        with patch.object(review,'post') as http:
            with self.assertRaises(engine.Problem):review.review(self.store,{'id':i,'ids':[i]})
            http.assert_not_called()

    def test_reject_bad_evidence_and_unexpected_actions(self):
        import review,json
        target={'text':'Please check.','subject':'Test'}
        for data in [{'status':'send','reason':'Act now','quote':'Please check.'},
                     {'status':'open','reason':'Urgent','quote':'Not found'}]:
            with self.assertRaises(engine.Problem):
                review.validate({'message':{'content':json.dumps(data)}},target,[target])
        self.assertIsNone(review.validate({'message':{'content':'{"status":"none","quote":"","reason":""}'}},target,[target]))

    def test_account_boundary(self):
        import review
        from unittest.mock import patch
        self.store.set('settings',{'model':'qwen3.5:9b'})
        a=self.store.ingest(b'Subject: One\r\n\r\nTest')
        other=self.store.register({'name':'B','address':'b@example.test','kind':'local'},'')
        m,files=engine.parse(b'Subject: Two\r\n\r\nTest')
        b=self.store.put(other,'local','1','b',dict(m,folder='Inbox'),files)
        with patch.object(review,'post') as http:
            with self.assertRaises(engine.Problem):review.review(self.store,{'id':a,'ids':[a,b]})
            http.assert_not_called()
