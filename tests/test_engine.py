import sys,unittest,os,tempfile,ssl,threading,socketserver,subprocess,re,shutil,time
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import folio,engine,services
from engine import *
import http.client
from datetime import datetime,timezone
from zoneinfo import ZoneInfo

msg=b'From: Test <person@example.test>\r\nTo: sam@example.test\r\nSubject: =?utf-8?Q?Caff=C3=A8?=\r\nMessage-ID: <aa@foo>\r\nDate: Fri, 18 Dec 2026 10:00:00 +0100\r\nContent-Type: text/html; charset=utf-8\r\n\r\n<html><head><style>.bad{width:7px}</style></head><body><p>Hi Sam!</p><script>hidden</script></body></html>'
cal='BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\nUID:abc\r\nDTSTART:20261221T100000Z\r\nDTEND:20261221T110000Z\r\nRRULE:FREQ=DAILY;COUNT=3\r\nSUMMARY:Session\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n'
def draftdata(i=1):
    return dict(acct=i,to='person@example.test',cc='',bcc='b@example.test',key='test-draft1',title='Meeting',body='Hi\nSam',html='<b>Hi</b>',files=[dict(name='paper.csv',data=encoded(b'1,2'))],refs=['<aa@foo>'],confirmed=True)
class Local(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.s=Store(Path(self.temp.name)/'db')
    def tearDown(self):
        self.temp.cleanup()
    def test_import(self):
        i=self.s.ingest(msg)
        self.s.update(i,dict(flag=True,unread=False))
        self.assertEqual(self.s.ingest(msg),i)
        view=Store(self.s.path).snapshot()['messages']
        self.assertEqual(len(view),1)
        self.assertEqual(view[0]['title'],'Caffè')
        self.assertEqual(view[0]['body'],'Hi Sam!')
        self.assertTrue(view[0]['flag'])
        self.assertFalse(view[0]['unread'])
        self.s.update(i,dict(folder='Snoozed',wakeAt=1))
        self.assertEqual(self.s.snapshot()['messages'][0]['folder'],'Inbox')
    def test_draft(self):
        p=draftdata()
        i=draft(self.s,p)
        self.assertEqual(i,draft(self.s,p))
        self.assertEqual(self.s.attachment(i,0),('paper.csv',b'1,2'))
        p['files']=[dict(id=i,idx=0)]
        self.assertEqual(i,draft(self.s,p))
        m,recips=build(dict(address='sam@local.test'),p,draft_parts(self.s,p))
        self.assertIsNone(m['Bcc'])
        self.assertIn('b@example.test',recips)
        data,files=parse(m.as_bytes())
        self.assertEqual(files,[('paper.csv',b'1,2')])
        self.assertEqual(data['refs'],['<aa@foo>'])
        with self.assertRaises(Problem): deliver(self.s,p)
        with self.assertRaises(Problem): addrlist('a@x\nBcc: other@y')
    def test_sender_identity(self):
        a=dict(name='Internal label',address='me@example.test')
        p=draftdata()
        self.assertEqual(str(build(a,p,[])[0]['From']),a['address'])
        a['fromName']='Renée, Studio "Nord"'
        for draft_mode in (True,False):
            raw=build(a,p,[],as_draft=draft_mode)[0].as_bytes()
            sender=BytesParser(policy=policy.default).parsebytes(raw)['From'].addresses
            self.assertEqual(len(sender),1)
            self.assertEqual((sender[0].display_name,sender[0].addr_spec),(a['fromName'],a['address']))
            self.assertNotIn(b'Internal label',raw)
        for value in ('A\r\nBcc: other@example.test','A\x00B','x'*161):
            with self.assertRaises(Problem):build(dict(a,fromName=value),p,[])
    def test_calendar(self):
        events=services.expand(cal,*services.dates(2026,12),ZoneInfo('Europe/Rome'))
        self.assertEqual(len(events),3)
        self.assertEqual(events[0]['time'],'11:00')
        self.assertEqual(services.expand(cal,*services.dates(2026,12),ZoneInfo('America/New_York'))[0]['time'],'05:00')
        # Without a zone, use the one set on this computer.
        local=datetime(2026,12,21,10,tzinfo=timezone.utc).astimezone().strftime('%H:%M')
        self.assertEqual(services.expand(cal,*services.dates(2026,12))[0]['time'],local)
    def test_calendar_spans(self):
        rome=ZoneInfo('Europe/Rome')
        def days(month,*lines,zone=rome):
            source='\r\n'.join(['BEGIN:VCALENDAR','VERSION:2.0','BEGIN:VEVENT','UID:span',*lines,'SUMMARY:Trip','END:VEVENT','END:VCALENDAR',''])
            return [(e['date'],e['time']) for e in services.expand(source,*services.dates(2026,month),zone)]
        trip=('DTSTART;VALUE=DATE:20260629','DTEND;VALUE=DATE:20260704')
        self.assertEqual(days(6,*trip),[('2026-06-29',''),('2026-06-30','')])
        self.assertEqual(days(7,*trip),[('2026-07-01',''),('2026-07-02',''),('2026-07-03','')])
        self.assertEqual(days(8,*trip),[])
        self.assertEqual(days(6,'DTSTART;VALUE=DATE:20260610'),[('2026-06-10','')])
        self.assertEqual(days(6,'DTSTART:20260610T200000Z','DURATION:PT3H'),[('2026-06-10','22:00'),('2026-06-11','')])
        # Ending exactly at midnight does not use the next day.
        self.assertEqual(days(6,'DTSTART:20260610T200000Z','DTEND:20260610T220000Z'),[('2026-06-10','22:00')])
        self.assertEqual(days(6,'DTSTART:20260610T220000Z','DTEND:20260610T220000Z'),[('2026-06-11','00:00')])
        # Local time can move an event into another month.
        late=('DTSTART:20260630T223000Z','DTEND:20260630T233000Z')
        self.assertEqual((days(6,*late),days(7,*late)),([],[('2026-07-01','00:30')]))
        self.assertEqual(days(6,*late,zone=ZoneInfo('America/New_York')),[('2026-06-30','18:30')])
    def test_imap_errors(self):
        class Server:
            capabilities=[]
            def __init__(self,*args,**kwargs): pass
            def login(self,*args):
                if failure: raise failure
            def logout(self): pass
        def connect(command=None):
            try:
                with imap(dict(host='local.invalid',port=993,user='test'),'fake'):
                    if command: raise command
            except Exception as e: return err(e)
        with patch.object(engine.imaplib,'IMAP4_SSL',Server):
            failure=imaplib.IMAP4.error('LOGIN failed')
            self.assertIn('Check the username, password',connect())
            failure=imaplib.IMAP4.abort('closed')
            self.assertIn('interrupted',connect())
            failure=None
            text=connect(imaplib.IMAP4.error('FETCH command error: BAD'))
            self.assertIn('declined a request',text)
            self.assertNotIn('password',text)
        self.assertIn('Check the username, password',err(smtplib.SMTPAuthenticationError(535,b'no')))
    def test_auth(self):
        web=folio.create(Path(self.temp.name))
        thread=threading.Thread(target=web.serve_forever,daemon=True);thread.start()
        try:
            def post(origin,token):
                client=http.client.HTTPConnection(web.addr)
                client.request('POST','/api',b'{"opName":"state"}',{'Origin':origin,'X-Folio':token,'Content-Type':'application/json'})
                r=client.getresponse();data=r.read();client.close()
                return r.status
            self.assertEqual(post('http://'+web.addr,web.key),200)
            self.assertEqual(post('http://'+web.addr,''),403)
            self.assertEqual(post('https://other.invalid',web.key),403)
        finally: web.shutdown();web.server_close()
    def test_tls_required(self):
        class Plain:
            error=imaplib.IMAP4.error
            capabilities=[]
            def __init__(self,*args,**kwargs): pass
            def shutdown(self): pass
            def login(self,*args): raise AssertionError('Plaintext login attempted')
        with patch.object(engine.imaplib,'IMAP4',Plain),patch.object(engine.imaplib,'IMAP4_SSL',side_effect=OSError):
            with self.assertRaisesRegex(Problem,'Secure IMAP failed'):
                with imap(dict(host='local.invalid',port=143,user='test'),'fake'):pass
    def test_calendar_report(self):
        with patch.object(services,'HTTPSConnection') as conn:
            server=conn.return_value
            server.getresponse.return_value.status=207
            server.getresponse.return_value.read.return_value=('<multistatus xmlns="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav"><c:calendar-data>'+cal+'</c:calendar-data></multistatus>').encode()
            self.assertEqual(len(services.cal_read('https://cal.example.test/user/events/','tester','demo',2026,12)),3)
            self.assertEqual(server.request.call_args.args[0],'REPORT')
    def test_ai_endpoint(self):
        with patch.object(services,'HTTPConnection') as conn:
            server=conn.return_value
            server.getresponse.return_value.status=200
            server.getresponse.return_value.read.return_value=b'{"message":{"content":"Local test"}}'
            self.assertEqual(services.ollama(dict(task='evidence',text='Test',model='qwen3:8b')),'Local test')
            self.assertEqual(conn.call_args.args,('127.0.0.1',11434))
    def test_session_login(self):
        idx=self.s.register(dict(address='me@example.test',host='imap.example.test'),'session-secret')
        self.assertNotIn('session-secret',dumps(self.s.snapshot()))
        self.assertFalse(Store(self.s.path).account(idx)['unlocked'])
        with self.assertRaises(Problem):Store(self.s.path).password(idx)

class Fixture(socketserver.BaseRequestHandler):
    def handle(self):
        server=self.server
        sock=self.request
        def tx(data):sock.sendall(data+b'\r\n')
        def rx():
            buf=b''
            while not buf.endswith(b'\r\n'):
                b=sock.recv(1)
                if not b:return b''
                buf+=b
            return buf[:-2]
        def secure():
            nonlocal sock
            sock=server.ctx.wrap_socket(sock,server_side=True)
        if server.smtp:
            secure()
            tx(b'220 localhost test')
            while line:=rx():
                command=line.split()[0].upper()
                server.events.append(command)
                if command==b'EHLO':tx(b'250-hello\r\n250 AUTH PLAIN')
                elif command==b'AUTH':tx(b'235 OK')
                elif command==b'DATA':
                    tx(b'354 go')
                    lines=[]
                    while (x:=rx())!=b'.':lines.append(x)
                    server.sent.append(b'\r\n'.join(lines))
                    tx(b'250 queued')
                elif command==b'QUIT':tx(b'221 end');break
                else:tx(b'250 OK')
            sock.close()
            return
        tx(b'* OK imap')
        while line:=rx():
            tag,cmd=line.split(b' ',1)
            server.events.append(cmd.split()[0] if cmd.startswith(b'LOGIN') else cmd)
            if cmd==b'CAPABILITY':tx(b'* CAPABILITY IMAP4rev1 STARTTLS AUTH=PLAIN')
            elif cmd==b'STARTTLS':tx(tag+b' OK go');secure();continue
            elif cmd.startswith(b'LOGIN'): assert isinstance(sock,ssl.SSLSocket)
            elif cmd.startswith(b'LIST'):tx(b'* LIST (\\HasNoChildren) "/" "INBOX"');tx(b'* LIST (\\Sent) "/" "Sent Items"')
            elif cmd.startswith(b'EXAMINE'):
                tx(b'* 1 EXISTS')
                tx(b'* OK [UIDVALIDITY '+server.validity+b'] Stable')
            elif cmd.startswith(b'UID SEARCH'):tx(b'* SEARCH '+server.uids)
            elif cmd.startswith(b'UID FETCH'):
                uid=cmd.split()[2]
                if b'RFC822.SIZE' in cmd:
                    tx(b'* 1 FETCH (UID '+uid+b' FLAGS ('+server.flags+b') RFC822.SIZE '+str(server.size).encode()+b')')
                else:
                    assert b'BODY.PEEK' in cmd
                    body=msg.split(b'\r\n\r\n')[0]+b'\r\n\r\n' if b'HEADER' in cmd else msg
                    tx(b'* 1 FETCH (UID '+uid+b' BODY[] {'+str(len(body)).encode()+b'}\r\n'+body+b')')
            elif cmd==b'LOGOUT':tx(b'* BYE end');break
            else:tx(tag+b' BAD not supported');continue
            tx(tag+b' OK complete')
        sock.close()

@unittest.skipUnless(shutil.which('openssl'),'TLS fixture requires openssl')
class MailServer(unittest.TestCase):
    def test_full_cycle(self):
        with tempfile.TemporaryDirectory() as t:
            key=t+'/test.key';cert=t+'/test.pem'
            subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1','-subj','/CN=localhost','-addext','subjectAltName=DNS:localhost','-keyout',key,'-out',cert],check=True,capture_output=True)
            ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.load_cert_chain(cert,key)
            client=ssl.create_default_context(cafile=cert)
            def server(smtp=False):
                sv=socketserver.ThreadingTCPServer(('127.0.0.1',0),Fixture)
                sv.ctx=ctx;sv.events=[];sv.smtp=smtp;sv.sent=[];sv.validity=b'8';sv.flags=b'';sv.uids=b'12';sv.size=len(msg)
                threading.Thread(target=sv.serve_forever,daemon=True).start()
                return sv
            incoming=server();outgoing=server(True)
            cl=imaplib.IMAP4;sm=smtplib.SMTP_SSL
            class I(cl):
                def __init__(self,host,port,**kw):super().__init__('localhost',incoming.server_address[1],**kw)
            class S(sm):
                def __init__(self,host,port,**kw):super().__init__('localhost',outgoing.server_address[1],**kw)
            store=Store(t+'/db')
            try:
                with patch.object(engine.imaplib,'IMAP4',I),patch.object(engine.smtplib,'SMTP_SSL',S),patch.object(engine,'tls',return_value=client):
                    i=register(store,dict(name='Work label',fromName='Studio Roma',address='sam@example.test',host='localhost',port=143,smtp='localhost',smtpPort=465,password='demo-only'))
                    self.assertEqual(store.account(i)['name'],'Work label')
                    self.assertEqual(store.account(i)['fromName'],'Studio Roma')
                    bundle=folio.export_settings(store)
                    self.assertEqual(bundle['accounts'][0]['fromName'],'Studio Roma')
                    self.assertFalse(outgoing.sent)
                    self.assertNotIn('demo-only',dumps(store.snapshot()))
                    self.assertEqual(store.account(i)['boxes'][1]['role'],'Sent')
                    self.assertEqual(sync(store,i)['added'],1)
                    self.assertEqual(store.snapshot()['messages'][0]['body'],'Hi Sam!')
                    incoming.flags=b'\\Seen'
                    self.assertEqual(sync(store,i)['added'],0)
                    self.assertFalse(store.snapshot()['messages'][0]['unread'])
                    self.assertEqual(sum(b'BODY.PEEK' in x for x in incoming.events),1)
                    incoming.validity=b'12';incoming.size=3*MIB
                    sync(store,i)
                    messages=store.snapshot()['messages']
                    self.assertEqual(len(messages),1);self.assertEqual(messages[0]['partial'],3*MIB)
                    fetch_body(store,messages[0]['id'])
                    self.assertEqual(store.snapshot()['messages'][0]['body'],'Hi Sam!')
                    # The source view reads the untouched message without changing the cache.
                    self.assertEqual(engine.decoded(engine.original(store,messages[0]['id'])),msg)
                    imported=store.ingest(msg)
                    with self.assertRaises(Problem): engine.original(store,imported)
                    with store.db() as c: c.execute('delete from message where id=?',(imported,))
                    incoming.uids=b''
                    sync(store,i)
                    self.assertEqual(store.snapshot()['messages'],[])
                    self.assertFalse(any(x.startswith((b'SELECT',b'UID STORE',b'EXPUNGE',b'CLOSE')) for x in incoming.events))
                    p=draftdata(i);draft(store,p);deliver(store,p)
                    self.assertEqual(len(outgoing.sent),1)
                    self.assertIn(b'From: Studio Roma <sam@example.test>',outgoing.sent[0])
                    self.assertNotIn(b'Work label',outgoing.sent[0])
                    self.assertNotIn(b'b@example.test',outgoing.sent[0])
                    self.assertEqual(store.snapshot()['messages'][0]['folder'],'Sent')
                    with self.assertRaises(Problem): deliver(store,p)
                    store.forget(i)
                    self.assertEqual(store.snapshot()['messages'],[])
            finally:
                for s in (incoming,outgoing):s.shutdown();s.server_close()
if __name__=='__main__':unittest.main(verbosity=2)
