"""Create, change and delete events on a small in-memory CalDAV server."""
import tempfile,unittest
from hashlib import md5
from pathlib import Path
from unittest.mock import Mock,patch
import test_update
import engine,events,services
from test_nine import entry,response

URL='https://cal.example.test/me/work/'
KEY='0f8fad5b-d9cb-469f-a165-70867728950e'
def ics(*lines):return ('\r\n'.join(['BEGIN:VCALENDAR','VERSION:2.0','PRODID:x',*lines,'END:VCALENDAR',''])).encode()
def vevent(*lines):return ['BEGIN:VEVENT','UID:other','DTSTAMP:20270101T000000Z',*lines,'END:VEVENT']

class Events(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.s=engine.Store(Path(tmp.name)/'db');self.files={};self.log=[];self.refuse=0;self.etags=True;self.lose=False;self.auto=False;self.mails=[]
        def connect(host,port,**kw):
            conn=Mock();out=[]
            def request(method,path,body=None,headers=None):
                self.log.append((host,method,path,headers));out[:]=[self.serve(method,path,body,headers)]
                if self.lose and method=='PUT':self.lose=False;raise TimeoutError()
            conn.request.side_effect=request;conn.getresponse.side_effect=lambda:out[0]
            return conn
        for m in (services,events):
            p=patch.object(m,'HTTPSConnection',connect);p.start();self.addCleanup(p.stop)
        self.c=self.req('add',url=URL,user='me',password='pw',name='Work')['calendars'][0]['id'];self.log.clear()
    def serve(self,method,path,body,headers):
        def reply(status,raw=b'',tag=''):
            r=Mock(status=status);r.read.return_value=raw;r.getheader.side_effect=lambda k:tag if k==('DAV' if method=='OPTIONS' else 'ETag') and (self.etags or method=='OPTIONS') else None;return r
        tag=lambda:'"'+md5(self.files[path]).hexdigest()+'"' if path in self.files else ''
        if method=='REPORT':
            from xml.sax.saxutils import escape
            return reply(207,('<multistatus xmlns="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav">'+''.join(f'<response><href>{k}</href><propstat><prop><c:calendar-data>{escape(v.decode())}</c:calendar-data></prop></propstat></response>' for k,v in self.files.items())+'</multistatus>').encode())
        if method=='OPTIONS':return reply(200,b'','1, calendar-access'+(', calendar-auto-schedule' if self.auto else ''))
        if method=='PROPFIND':
            prop='<current-user-principal><href>/people/me/</href></current-user-principal>' if path=='/me/work/' else '<c:calendar-user-address-set><href>/people/me/</href><href>mailto:other@example.test</href><href preferred="1">mailto:Me@example.test</href></c:calendar-user-address-set>'
            return reply(207,f'<multistatus xmlns="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav"><response><propstat><prop>{prop}</prop></propstat></response></multistatus>'.encode())
        if self.refuse and method!='GET':return reply(self.refuse)
        if headers.get('If-None-Match')=='*' and path in self.files or headers.get('If-Match',tag())!=tag():return reply(412)
        if method=='GET':return reply(200,self.files[path],tag()) if path in self.files else reply(404)
        if method=='PUT':self.files[path]=body;return reply(201)
        return reply(204) if self.files.pop(path,None) else reply(404)
    def req(self,op,**k):return services.calendar(self.s,dict(year=2027,month=3,op=op,**k))
    def new(self,**k):return self.req('eventSave',**{**dict(id=self.c,key=KEY,title='Riunione',place='Sala 2',notes='Uno\nDue',allDay=False,start='2027-03-10T09:30',end='2027-03-10T10:15'),**k})
    def test_create_change_delete(self):
        e=self.new()['events'][0];self.assertEqual((e['date'],e['time'],e['title'],e['place']),('2027-03-10','09:30','Riunione','Sala 2'))
        d=self.req('eventRead',id=self.c,href=e['href']);self.assertEqual((d['notes'],d['end'],d['repeats'],d['guests'],d['mine']),('Uno\nDue','2027-03-10T10:15',False,[],True))
        edit=dict(id=self.c,href=e['href'],mark=d['mark'],title='Fiera',allDay=True,start='2027-03-11',end='2027-03-12')
        self.assertEqual([(x['date'],x['time'],x['title']) for x in self.req('eventSave',**edit)['events']],[('2027-03-11','','Fiera'),('2027-03-12','','Fiera')])
        # The first copy is out of date now. Neither an edit nor a delete may use it.
        for op in ('eventSave','eventDelete'):
            with self.assertRaisesRegex(engine.Problem,'changed in the meantime'):self.req(op,**edit)
        d=self.req('eventRead',id=self.c,href=e['href']);self.assertEqual(self.req('eventDelete',id=self.c,href=e['href'],mark=d['mark'])['events'],[]);self.assertEqual(self.files,{})
        self.assertTrue(all(h=='cal.example.test' for h,*_ in self.log))
    def test_lost_answer_does_not_make_two_events(self):
        self.lose=True
        with self.assertRaises(OSError):self.new()
        self.assertEqual([e['title'] for e in self.new(title='Riunione 2')['events']],['Riunione 2'])
    def test_change_between_reading_and_writing(self):
        href=self.new()['events'][0]['href'];d=self.req('eventRead',id=self.c,href=href);real=events.load
        def load(*a):
            r=real(*a);self.files[href]=self.files[href].replace(b'Riunione',b'Telefono');return r
        with patch.object(events,'load',load),self.assertRaisesRegex(engine.Problem,'changed in the meantime'):
            self.req('eventSave',id=self.c,href=href,mark=d['mark'],title='Mia',start=d['start'],end=d['end'])
        self.assertIn(b'Telefono',self.files[href])
    def test_server_without_version_marks(self):
        self.etags=False;href=self.new()['events'][0]['href'];d=self.req('eventRead',id=self.c,href=href)
        self.files[href]=self.files[href].replace(b'Riunione',b'Telefono')
        with self.assertRaisesRegex(engine.Problem,'changed in the meantime'):self.req('eventDelete',id=self.c,href=href,mark=d['mark'])
    def test_series(self):
        self.files['/me/work/s.ics']=ics(*vevent('DTSTART:20270301T080000Z','DTEND:20270301T090000Z','RRULE:FREQ=WEEKLY;COUNT=3','SUMMARY:Corso','BEGIN:VALARM','ACTION:DISPLAY','DESCRIPTION:Sveglia','TRIGGER:-PT15M','END:VALARM'),
            *vevent('RECURRENCE-ID:20270308T080000Z','DTSTART:20270308T100000Z','DTEND:20270308T110000Z','SUMMARY:Speciale'))
        d={**self.req('eventRead',id=self.c,href='/me/work/s.ics'),'id':self.c};del d['guests'];self.assertTrue(d['repeats'])
        with self.assertRaisesRegex(engine.Problem,'repeating'):self.req('eventSave',**{**d,'end':'2027-03-01T23:00'})
        r=self.req('eventSave',**{**d,'title':'Yoga'});self.assertEqual([e['title'] for e in r['events'] if e['href'].endswith('s.ics')],['Yoga','Speciale','Yoga'])
        self.assertIn(b'TRIGGER:-PT15M',self.files['/me/work/s.ics'])
    def link(self,smtp='smtp.example.test'):
        # The calendar belongs to a mail account that can send.
        cals=self.s.get('cal');cals[self.c]['linked']=2;self.s.set('cal',cals)
        a=dict(id=2,address='me@example.test',user='me',smtp=smtp,smtpPort=587,fromName='Rossi, Ada')
        class Client:
            def __enter__(c):return c
            def __exit__(c,*a):pass
            def sendmail(c,sender,to,raw):
                self.mails.append((sender,to,raw));return {}
        for p in (patch.object(self.s,'account',lambda i:a),patch.object(self.s,'password',lambda i:'pw'),patch.object(events,'smtp',lambda a,pw:Client())):
            p.start();self.addCleanup(p.stop)
    def sent(self):
        import email,icalendar
        from email import policy
        out=[]
        for sender,to,raw in self.mails:
            m=email.message_from_bytes(raw,policy=policy.default);part=next(x for x in m.walk() if x.get_content_type()=='text/calendar')
            cal=icalendar.Calendar.from_ical(part.get_content());e=cal.walk('VEVENT')[0]
            self.assertEqual(part.get_param('method'),str(cal['METHOD']));self.assertEqual(sender,'me@example.test')
            self.assertEqual(next(x for x in m.walk() if x.get_filename()=='invite.ics').get_payload(decode=True),cal.to_ical())
            out.append((str(cal['METHOD']),to,m['Subject'],int(e.get('SEQUENCE',0)),e))
        self.mails.clear();return out
    def test_folio_sends_the_invitations(self):
        self.link();r=self.new(guests='Ada <ada@example.test>, bob@example.test, ME@example.test');self.assertEqual(r['notice'],'')
        (method,to,subject,_,e),=self.sent();self.assertEqual((method,to,subject),('REQUEST',['ada@example.test','bob@example.test'],'Invitation: Riunione'))
        self.assertEqual((str(e['ORGANIZER']),str(e['ORGANIZER'].params['CN'])),('mailto:me@example.test','Rossi, Ada'))
        href=r['events'][0]['href'];self.assertNotIn(b'METHOD',self.files[href])
        d={**self.req('eventRead',id=self.c,href=href),'id':self.c};self.assertEqual((d['mine'],d['sends'],[g['address'] for g in d['guests']]),(True,'mail',['ada@example.test','bob@example.test']))
        # Ada accepts. A new title keeps the answer. A new time asks again. Bob is replaced by Cleo.
        self.files[href]=self.files[href].replace(b'CN=Ada;PARTSTAT=NEEDS-ACTION',b'CN=Ada;PARTSTAT=ACCEPTED');d['mark']=self.req('eventRead',id=self.c,href=href)['mark']
        self.req('eventSave',**{**d,'title':'Fiera','guests':'ada@example.test, cleo@example.test'})
        a,b=self.sent();self.assertEqual((a[0],a[1],a[2],b[0],b[1],b[2]),('REQUEST',['ada@example.test','cleo@example.test'],'Updated: Fiera','CANCEL',['bob@example.test'],'Cancelled: Fiera'))
        self.assertEqual((a[3],b[3],str(b[4]['STATUS'])),(1,1,'CANCELLED'))
        d={**self.req('eventRead',id=self.c,href=href),'id':self.c};self.assertEqual([g['answer'] for g in d['guests']],['ACCEPTED','NEEDS-ACTION'])
        self.req('eventSave',**{**d,'end':'2027-03-10T11:00','guests':'ada@example.test, cleo@example.test'});self.sent()
        d={**self.req('eventRead',id=self.c,href=href),'id':self.c};self.assertEqual([(g['name'],g['answer']) for g in d['guests']],[('Ada','NEEDS-ACTION'),('','NEEDS-ACTION')])
        self.req('eventDelete',**d);(m,to,_,n,_),=self.sent();self.assertEqual((m,to,n),('CANCEL',['ada@example.test','cleo@example.test'],3));self.assertEqual(self.files,{})
    def test_event_is_kept_when_the_mail_fails(self):
        self.link()
        with patch.object(events,'smtp',side_effect=TimeoutError()):r=self.new(guests='ada@example.test')
        self.assertIn('may not have been sent',r['notice']);self.assertEqual(len(r['events']),1);self.assertEqual(self.mails,[])
    def test_the_calendar_server_sends_the_invitations(self):
        self.auto=True;r=self.new(guests='ada@example.test');href=r['events'][0]['href'];self.assertEqual(self.mails,[])
        self.assertIn(b'ORGANIZER:mailto:me@example.test',self.files[href])
        # Some servers store the organiser under another name, and note failures beside a guest.
        self.files[href]=self.files[href].replace(b'ORGANIZER:mailto:me@example.test',b'ORGANIZER;CN=Me:/people/me/')
        d={**self.req('eventRead',id=self.c,href=href),'id':self.c};self.assertEqual((d['mine'],d['sends'],d['organiser']),(True,'server','Me'))
        real=events.load
        def load(*a):
            if b'SCHEDULE-STATUS' not in self.files[href]:self.files[href]=self.files[href].replace(b'PARTSTAT=NEEDS-ACTION',b'PARTSTAT=NEEDS-ACTION;SCHEDULE-STATUS="5.1"')
            return real(*a)
        with patch.object(events,'load',load):
            d['mark']=self.req('eventRead',id=self.c,href=href)['mark'];r=self.req('eventSave',**{**d,'guests':'ada@example.test'})
        self.assertIn('could not invite: ada@example.test',r['notice']);self.assertEqual(self.mails,[])
    def test_only_the_organiser_changes_an_event_with_guests(self):
        self.link();self.files['/me/work/g.ics']=ics(*vevent('DTSTART:20270309T080000Z','DURATION:PT30M','SUMMARY:Invito','ORGANIZER;CN=Boss:mailto:boss@example.test','ATTENDEE:mailto:me@example.test','ATTENDEE;PARTSTAT=DECLINED:mailto:ada@example.test'))
        d={**self.req('eventRead',id=self.c,href='/me/work/g.ics'),'id':self.c};self.assertEqual((d['mine'],d['organiser'],[g['answer'] for g in d['guests']]),(False,'Boss',['DECLINED']))
        for op in ('eventSave','eventDelete'):
            with self.assertRaisesRegex(engine.Problem,'organiser'):self.req(op,**{**d,'guests':''})
        self.files['/me/work/r.ics']=ics(*vevent('DTSTART:20270309T080000Z','DURATION:PT30M','SUMMARY:Serie','RRULE:FREQ=DAILY;COUNT=2','ORGANIZER:mailto:me@example.test','ATTENDEE:mailto:ada@example.test'))
        d={**self.req('eventRead',id=self.c,href='/me/work/r.ics'),'id':self.c}
        for op in ('eventSave','eventDelete'):
            with self.assertRaisesRegex(engine.Problem,'repeating event that has guests'):self.req(op,**{**d,'guests':'ada@example.test'})
        self.assertEqual(self.mails,[])
    def test_guests_need_a_way_to_send_and_valid_addresses(self):
        with self.assertRaisesRegex(engine.Problem,'cannot invite'):self.new(guests='ada@example.test')
        self.link()
        for bad in ('ada','ada@example.test\nBcc: x@example.test',', '.join(f'g{i}@example.test' for i in range(101))):
            with self.assertRaises(engine.Problem):self.new(guests=bad)
        self.assertEqual((self.files,self.mails),({},[]))
        self.new(guests='me@example.test');self.assertEqual(self.mails,[]);self.assertNotIn(b'ATTENDEE',next(iter(self.files.values())))
    def test_stays_in_its_calendar(self):
        for href in ('https://other.example.test/me/private/a.ics','/me/work/../private/a.ics','/me/work/%2e%2e/private/a.ics','/me/workshop/a.ics','/me/work/',''):
            with self.assertRaisesRegex(engine.Problem,'not in this calendar'):self.req('eventRead',id=self.c,href=href)
        self.assertEqual(self.log,[])
        with self.assertRaises(engine.Problem):self.new(key='../../x')
    def test_refusals(self):
        for k in (dict(title=' '),dict(end='2027-03-10T09:00'),dict(start='soon'),dict(title='x'*301),dict(id='gone')):
            with self.assertRaises(engine.Problem):self.new(**k)
        self.assertEqual(self.log,[])
        for status,text in ((403,'does not allow'),(401,'password'),(507,'full'),(500,'HTTP 500')):
            self.refuse=status
            with self.assertRaisesRegex(engine.Problem,text):self.new()
        self.assertEqual(self.files,{})
    def test_read_only_calendars_are_recognised(self):
        rights=lambda *x:'<current-user-privilege-set>'+''.join(f'<privilege><{n}/></privilege>' for n in x)+'</current-user-privilege-set></prop>'
        from xml.etree import ElementTree
        xml=''.join(entry(n).replace('</prop>',r) for n,r in (('A',rights('read')),('B',rights('read','write-content')),('C','</prop>')))
        root=ElementTree.fromstring(response(207,xml).read())
        got=services.collections(dict(host='cal.example.test',user='me',id=2,name='Me'),URL,root,[])
        self.assertEqual({c['name']:events.writable(c) for c in got},{'A':False,'B':True,'C':True})
        self.assertFalse(events.writable(dict(kind='link')))

if __name__=='__main__':unittest.main()
