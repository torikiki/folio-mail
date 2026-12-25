"""Background suggestions, deadlines and reminders. Synthetic mail and a simulated model only."""
import json,sys,tempfile,threading,time,unittest
from datetime import date,datetime,timedelta
from email import utils
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import assistant,duedates,engine,fast,folio,reminders,review,transfer
from test_desktop import fake_host

META={'model_info':{'general.architecture':'qwen'}}
def reply(status='none',quote='',**extra):
    return {'message':{'content':json.dumps(dict(status=status,reason='Reason' if quote else '',quote=quote,**extra))}}

class Deadlines(unittest.TestCase):
    def test_phrases(self):
        base=date(2026,12,24)  # A Thursday.
        for text,expected in [('by Friday','2026-12-25'),('entro venerdì','2026-12-25'),('by Thursday','2026-12-31'),
                ('domani','2026-12-25'),('dopodomani','2026-12-26'),('entro il 10 gennaio','2027-01-10'),('January 5th','2027-01-05'),
                ('by 05/01','2027-01-05'),('01/28/2027','2027-01-28'),('entro 3 giorni','2026-12-27'),('within 24 hours','2026-12-25'),
                ('entro una settimana','2026-12-31'),('lunedì della prossima settimana','2026-12-28'),('entro fine mese','2026-12-31'),
                ('31/12','2026-12-31'),('20 Dec',None),('24/7',None),('the first Friday of March',None),('every Monday',None),('lunedì scorso',None),('31 February',None),('as soon as possible',None)]:
            with self.subTest(text): self.assertEqual(duedates.parse(text,base),expected and date.fromisoformat(expected))
        self.assertIsNone(duedates.parse('See you Friday',base,cue=True))
        self.assertIsNone(duedates.parse('Ho due domande per venerdì',base,cue=True))

    def test_model_dates_need_evidence(self):
        text='Could you send the signed contract by Friday? The fair opens on the second Sunday of March.'
        stamp=int(datetime(2026,12,24,10).timestamp())
        target=dict(subject='Contract',text=text,stamp=stamp)
        def due(**extra): return review.validate(reply('open','Could you send the signed contract',**extra),target,[target]).get('due')
        self.assertEqual(due(due_text='by Friday',due='2027-05-05'),'2026-12-25')  # Our reading wins.
        self.assertEqual(due(due_text='the second Sunday of March',due='2027-03-14'),'2027-03-14')
        self.assertIsNone(due(due_text='by Monday',due='2026-12-28'))  # Words not in the message.
        self.assertIsNone(due(due_text='the second Sunday of March',due='2020-03-14'))
        self.assertIsNone(due(due_text=7,due=None))
        self.assertEqual(review.validate(reply('open','send the signed contract by Friday?'),target,[target])['due'],'2026-12-25')

class Background(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store=engine.Store(Path(tmp.name)/'synthetic.db')
        self.me=self.store.register(dict(name='Work',address='me@example.test',host='imap.example.test',smtp='smtp.example.test',smtpPort=465,port=993,limit=100,boxes=[dict(id='INBOX',name='Inbox',role='Inbox')],selected=['INBOX'],user='me@example.test',kind='imap'),'')
        self.n=0
        self.worker=assistant.Worker(self.store)
        self.turn_on()
    def turn_on(self,**extra):
        self.store.set('settings',dict(model='qwen3.5:9b',autoReview=True,**extra))
        self.store.ai_used=-1000
    def add(self,body='Could you send the contract by Friday?',folder='Inbox',days=1,ref=None,headers='',sender=None):
        self.n+=1
        sender=sender or ('me@example.test' if folder=='Sent' else 'ada@example.test')
        raw=(f'From: {sender}\r\nTo: x@example.test\r\nSubject: Mail {self.n}\r\nMessage-ID: <m{self.n}@example.test>\r\n'
             f'Date: {utils.formatdate(time.time()-days*86400)}\r\n'+(f'References: <m{ref}@example.test>\r\n' if ref else '')+headers+'\r\n'+body)
        data,parts=engine.parse(raw.encode())
        return self.store.put(self.me,'imap:'+folder,'1',str(self.n),dict(data,folder=folder,unread=False),parts)
    def work(self,*answers):
        """Run until idle. Each answer is used once."""
        with patch.object(review,'post',side_effect=[x for a in answers for x in (META,a)]) as http:
            while self.worker.step(): pass
        return [json.loads(c.args[1]['messages'][1]['content']) for c in http.call_args_list if c.args[0]=='chat']

    def test_choice_and_memory(self):
        old=self.add(days=9)
        self.add(headers='List-Id: <news.example.test>\r\n')
        self.add(headers='Auto-Submitted: auto-replied\r\n')
        self.add(folder='Trash')
        ask=self.add(days=2)
        lunch=self.add('See you at lunch.')
        before=self.store.snapshot()
        sent=self.work(reply(),reply('open','Could you send the contract',due_text='by Friday',due=''))
        self.assertEqual([[m['subject'] for m in x['messages']] for x in sent],[['Mail 6'],['Mail 5']])
        self.assertRegex(sent[0]['messages'][0]['date'],r'^\w+day \d{4}-\d\d-\d\d')
        self.assertEqual(self.store.snapshot(),before)  # Proposals never touch mail or lists.
        found=assistant.pending(self.store)
        self.assertEqual([(s['id'],s['status']) for s in found],[(ask,'open')])
        self.assertEqual(date.fromisoformat(found[0]['due']).weekday(),4)
        self.assertEqual(self.work(),[])
        # A restart keeps both the suggestion and the memory of what was checked.
        self.store=engine.Store(self.store.path);self.worker=assistant.Worker(self.store);self.store.ai_used=-1000
        self.assertEqual(self.work(),[])
        self.assertEqual(assistant.pending(self.store),found)
        info=folio.dispatch(self.store,'assistant',dict(id=ask,accept=False))
        self.assertEqual((info['pending'],sorted(info['checked'])),([],[ask,lunch]))
        self.assertEqual(self.work(),[])
        self.assertNotIn(old,info['checked'])

    def test_reply_updates_suggestion(self):
        ask=self.add(days=2)
        self.work(reply('open','Could you send the contract'))
        self.add('Here it is.',folder='Sent',ref=1)
        # The answer is new sent mail, and it can also settle the open suggestion.
        sent=self.work(reply(),reply('resolved','Here it is.'))
        self.assertEqual(sent[1]['messages'][1]['text'],'Here it is.')
        self.assertEqual(assistant.pending(self.store),[])
        # An accepted item is checked again only after something new arrives.
        self.store.update(ask,dict(needs=True))
        self.assertEqual(self.work(),[])
        self.add('Thanks, received.',ref=2)
        self.work(reply(),reply('resolved','Thanks, received.'))
        self.assertEqual([(s['id'],s['status']) for s in assistant.pending(self.store)],[(ask,'resolved')])
        self.assertTrue(json.loads(self.store.row(ask)['local'])['needs'])

    def test_promises(self):
        said="I'll send the revised quote by Friday."
        i=self.add('Thanks. '+said,folder='Sent',days=2)
        sent=self.work(reply('promise',said,due_text='by Friday',due=''))
        self.assertEqual(sent[0]['view'],'sent')
        found=assistant.pending(self.store)[0]
        self.assertEqual((found['id'],found['status'],date.fromisoformat(found['due']).weekday()),(i,'promise',4))
        self.assertNotIn('promise',json.loads(self.store.row(i)['local']))  # Still only a suggestion.
        due=date.today().isoformat()
        self.store.update(i,dict(promise=True,due=due))
        self.assertEqual(assistant.pending(self.store),[])
        self.assertEqual(reminders.counts(self.store,date.today())['today'],1)
        # Sending it later settles the promise, after approval.
        self.add('Here is the revised quote.',folder='Sent',ref=1,days=0)
        sent=self.work(reply(),reply('resolved','Here is the revised quote.'))
        self.assertEqual(sent[1]['view'],'promise')
        self.assertEqual([(s['id'],s['status']) for s in assistant.pending(self.store)],[(i,'resolved')])
        # Only I can make my promises.
        theirs=dict(subject='Quote',text=said,stamp=1,mine=False)
        with self.assertRaises(engine.Problem): review.validate(reply('promise',said),theirs,[theirs])

    def test_upgrade_checks_sent_mail_for_promises_once(self):
        sent,received=self.add(folder='Sent'),self.add()
        for i in (sent,received): assistant.save(self.store,i,[i],None)
        with self.store.db() as c: c.execute("delete from config where k='promises'")
        for _ in range(2):
            self.store=engine.Store(self.store.path)
            self.assertEqual(assistant.info(self.store)['checked'],[received])
        assistant.save(self.store,sent,[sent],None)
        self.assertEqual(len(assistant.info(engine.Store(self.store.path))['checked']),2)

    def test_decision_during_a_check_wins(self):
        i=self.add()
        self.work(reply('open','Could you send the contract'))
        self.add('Any news?',ref=1)
        real=review.review
        def slow(store,p):
            if p['id']==i: assistant.decide(store,i,False)
            return real(store,p)
        with patch.object(review,'review',slow): self.work(reply(),reply('open','Could you send the contract'))
        self.assertEqual(assistant.pending(self.store),[])

    def test_waits_and_stops(self):
        self.add()
        self.store.set('settings',dict(model='qwen3.5:9b'))
        self.assertEqual(self.work(),[]);self.assertEqual(self.store.assist['state'],'off')
        self.store.set('settings',dict(model='qwen:cloud',autoReview=True))
        self.assertEqual(self.work(),[])
        self.turn_on()
        with assistant.interactive(self.store): self.assertEqual(self.work(),[])
        self.assertEqual(self.work(),[]);self.assertEqual(self.store.assist['state'],'waiting')
        self.store.ai_used=-1000
        self.store.progress.begin([self.me]);self.assertEqual(self.work(),[]);self.store.progress.finish()
        self.assertEqual(len(self.work(reply())),1)

    def test_ollama_down_then_back(self):
        i=self.add()
        with patch.object(review,'post',side_effect=review.Unavailable('Cannot reach local Ollama.')) as http:
            for _ in range(3): self.worker.step()
            self.assertEqual(http.call_count,1)  # It backs off.
        self.assertEqual(self.store.assist['state'],'error')
        self.assertEqual(assistant.info(self.store)['checked'],[])
        folio.dispatch(self.store,'assistant',dict(retry=True))
        self.work(reply('open','Could you send the contract'))
        self.assertEqual(assistant.pending(self.store)[0]['id'],i)

    def test_unusable_answer_is_reported(self):
        self.add()
        self.work(reply('open','Words that are not in the message'))
        info=assistant.info(self.store)
        self.assertEqual((info['pending'],info['checked'],info['failed']),([],[],1))
        self.assertEqual(self.work(),[])

    def test_manual_review_continues_after_a_bad_answer(self):
        i=self.add()
        p=dict(id=i,ids=[i])
        with patch.object(review,'post',side_effect=[META,reply('open','Not in the message')]):
            self.assertEqual(folio.dispatch(self.store,'reviewFollow',p)['status'],'failed')
        self.assertEqual(assistant.info(self.store)['failed'],1)
        with patch.object(review,'post',side_effect=review.Unavailable('Cannot reach local Ollama.')):
            with self.assertRaises(engine.Problem): folio.dispatch(self.store,'reviewFollow',p)

    def test_loop_survives_errors(self):
        stop=threading.Event()
        calls=[]
        def wait(_): return len(calls)>=2
        def step(_): calls.append(1);raise RuntimeError('boom')
        with patch.object(stop,'wait',wait),patch.object(assistant.Worker,'step',step): assistant.loop(self.store,stop)
        self.assertEqual((len(calls),self.store.assist['state']),(2,'error'))

    def test_import_keeps_local_ai_choices(self):
        data=transfer.export_settings(self.store)
        self.turn_on(aiMemory='eco')
        transfer.transfer(self.store,data,True)
        settings=self.store.get('settings')
        self.assertEqual((settings['autoReview'],settings['aiMemory']),(True,'eco'))

    def test_reminders(self):
        today=date(2026,12,24)
        nine=datetime(2026,12,24,9,5)
        def track(days,**extra):
            i=self.add()
            self.store.update(i,dict(needs=True,due=(today+timedelta(days=days)).isoformat(),**extra))
        track(-3);track(0);track(0);track(1);track(2)
        track(0,dismissed=True);track(0,folder='Trash');track(0,folder='Snoozed')
        self.store.update(self.add(),dict(due='2026-12-24'))  # A date alone is not a follow-up.
        self.assertIsNone(reminders.daily(self.store,datetime(2026,12,24,8,59)))
        self.assertEqual(reminders.daily(self.store,nine),'1 overdue · 2 due today · 1 due tomorrow')
        self.assertIsNone(reminders.daily(self.store,nine))
        self.store.set('desktopReminders',False)
        self.assertIsNone(reminders.daily(self.store,nine+timedelta(days=1)))
        for value in ('tomorrow','2026-2-1','20261224',5,None):
            with self.assertRaises(engine.Problem): self.store.update(1,dict(due=value))

    def test_snoozed_mail_is_announced_once(self):
        i=self.add()
        self.store.update(i,dict(folder='Snoozed',wakeAt=1))
        host=object.__new__(fake_host().Host)
        import queue
        host.store,host.queue=self.store,queue.SimpleQueue()
        self.store.set('desktopReminders',False)
        fast.state(self.store,{})  # The window may wake it before the tray looks.
        host.remind();host.remind()
        self.assertEqual(host.queue.get_nowait(),'A snoozed email is back in your inbox')
        self.assertTrue(host.queue.empty())
        self.assertEqual(self.store.snapshot()['messages'][0]['folder'],'Inbox')

if __name__=='__main__': unittest.main()
