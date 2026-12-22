import unittest,tempfile
from pathlib import Path
from unittest.mock import patch,Mock
from test_update import account
import engine,services

def response(status,xml='',location=None):
    r=Mock(status=status)
    r.getheader.return_value=location
    r.read.return_value=('<multistatus xmlns="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav">'+xml+'</multistatus>').encode()
    return r

def entry(name,kind='VEVENT'):
    return f'<response><href>/dav/me/{name}/</href><propstat><prop><displayname>{name}</displayname><resourcetype><c:calendar/></resourcetype><c:supported-calendar-component-set><c:comp name="{kind}"/></c:supported-calendar-component-set></prop></propstat></response>'

class Nine(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store=engine.Store(Path(tmp.name)/'db')
        self.i=self.store.register(account(),'demo-secret')
        self.server='calendar.demo.test'
        self.redirect=response(302,location='https://'+self.server+'/dav/')
        self.tree=response(207,entry('Work')+entry('Team')+entry('Tasks','VTODO'))
        self.calls=[]
        self.connections=[]
        self.responses=[]
        def connect(host,port,**kwargs):
            self.connections.append((host,port))
            conn=Mock()
            conn.request.side_effect=lambda method,path,body,headers:self.calls.append((host,method,path,'Authorization' in headers))
            conn.getresponse.side_effect=lambda:self.responses.pop(0)
            return conn
        p=patch.object(services,'HTTPSConnection',connect)
        p.start()
        self.addCleanup(p.stop)
    def req(self,op,server=None):
        return services.calendar(self.store,dict(year=2026,month=12,id=self.i,op=op,server=server or self.server))
    def test_redirect(self):
        self.responses=[response(401),self.redirect]
        self.assertEqual(self.req('auto')['servers'][0]['status'],'pending')
        self.assertTrue(all(c[0]=='imap.demo.test' for c in self.calls))
        self.assertRaises(engine.Problem,self.req,'approve','unexpected.test')
        self.assertEqual(self.req('decline')['servers'][0]['status'],'declined')
        self.responses=[self.redirect,response(401),response(207,'<c:calendar-home-set><href>/home/</href></c:calendar-home-set>'),self.tree,response(207),response(207)]
        data=self.req('approve')
        self.assertEqual(data['warnings'],[])
        self.assertEqual(len(data['calendars']),2)
        self.assertEqual(self.calls[3],(self.server,'PROPFIND','/dav/',False))
        self.assertEqual(self.calls[4],(self.server,'PROPFIND','/dav/',True))
        self.assertEqual(len([c for c in self.calls if c[1]=='REPORT' and c[0]==self.server]),2)
        self.assertEqual(self.req('auto')['servers'][0]['status'],'approved')
        self.assertFalse(self.req('revoke')['calendars'])
        self.responses=[self.redirect]
        self.assertEqual(self.req('auto')['servers'][0]['status'],'pending')
    def test_zimbra(self):
        self.responses=[response(404),response(401),self.tree,response(207),response(207)]
        data=self.req('auto')
        self.assertEqual([c['name'] for c in data['calendars']],['Work','Team'])
        self.assertEqual(self.calls[1][2],'/dav/me1%40demo.test/')
    def test_next_host(self):
        self.responses=[self.redirect,self.redirect,response(307,location='https://other.demo.test/login')]
        self.req('auto')
        data=self.req('approve')
        self.assertEqual(data['servers'][-1]['server'],'other.demo.test')
        self.assertFalse(any(c[0]=='other.demo.test' for c in self.calls))
    def test_invalid_urls(self):
        for url in ['http://calendar.demo.test','https://user@calendar.demo.test','https://calendar.demo.test:0/','https://calendar.demo.test:65536','https://calendar.demo.test:abc/','ftp://calendar.demo.test/','https://a@b.test/','https://a.test/\nHeader']:
            with self.assertRaises(engine.Problem) as e:
                services.trusted_url('imap.demo.test','https://imap.demo.test/',url)
            self.assertNotIsInstance(e.exception,services.ApprovalRequired)
    def test_eventi_retry_approval_exact_port_and_query(self):
        self.store.set('discovery:'+str(self.i),dict(next=9999999999,allowed=[self.server],warning='Eventi · Unsupported calendar address. Use HTTPS on port 443.'))
        dest=self.server+':8443'
        link=response(302,location='https://'+dest+'/service?mode=caldav')
        tree=response(207,entry('Eventi').replace('/dav/me/Eventi/','/dav/me/Eventi/?view=work&amp;lang=it'))
        self.responses=[link,link,response(401),response(404),tree,response(207)]
        data=self.req('auto')
        self.assertEqual(data['servers'][-1]['server'],dest)
        self.assertEqual(self.connections,[('imap.demo.test',443)])
        self.assertRaises(engine.Problem,self.req,'approve',self.server)
        result=self.req('approve',dest)
        self.assertFalse(result['warnings'])
        self.assertEqual(result['calendars'][0]['name'],'Eventi')
        self.assertNotIn('?view',str(result))
        self.assertEqual(self.connections[2:],[(self.server,8443)]*4)
        self.assertEqual(self.calls[2:],[(self.server,'PROPFIND','/service?mode=caldav',False),
            (self.server,'PROPFIND','/service?mode=caldav',True),
            (self.server,'PROPFIND','/dav/me1%40demo.test/',False),
            (self.server,'REPORT','/dav/me/Eventi/?view=work&lang=it',True)])
    def test_upgrade_legacy_links_and_encode_paths(self):
        self.responses=[response(302,location='http://imap.demo.test:80/dav/'),response(404),
            response(207,entry('Eventi').replace('/dav/me/Eventi/','http://imap.demo.test/dav/Attività di oggi/#work')),response(207)]
        data=self.req('auto')
        self.assertEqual(data['warnings'],[])
        self.assertEqual(self.connections,[('imap.demo.test',443)]*4)
        self.assertEqual(self.calls[-1][2],'/dav/Attivit%C3%A0%20di%20oggi/')
    def test_same_host_new_port_requires_consent(self):
        self.responses=[response(302,location='https://imap.demo.test:8443/calendar')]
        self.assertEqual(self.req('auto')['servers'][0]['server'],'imap.demo.test:8443')
        self.assertEqual(len(self.connections),1)
    def test_http_new_host_never_contacted_without_consent(self):
        self.responses=[response(302,location='http://other.demo.test:80/?a=private')]
        result=self.req('auto')
        self.assertEqual(result['servers'][0]['server'],'other.demo.test')
        self.assertNotIn('private',str(result))
        self.assertEqual(len(self.connections),1)
