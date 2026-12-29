"""Gmail, iCloud and private calendar links, without any network."""
import json,tempfile,unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import Mock,patch
from test_update import account
import engine,services,mail_sync,transfer

SECRET='https://calendar.example.test/ical/me/private-abc123/basic.ics'
FEED='''BEGIN:VCALENDAR
VERSION:2.0
X-WR-CALNAME:Lavoro
BEGIN:VEVENT
UID:1
DTSTART;TZID=W. Europe Standard Time:20261207T090000
DTEND;TZID=W. Europe Standard Time:20261207T100000
RRULE:FREQ=WEEKLY;COUNT=3
SUMMARY:Riunione
END:VEVENT
BEGIN:VEVENT
UID:2
DTSTART;VALUE=DATE:20261225
DTEND;VALUE=DATE:20261226
SUMMARY:Natale
END:VEVENT
END:VCALENDAR
'''.replace('\n','\r\n')

class Gmail:
    host='imap.gmail.com'
    capabilities=('IMAP4REV1','MOVE','UIDPLUS')
    def __init__(self):self.calls=[];self.mail=[]
    def list(self):
        return 'OK',[rb'(\HasNoChildren) "/" "INBOX"',rb'(\HasChildren \Noselect) "/" "[Gmail]"',
            rb'(\All \HasNoChildren) "/" "[Gmail]/Tutti i messaggi"',rb'(\Flagged \HasNoChildren) "/" "[Gmail]/Speciali"',
            rb'(\HasNoChildren \Important) "/" "[Gmail]/Importanti"',rb'(\HasNoChildren \Sent) "/" "[Gmail]/Posta inviata"',
            rb'(\HasNoChildren \Trash) "/" "[Gmail]/Cestino"',rb'(\Drafts \HasNoChildren) "/" "[Gmail]/Bozze"',rb'(\HasNoChildren) "/" "Archive"']
    def select(self,name,readonly=False):self.box=name;return 'OK',[]
    def response(self,key):return key,[b'7']
    def append(self,*a):self.calls.append('APPEND');return 'OK',[]
    def uid(self,op,key,*fields):
        self.calls.append((op,)+fields)
        if op=='SEARCH':return 'OK',[b' '.join(str(n+1).encode() for n in range(len(self.mail)))]
        if 'SIZE' in fields[0]:return 'OK',[f'1 (UID {u} FLAGS () RFC822.SIZE 90)'.encode() for u in key.split(',')]
        return 'OK',[(f'1 (UID {key} BODY[]'.encode(),self.mail[int(key)-1])]

def reply(status,body='',location=None):
    r=Mock(status=status);r.getheader.return_value=location;r.read.return_value=body.encode();return r

class Providers(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.s=engine.Store(Path(tmp.name)/'mail.db')
        self.requests=[];self.replies=[]
        def connect(host,port,**kw):
            conn=Mock();conn.request.side_effect=lambda m,path,body=None,headers=None:self.requests.append((host,m,path,headers))
            conn.getresponse.side_effect=lambda:self.replies.pop(0);return conn
        p=patch.object(services,'HTTPSConnection',connect);p.start();self.addCleanup(p.stop)
    def gmail(self,**extra):
        g=Gmail();a=account();a.update(host='imap.gmail.com',port=993,boxes=engine.list_boxes(g),**extra)
        a['selected']=[b['id'] for b in a['boxes']];i=self.s.register(a,'pw');return g,self.s.account(i)
    def test_gmail_folders(self):
        boxes={b['id']:b['role'] for b in engine.list_boxes(Gmail())}
        self.assertEqual(boxes,{'INBOX':'Inbox','[Gmail]/Tutti i messaggi':'Archive','[Gmail]/Posta inviata':'Sent',
            '[Gmail]/Cestino':'Trash','[Gmail]/Bozze':'Drafts','Archive':''})
    def test_archive_leaves_out_inbox(self):
        g,a=self.gmail()
        for box in a['boxes']:engine.scan_folder(self.s,g,a,box)
        searches=[c for c in g.calls if c[0]=='SEARCH']
        self.assertEqual([c for c in searches if 'X-GM-RAW' in c],[('SEARCH','UNDELETED','X-GM-RAW','"-in:inbox -in:sent -in:drafts"')])
        self.assertEqual(len(searches),len(a['boxes']))
    def test_sent_mail_is_not_uploaded_or_repeated(self):
        self.s.progress.begin([]);g,a=self.gmail(twoWay=True);raw=b'Message-ID: <x@demo.test>\r\nSubject: Offer\r\n\r\nText'
        data,_=engine.parse(raw);data.update(folder='Sent');mine=self.s.put(a['id'],'sent','1','key-12345',data,[])
        with self.s.db() as c:
            c.execute('insert into outgoing(acct,key,mid,raw) values(?,?,?,?)',(a['id'],'key-12345','<x@demo.test>',raw))
        mail_sync.sent_copies(self.s,g,a)
        self.assertNotIn('APPEND',g.calls);self.assertEqual(mail_sync.pending_count(self.s),1)
        g.mail=[raw];mail_sync.sent_copies(self.s,g,a)
        self.assertEqual(mail_sync.pending_count(self.s),0)
        self.assertEqual([m['id'] for m in self.s.snapshot()['messages']],[mine])
    def test_read_only_account_shows_sent_mail_once(self):
        g,a=self.gmail();raw=b'Message-ID: <y@demo.test>\r\nSubject: Offer\r\n\r\nText';g.mail=[raw]
        data,_=engine.parse(raw);data.update(folder='Sent');mine=self.s.put(a['id'],'sent','1','key-12345',data,[])
        box=next(b for b in a['boxes'] if b['role']=='Sent');self.s.progress.begin([a['id']])
        for _ in range(2):engine.sync_box(self.s,g,a,box,engine.scan_folder(self.s,g,a,box),self.s.progress,False)
        self.assertEqual([m['id'] for m in self.s.snapshot()['messages']],[mine])
    def test_app_password_spaces(self):
        used=[]
        @contextmanager
        def imap(a,pw):used.append(pw);yield Gmail()
        p=dict(address='me@gmail.com',host='imap.gmail.com',password='abcd efgh\u00a0ijkl mnop')
        with patch.object(engine,'imap',imap):
            engine.register(self.s,p)
            engine.register(self.s,dict(p,address='me@demo.test',host='imap.demo.test',password='abcd efgh ijkl mnop'))
        self.assertEqual(used,['abcdefghijklmnop','abcd efgh ijkl mnop'])
    def test_icloud_calendar_servers(self):
        ok=lambda host,url:services.trusted_url(host,url,url)
        ok('imap.mail.me.com','https://caldav.icloud.com/');ok('imap.mail.me.com','https://p42-caldav.icloud.com:443/1/')
        for host,url in [('imap.demo.test','https://caldav.icloud.com/'),('imap.mail.me.com','https://caldav.icloud.com.demo.test/'),
                         ('imap.mail.me.com','https://x-caldav.icloud.com/'),('imap.mail.me.com','https://p42-caldav.icloud.com:8443/')]:
            with self.assertRaises(services.ApprovalRequired):ok(host,url)
    def test_google_gets_no_password_for_calendars(self):
        self.gmail();services.calendar(self.s,dict(year=2026,month=12,op='refresh'));self.assertEqual(self.requests,[])
    def req(self,op,**kw):return services.calendar(self.s,dict(year=2026,month=12,op=op,**kw))
    def test_calendar_link(self):
        self.replies=[reply(302,location=SECRET),reply(200,FEED)]
        r=self.req('link',url='webcal://start.example.test/a?b=1',name='')
        self.assertEqual([(h,m) for h,m,*_ in self.requests],[('start.example.test','GET'),('calendar.example.test','GET')])
        self.assertTrue(all('Authorization' not in h for *_,h in self.requests))
        self.assertEqual(r['calendars'][0]['name'],'Lavoro');self.assertTrue(r['calendars'][0]['link'])
        self.assertEqual(sorted((e['date'],e['title']) for e in r['events']),
            [('2026-12-07','Riunione'),('2026-12-14','Riunione'),('2026-12-21','Riunione'),('2026-12-25','Natale')])
        # Other months use the same download for a few minutes. Refresh asks again.
        services.calendar(self.s,dict(year=2027,month=1,op='auto'));self.assertEqual(len(self.requests),2)
        self.replies=[reply(404)];bad=self.req('refresh')
        self.assertIn('no longer works',bad['warnings'][0]);self.assertEqual(len(bad['events']),4)
        self.req('delete',id=r['calendars'][0]['id'])
        with self.s.db() as c:self.assertEqual(c.execute("select count(*) from config where k like '%cal:%'").fetchone()[0],0)
    def test_link_stays_private(self):
        self.replies=[reply(200,FEED)]
        with patch.object(services,'protect',lambda raw,inverse=False:raw[::-1]):r=self.req('link',url=SECRET,name='Mine',remember=True)
        self.assertNotIn('private-abc123',json.dumps(r));self.assertEqual(r['calendars'][0]['url'],'https://calendar.example.test')
        with self.s.db() as c:self.assertNotIn('private-abc123',''.join(x[0] for x in c.execute('select v from config')))
        x=transfer.export_settings(self.s);self.assertEqual((x['calendars'],x['omittedCalendars']),([],1))
        # After a restart the remembered link still works. The same link is not added twice.
        self.s.keys.clear();self.s.feeds.clear();self.replies=[reply(200,FEED),reply(200,FEED)]
        with patch.object(services,'protect',lambda raw,inverse=False:raw[::-1]):
            self.assertEqual(self.req('refresh')['warnings'],[])
            self.assertEqual(len(self.req('link',url=SECRET,name='Again',remember=True)['calendars']),1)
    def test_wrong_links(self):
        for url in ['','http://calendar.example.test/a.ics','https://me:pw@calendar.example.test/a.ics','https://calendar.example.test/calendar.html',
                    'https://calendar.example.test/calendar/u/0?cid=abc','https://calendar.example.test/a b','file:///etc/passwd']:
            with self.assertRaises(engine.Problem):self.req('link',url=url,name='')
        self.assertEqual(self.requests,[])
        self.replies=[reply(200,'<!doctype html>')];self.assertRaises(engine.Problem,self.req,'link',url=SECRET,name='')
        self.replies=[reply(302,location='http://calendar.example.test/')];self.assertRaises(engine.Problem,self.req,'link',url=SECRET,name='')
        self.assertEqual(self.req('list')['calendars'],[])

if __name__=='__main__':unittest.main()
