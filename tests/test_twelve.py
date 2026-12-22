"""Loopback STARTTLS server. No external traffic or mailbox required."""
import tempfile,unittest,sys,ssl,subprocess,shutil,threading,socketserver,shlex,re,json,os
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import engine,folio,fast,mail_sync,recovery
from test_engine import draftdata,msg

class IMAP(socketserver.StreamRequestHandler):
    disable_nagle_algorithm=True
    def finish(self):
        super().finish()
        self.connection.close()
    def handle(self):
        sv=self.server
        box=''
        tls=False
        def tx(data):
            if isinstance(data,str):data=data.encode()
            self.wfile.write(data+b'\r\n')
        tx('* OK test')
        while line:=self.rfile.readline():
            tag,cmd=line.decode().strip().split(' ',1)
            if not cmd.startswith('LOGIN'):sv.log.append(cmd)
            reply='OK success'
            parts=shlex.split(cmd)
            verb=parts[0]
            if verb=='CAPABILITY':tx('* CAPABILITY IMAP4rev1 STARTTLS '+sv.caps)
            elif verb=='STARTTLS':
                tx(tag+' OK go')
                self.connection=sv.tls.wrap_socket(self.connection,server_side=True)
                self.rfile=self.connection.makefile('rb')
                self.wfile=self.connection.makefile('wb',buffering=0)
                tls=True
                continue
            elif verb=='LOGIN':assert tls
            elif verb=='LIST':
                for name in sv.mail:tx('* LIST () "/" "'+name+'"')
            elif verb=='STATUS':
                tx(f'* STATUS "{parts[1]}" (UIDVALIDITY {sv.validity} HIGHESTMODSEQ {sv.seq})')
            elif verb in ('EXAMINE','SELECT'):
                box=parts[1]
                tx(f'* {len(sv.mail[box])} EXISTS')
                tx(f'* OK [UIDVALIDITY {sv.validity}] Current')
            elif verb=='UID':
                action=parts[1]
                messages=sv.mail[box]
                if action=='SEARCH':
                    ids=[i for i,(raw,flags) in messages.items() if b'\\Deleted' not in flags and
                         ('HEADER' not in parts or parts[-1].encode() in raw)]
                    if 'MODSEQ' in parts:ids=[i for i in ids if i in sv.changed]
                    tx('* SEARCH '+' '.join(ids))
                elif action=='FETCH':
                    for uid in parts[2].split(','):
                        if uid not in messages:continue
                        raw,flags=messages[uid]
                        if 'SIZE' in cmd:
                            tx(f'* 1 FETCH (UID {uid} FLAGS ('.encode()+b' '.join(flags)+f') RFC822.SIZE {len(raw)})'.encode())
                        else:
                            if 'HEADER' in cmd:raw=raw.split(b'\r\n\r\n')[0]+b'\r\n\r\n'
                            tx(f'* 1 FETCH (UID {uid} BODY[] {{{len(raw)}}}\r\n'.encode()+raw+b')')
                elif action=='STORE':
                    sv.seq+=1
                    flag=cmd.split('(')[1].split(')')[0].encode()
                    flags=messages[parts[2]][1]
                    if sv.reject:reply='NO rejected'
                    elif '+' in parts[3]:flags.add(flag)
                    else:flags.discard(flag)
                elif action=='MOVE':
                    sv.seq+=1
                    if sv.reject:reply='NO rejected'
                    else:
                        sv.serial+=1
                        uid=parts[2]
                        sv.mail[parts[3]][str(sv.serial)]=messages.pop(uid)
                        tx(f'* OK [COPYUID {sv.validity} {uid} {sv.serial}] moved')
                        tx('* 1 EXPUNGE')
                elif action=='EXPUNGE':
                    assert b'\\Deleted' in messages[parts[2]][1]
                    del messages[parts[2]]
                    tx('* 1 EXPUNGE')
                else:raise AssertionError(cmd)
            elif verb=='APPEND':
                tx('+ go')
                raw=self.rfile.read(int(parts[-1].strip('{}')))
                self.rfile.readline()
                sv.serial+=1;sv.seq+=1
                sv.mail[parts[1]][str(sv.serial)]=(raw,{b'\\Seen'})
                if sv.drop:return
                reply=f'OK [APPENDUID {sv.validity} {sv.serial}] stored'
            elif verb=='LOGOUT':
                tx('* BYE bye')
                return
            else:raise AssertionError(cmd)
            tx(tag+' '+reply)

@unittest.skipUnless(shutil.which('openssl'),'TLS fixture requires openssl')
class TwoWay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp=tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        key=tmp.name+'/key';cert=tmp.name+'/cert'
        subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1','-subj','/CN=localhost','-addext','subjectAltName=DNS:localhost','-keyout',key,'-out',cert],check=True,capture_output=True)
        sv=cls.sv=socketserver.ThreadingTCPServer(('127.0.0.1',0),IMAP)
        sv.tls=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);sv.tls.load_cert_chain(cert,key)
        cls.client=ssl.create_default_context(cafile=cert)
        threading.Thread(target=sv.serve_forever,daemon=True).start()
        cls.addClassCleanup(sv.server_close);cls.addClassCleanup(sv.shutdown)
    def setUp(self):
        sv=self.sv
        sv.mail={'INBOX':{'5':(msg,set())},'Posta inviata':{},'Cestino':{},'Archivio':{},'Bozze':{}}
        sv.seq=3;sv.changed=set();sv.validity='7';sv.serial=12;sv.log=[];sv.drop=sv.reject=False
        sv.caps='MOVE UIDPLUS CONDSTORE'
        class Local(engine.imaplib.IMAP4):
            def __init__(self,*args,**kw):super().__init__('localhost',sv.server_address[1],**kw)
        for p in (patch.object(engine.imaplib,'IMAP4',Local),patch.object(engine,'tls',return_value=self.client)):
            p.start();self.addCleanup(p.stop)
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup)
        self.s=engine.Store(Path(t.name)/'db')
        self.reg=dict(host='localhost',port=143,address='me@example.test',password='fake',twoWay=True,syncDrafts=True)
        self.i=engine.register(self.s,self.reg)
        self.sync()
        self.id=self.s.snapshot()['messages'][0]['id']
        sv.log.clear()
    def sync(self):return engine.sync(self.s,self.i)
    def test_follow_up_is_local(self):
        self.assertFalse(self.s.update_many([self.id],dict(dismissed=True)))
        self.assertEqual(mail_sync.pending_count(self.s),0)
        self.sv.mail['INBOX']['5'][1].add(b'\\Answered')
        self.sv.seq+=1
        self.sv.changed={'5'}
        self.sync()
        reopened=engine.Store(Path(self.s.path))
        row=fast.state(reopened,{})['messages'][0]
        self.assertTrue(row['dismissed'] and row['answered'] and row['unread'])
        self.assertFalse(row['flag'])
        self.assertEqual(row['folder'],'Inbox')
        self.assertFalse(any(x.startswith(('UID MOVE','UID STORE','UID COPY','EXPUNGE')) for x in self.sv.log))
        self.assertFalse(reopened.update_many([self.id],dict(dismissed=False)))
        self.assertFalse(reopened.snapshot()['messages'][0]['dismissed'])
    def test_roundtrip(self):
        s=self.s;sv=self.sv
        self.sync()
        self.assertFalse(any('RFC822.SIZE' in x for x in sv.log))
        self.assertTrue(s.update(self.id,dict(unread=False,flag=True,label='Projects')))
        self.sync()
        self.assertEqual(sv.mail['INBOX']['5'][1],{b'\\Seen',b'\\Flagged'})
        self.assertEqual(mail_sync.pending_count(s),0)
        sv.mail['INBOX']['5'][1].clear();sv.seq+=1;sv.changed={'5'}
        self.sync()
        self.assertTrue(s.snapshot()['messages'][0]['unread'])
        self.assertFalse(s.snapshot()['messages'][0]['flag'])
        for dest,box in [('Archive','Archivio'),('Trash','Cestino'),('Inbox','INBOX')]:
            s.update(self.id,dict(folder=dest));self.sync()
            self.assertEqual(len(sv.mail[box]),1)
            self.assertEqual(s.snapshot()['messages'][0]['label'],'Projects')
            self.assertEqual(s.row(self.id)['box'],'imap:'+box)
        self.assertFalse(any('EXPUNGE' in x for x in sv.log))
    def test_uid_reset(self):
        self.s.update(self.id,dict(folder='Trash',unread=False))
        self.sv.validity='8'
        with self.assertRaises(engine.Problem):self.sync()
        self.assertFalse(any(x.startswith(('UID MOVE','UID STORE')) for x in self.sv.log))
        self.assertEqual(len(self.sv.mail['INBOX']),1)
    def test_reject_retry(self):
        self.sv.reject=True
        self.s.update(self.id,dict(flag=True))
        with self.assertRaises(engine.Problem):self.sync()
        self.assertEqual(mail_sync.pending_count(self.s),1)
        self.sv.reject=False
        self.sync()
        self.assertEqual(mail_sync.pending_count(self.s),0)
    def test_no_move(self):
        self.sv.caps=''
        self.s.update(self.id,dict(folder='Trash'))
        with self.assertRaises(engine.Problem):self.sync()
        self.assertFalse(any(x.startswith(('UID MOVE','UID STORE','EXPUNGE','UID COPY')) for x in self.sv.log))
    def test_draft_replacement(self):
        p=draftdata(self.i)
        engine.draft(self.s,p)
        self.sync();self.sync()
        self.assertEqual(len(self.sv.mail['Bozze']),1)
        self.sv.mail['Bozze']['200']=(msg,{b'\\Deleted'})
        p['title']='Revision 2'
        engine.draft(self.s,p)
        self.sync()
        self.assertEqual(len(self.sv.mail['Bozze']),2)
        self.assertIn(b'Revision 2',self.sv.mail['Bozze']['14'][0])
        folio.dispatch(self.s,'discard',dict(key=p['key']))
        self.sync()
        self.assertEqual(set(self.sv.mail['Bozze']),{'200'})
        self.assertFalse(any(x.startswith(('EXPUNGE','CLOSE')) for x in self.sv.log))
    def send(self):
        a=self.s.account(self.i)
        a.update(smtp='mail.example.test',smtpPort=465)
        self.s.register(a,'demo',idx=self.i)
        p=draftdata(self.i)
        engine.draft(self.s,p)
        with patch.object(engine,'smtp') as mock:
            client=mock.return_value.__enter__.return_value
            client.sendmail.return_value={}
            engine.deliver(self.s,p)
            return client.sendmail.call_args.args[2]
    def test_sent_exists(self):
        raw=self.send()
        self.sv.mail['Posta inviata']['22']=(raw,set())
        self.sync()
        self.assertFalse(any(x.startswith('APPEND') for x in self.sv.log))
        self.assertEqual(len(self.s.snapshot()['messages']),2)
    def test_sent_disconnect(self):
        raw=self.send()
        self.sv.drop=True
        with self.assertRaises(engine.Problem):self.sync()
        self.sv.drop=False
        self.sync();self.sync()
        self.assertEqual(len(self.sv.mail['Posta inviata']),1)
        self.assertEqual(mail_sync.pending_count(self.s),0)
    def test_disable(self):
        self.s.update(self.id,dict(folder='Trash',flag=True))
        engine.register(self.s,dict(self.reg,id=self.i,twoWay=False))
        self.sync()
        engine.register(self.s,dict(self.reg,id=self.i))
        self.sync()
        self.assertFalse(any(x.startswith(('UID MOVE','UID STORE')) for x in self.sv.log))
    def test_snapshot_safe(self):
        self.s.update(self.id,dict(folder='Trash'))
        recovery.backup(self.s,True)
        path=next(recovery.location(self.s).glob('*.db'))
        other=Path(self.s.path).parent/'restored.db'
        shutil.copyfile(path,other)
        s=engine.Store(other)
        self.assertFalse(s.account(self.i)['twoWay'])
        self.assertEqual(mail_sync.pending_count(s),0)
    def test_custom(self):
        self.sv.mail['Fornitori']={}
        engine.register(self.s,dict(self.reg,id=self.i,selected=['Fornitori']))
        self.s.update(self.id,dict(folder='box:'+str(self.i)+':Fornitori'))
        self.sync()
        self.assertEqual(len(self.sv.mail['Fornitori']),1)
        self.assertEqual(self.s.row(self.id)['box'],'imap:Fornitori')
    def test_cancel_pending(self):
        self.s.update(self.id,dict(folder='Trash',label='Test'))
        ticket=mail_sync.review(self.s)[0]['ticket']
        folio.dispatch(self.s,'cancelChange',dict(ticket=ticket))
        self.sync()
        m=self.s.snapshot()['messages'][0]
        self.assertEqual(m['folder'],'Inbox')
        self.assertEqual(m['label'],'Test')
        self.assertFalse(any(x.startswith('UID MOVE') for x in self.sv.log))
    def test_no_uidplus(self):
        self.sv.caps='MOVE'
        engine.draft(self.s,draftdata(self.i))
        with self.assertRaises(engine.Problem):self.sync()
        self.assertFalse(any(x.startswith(('APPEND','UID STORE','UID EXPUNGE')) for x in self.sv.log))
    def test_reopen(self):
        self.s.update(self.id,dict(unread=False))
        self.s=engine.Store(self.s.path)
        self.s.keys[self.i]='fake'
        self.sync()
        self.assertIn(b'\\Seen',self.sv.mail['INBOX']['5'][1])

class Incremental(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.s=engine.Store(Path(t.name)/'db')
    def test_cursor(self):
        i=self.s.ingest(msg)
        state=fast.state(self.s,{})
        self.assertTrue(state['full'])
        self.assertEqual(fast.state(self.s,state)['messages'],[])
        self.s.update(i,dict(unread=False))
        state=fast.state(self.s,state)
        self.assertFalse(state['messages'][0]['unread'])
        with self.s.db() as c:c.execute('delete from message')
        self.assertEqual(fast.state(self.s,state)['deleted'],[i])
        self.assertTrue(fast.state(engine.Store(self.s.path),state)['full'])
    def test_search_updates(self):
        p=draftdata()
        p['body']='A'*1000+'Needle with punctuation. Caffè'
        i=engine.draft(self.s,p)
        for word in ('needle','aa','ion.','caffè'):
            self.assertEqual(self.s.body_search([word])[word],[i])
        p['body']='New version'
        engine.draft(self.s,p)
        self.assertEqual(self.s.body_search(['needle','version']),dict(needle=[],version=[i]))
        folio.dispatch(self.s,'discard',p)
        self.assertEqual(self.s.body_search(['version']),dict(version=[]))
    def test_idle_trigger(self):
        import watcher,time
        from contextlib import contextmanager
        s=self.s
        i=s.register(dict(host='localhost',address='me@test.local',twoWay=True),'fake')
        class Client:
            def capability(self):return 'OK',[b'IMAP4rev1 IDLE']
            def select(self,name,readonly=False):
                assert readonly
                return 'OK',[]
            def response(self,name):return name,[b'12']
            @contextmanager
            def idle(self,duration):
                s.watchers[i]=0
                yield iter([('EXISTS',[b'4'])])
        @contextmanager
        def imap(a,pw):yield Client()
        s.watchers[i]=time.monotonic()
        with patch.object(engine,'imap',imap):watcher.watch(s,s.account(i))
        self.assertTrue(s.notified.is_set())
