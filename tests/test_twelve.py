"""Loopback STARTTLS server. No external traffic or mailbox required."""
import tempfile,unittest,sys,ssl,subprocess,shutil,threading,socketserver,shlex,re,json,os
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import sqlite3,time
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
                elif action=='COPY':
                    sv.serial+=1
                    uid=parts[2]
                    raw,flags=messages[uid]
                    if sv.copy_mode=='badsize':raw+=b'extra'
                    sv.mail[parts[3]][str(sv.serial)]=(raw,flags.copy())
                    if sv.copy_mode=='drop':return
                    if sv.copy_mode!='missing':
                        reply=f'OK [COPYUID {sv.validity} {uid} {sv.serial}] copied'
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
        sv.copy_mode='normal'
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
    def test_stopped_sync_continues_next_time(self):
        s=self.s;sv=self.sv;halt=s.progress.halt
        for n in range(20,26):sv.mail['INBOX'][str(n)]=(msg,set())
        sv.seq+=1;sv.changed={str(n) for n in range(20,26)}
        s.update(self.id,dict(flag=True,unread=False))
        # Stop after the first of two changes: nothing is lost and nothing is sent twice.
        real=mail_sync.ack
        def ack(*a,**k):real(*a,**k);halt.set()
        with patch.object(mail_sync,'ack',ack):self.sync()
        self.assertEqual(mail_sync.pending_count(s),1);self.assertEqual(len(s.snapshot()['messages']),1)
        # Stop after two of six new messages. The folder is not marked as complete.
        halt.clear();put=s.put;count=[]
        def slow(*a,**k):
            count.append(1)
            if len(count)==2:halt.set()
            return put(*a,**k)
        with patch.object(s,'put',slow):self.sync()
        self.assertEqual(mail_sync.pending_count(s),0);self.assertEqual(len(s.snapshot()['messages']),3)
        self.assertEqual(s.progress.snapshot()['phase'],'partial')
        halt.clear();self.sync()
        self.assertEqual(len(s.snapshot()['messages']),7);self.assertEqual(s.progress.snapshot()['phase'],'complete')
        self.assertEqual(len([x for x in sv.log if x.startswith('UID STORE')]),2)
        self.assertEqual(sv.mail['INBOX']['5'][1],{b'\\Seen',b'\\Flagged'})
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
    def enable_verified(self):
        self.sv.caps='UIDPLUS'
        engine.register(self.s,dict(self.reg,id=self.i,verifiedMoves=True))
        self.s.update(self.id,dict(folder='Archive',label='Keep me'))

    def test_verified_opt_in(self):
        self.sv.caps='UIDPLUS'
        self.s.update(self.id,dict(folder='Archive'))
        with self.assertRaisesRegex(engine.Problem,'enable verified moves'):self.sync()
        self.assertFalse(any(x.startswith(('UID MOVE','UID COPY','UID STORE')) for x in self.sv.log))
        engine.register(self.s,dict(self.reg,id=self.i,verifiedMoves=True))
        self.sv.mail['INBOX']['99']=(msg,{b'\\Deleted'})
        self.sync()
        self.assertIn('99',self.sv.mail['INBOX'])
        self.assertNotIn('5',self.sv.mail['INBOX'])
        self.assertEqual(len(self.sv.mail['Archivio']),1)
        self.assertEqual([x for x in self.sv.log if 'EXPUNGE' in x],['UID EXPUNGE 5'])
        self.assertEqual(mail_sync.pending_count(self.s),0)
        self.assertEqual(self.s.row(self.id)['box'],'imap:Archivio')

    def test_keep_local(self):
        self.enable_verified()
        self.sv.caps=''
        with self.assertRaisesRegex(engine.Problem,'No MOVE or UIDPLUS'):self.sync()
        ticket=mail_sync.review(self.s)[0]['ticket']
        self.assertEqual(folio.dispatch(self.s,'keepLocal',dict(ticket=ticket)),[])
        self.sync()
        self.assertEqual(self.s.snapshot()['messages'][0]['folder'],'Archive')
        self.assertIn('5',self.sv.mail['INBOX'])
        self.assertFalse(any(x.startswith(('UID MOVE','UID COPY','UID STORE')) for x in self.sv.log))

    def uncertain(self,mode):
        self.enable_verified()
        self.sv.copy_mode=mode
        with self.assertRaises(engine.Problem):self.sync()
        self.s=engine.Store(self.s.path)
        self.s.keys[self.i]='fake'
        with self.assertRaisesRegex(engine.Problem,'previous move'):self.sync()
        self.assertEqual(mail_sync.review(self.s)[0]['attemptedTarget'],'Archivio')
        self.assertEqual(len([x for x in self.sv.log if x.startswith('UID COPY')]),1)
        self.assertFalse(any(x.startswith(('UID STORE','UID EXPUNGE')) for x in self.sv.log))
        self.assertIn('5',self.sv.mail['INBOX'])
    def test_dropped_copy(self):self.uncertain('drop')
    def test_wrong_size(self):self.uncertain('badsize')
    def test_missing_mapping(self):self.uncertain('missing')

    def test_scan_timeout(self):
        self.s.update(self.id,dict(flag=True))
        original=engine.scan_folder
        attempts=[]
        def slow(s,cl,a,b):
            if b['role']=='Trash':
                attempts.append(cl)
                if len(attempts)==1:raise TimeoutError()
            return original(s,cl,a,b)
        with patch.object(engine,'scan_folder',slow):self.sync()
        self.assertEqual(len(attempts),2)
        self.assertIsNot(attempts[0],attempts[1])
        self.assertEqual(len([x for x in self.sv.log if x.startswith('UID STORE')]),1)
        self.assertEqual(self.s.progress.snapshot()['scanned'],5)

    def test_scan_repeated_timeout(self):
        self.sv.mail['Archivio']['88']=(msg,set())
        original=engine.scan_folder
        def slow(s,cl,a,b):
            if b['role']=='Trash':raise TimeoutError('sensitive details')
            return original(s,cl,a,b)
        with patch.object(engine,'scan_folder',slow):
            with self.assertRaisesRegex(engine.Problem,'Cestino.*timed out'):self.sync()
        self.assertEqual(self.s.progress.snapshot()['added'],1)
        self.assertNotIn('sensitive',str(self.s.progress.snapshot()['alerts']))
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
    def restore(self,full=False):
        if full:recovery.configure(self.s,dict(folder='',keep=2,full=True))
        recovery.backup(self.s,True)
        path=max(recovery.location(self.s).glob('*.db'))
        other=Path(self.s.path).parent/f'restored-{time.monotonic_ns()}.db'
        shutil.copyfile(path,other)
        s=engine.Store(other)
        s.keys[self.i]='fake'
        return path,s
    def test_small_backup(self):
        bulk=b'BULK'*60000
        def mail(n):
            return (f'From: Ada <ada@example.test>\r\nTo: me@example.test\r\nSubject: Mail {n}\r\nMessage-ID: <s{n}@example.test>\r\n'
                    'MIME-Version: 1.0\r\nContent-Type: multipart/mixed; boundary=x\r\n\r\n--x\r\nContent-Type: text/plain\r\n\r\n'
                    f'Body {n} UNIQUEBODY '+'word '*200+'\r\n--x\r\nContent-Type: application/octet-stream\r\nContent-Disposition: attachment; filename=big.bin\r\n\r\n').encode()+bulk+b'\r\n--x--\r\n'
        for n in range(20,24):self.sv.mail['INBOX'][str(n)]=(mail(n),set())
        self.sv.seq+=1;self.sv.changed={'20','21','22','23'}
        self.sync()
        ids={m['title']:m['id'] for m in self.s.snapshot()['messages']}
        self.s.update(ids['Mail 20'],dict(label='Work',needs=True,due='2027-01-15'))
        self.s.update(ids['Mail 21'],dict(folder='Archive'))
        local=self.s.ingest(mail(99))
        self.s.set('settings',dict(labels={'Work':'#334455'}))
        draft=engine.draft(self.s,dict(draftdata(self.i),revision='one',previous=''))
        full=[(m['title'],m.get('label'),m['folder']) for m in self.s.snapshot()['messages']]
        path,s=self.restore()
        with sqlite3.connect(path) as c:
            self.assertEqual({r[0] for r in c.execute('select id from part')},{local,draft},'synced attachments are left out')
        c.close()
        self.assertLess(path.stat().st_size,len(bulk)*2)
        # Everything that is only on this computer is there before any sync.
        held={m['id']:m for m in s.snapshot()['messages']}
        self.assertEqual(set(held),{ids['Mail 20'],ids['Mail 21'],local,draft})
        self.assertEqual((held[ids['Mail 20']]['label'],held[ids['Mail 20']]['needs'],held[ids['Mail 20']]['due']),('Work',True,'2027-01-15'))
        self.assertTrue(held[ids['Mail 20']]['partial'])
        self.assertEqual(s.attachment(local,0),self.s.attachment(local,0))
        self.assertEqual(s.attachment(draft,0),self.s.attachment(draft,0))
        self.assertEqual(s.get('settings'),self.s.get('settings'))
        self.assertFalse(s.account(self.i)['twoWay'])
        self.assertEqual(mail_sync.pending_count(s),0)
        # A message can be opened on its own, and a sync brings back the rest without touching the server.
        engine.fetch_body(s,ids['Mail 21'])
        self.assertEqual(s.attachment(ids['Mail 21'],0),self.s.attachment(ids['Mail 21'],0))
        self.sv.log.clear()
        engine.sync(s,self.i)
        self.assertFalse(any(x.startswith(('UID MOVE','UID STORE','UID COPY','APPEND','EXPUNGE')) for x in self.sv.log))
        after=s.snapshot()['messages']
        self.assertEqual(sorted((m['title'],m.get('label') or '',m['folder']) for m in after),sorted((t,l or '',f) for t,l,f in full))
        item=next(m for m in after if m['title']=='Mail 20')
        self.assertEqual((item['id'],item['label'],item['due'],item['partial']),(ids['Mail 20'],'Work','2027-01-15',0))
        self.assertIn('UNIQUEBODY',s.detail(item['id'])['body'])
        self.assertEqual(s.attachment(item['id'],0),self.s.attachment(item['id'],0))
        self.assertEqual(len({m['id'] for m in after}),len(after))
        # Search, contacts and later changes use the tables that the backup leaves out.
        self.assertEqual(len(fast.body_search(s,['uniquebody'])['uniquebody']),5)
        import people_search
        with s.db() as c:people_search.refresh(c)
        s.update(item['id'],dict(label=''))
        self.assertTrue(any(m['id']==item['id'] for m in fast.state(s,{})['messages']))
    def test_small_backup_at_any_sync_depth(self):
        self.s.update(self.id,dict(label='Work'))
        for limit in (0,25):
            with self.subTest(limit=limit):
                with self.s.db() as c:c.execute("update account set data=json_set(data,'$.limit',?) where id=?",(limit,self.i))
                for f in recovery.location(self.s).glob('*.db'):f.unlink()
                _,s=self.restore()
                self.assertTrue(s.snapshot()['messages'][0]['partial'])
                engine.sync(s,self.i)
                m=s.snapshot()['messages'][0]
                self.assertEqual((m['id'],m['label'],m['partial']),(self.id,'Work',0))
    def test_full_backup(self):
        path,s=self.restore(full=True)
        self.assertEqual([m['title'] for m in s.snapshot()['messages']],[m['title'] for m in self.s.snapshot()['messages']])
        self.assertFalse(s.snapshot()['messages'][0].get('partial'))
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
