"""Sender icons with fictional sites. No request leaves the test."""
import shutil
import ssl
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import engine, logos

def png(w=64,h=64):
    return b'\x89PNG\r\n\x1a\n'+b'\0\0\0\rIHDR'+struct.pack('>II',w,h)+b'\x08\x06\0\0\0'+b'\0'*20

class Site(BaseHTTPRequestHandler):
    def log_message(self,*a): pass
    def do_GET(self):
        self.server.seen.append((self.path,dict(self.headers)))
        if self.path=='/':
            self.send_response(302)
            self.send_header('Location','/home')
            self.end_headers()
            return
        self.send_response(200)
        self.end_headers()
        if not self.headers['Host'].startswith('slow'):
            self.wfile.write(b'<link rel="apple-touch-icon" href="/touch.png">' if self.path=='/home' else png(180,180))
            return
        try:
            for _ in range(100):
                self.wfile.write(b'x')
                self.wfile.flush()
                time.sleep(.1)
        except OSError: pass

class Logos(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store=engine.Store(Path(tmp.name)/'synthetic.db')

    def allow(self,on=True): self.store.set('settings',dict(appearance=dict(logos=on)))

    def test_only_the_main_company_domain(self):
        for host,expected in [('shop.example','shop.example'),('id-8f3a.mail.shop.example','shop.example'),('news.shop.co.uk','shop.co.uk'),
                              ('Bücher.example','xn--bcher-kva.example'),('gmail.com',''),('yahoo.co.uk',''),('mail.hotmail.it',''),('libero.it',''),
                              ('localhost',''),('10.0.0.1',''),('a b.example',''),('x/../y.example',''),('',''),('.example','')]:
            self.assertEqual(logos.site(host),expected,host)

    def test_private_addresses_are_refused(self):
        def answer(*ips): return patch.object(logos.socket,'getaddrinfo',return_value=[(0,0,0,'',(ip,443)) for ip in ips])
        for ip in ('127.0.0.1','10.1.2.3','192.168.1.1','169.254.169.254','::1','fe80::1','::ffff:127.0.0.1','100.64.0.1','0.0.0.0'):
            with answer(ip),self.assertRaises(OSError): logos.public('shop.example')
        with answer('192.168.1.1','93.184.216.34'): self.assertEqual(logos.public('shop.example'),'93.184.216.34')
        with patch.object(logos,'Connection',side_effect=AssertionError('connected')):
            for url in ('http://shop.example/','https://shop.example:8443/','https://a:b@shop.example/','file:///etc/passwd','data:image/png,x'):
                self.assertEqual(logos.get(url,9,time.monotonic()+5)[1],b'')

    @unittest.skipUnless(shutil.which('openssl'),'TLS fixture requires openssl')
    def test_real_connection(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        key,cert=tmp.name+'/k.pem',tmp.name+'/c.pem'
        subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1','-subj','/CN=shop.example','-addext',
                        'subjectAltName=DNS:shop.example,DNS:slow.example','-keyout',key,'-out',cert],check=True,capture_output=True)
        ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(cert,key)
        web=ThreadingHTTPServer(('127.0.0.1',0),Site)
        web.seen=[]
        web.socket=ctx.wrap_socket(web.socket,server_side=True)
        web.handle_error=lambda *a: None
        threading.Thread(target=web.serve_forever,daemon=True).start()
        self.addCleanup(web.server_close)
        self.addCleanup(web.shutdown)
        with patch.object(logos,'PORT',web.server_address[1]),patch.object(logos,'public',return_value='127.0.0.1'):
            with self.assertRaises(OSError): logos.find('shop.example')  # Unknown certificate.
            self.assertEqual(web.seen,[])
            with patch.object(logos,'tls',lambda: ssl.create_default_context(cafile=cert)):
                self.assertEqual(logos.find('shop.example'),('image/png',png(180,180),True))
                self.assertEqual([path for path,_ in web.seen],['/','/home','/touch.png'])
                self.assertFalse({'Cookie','Referer'}&set(web.seen[-1][1]))
                with self.assertRaises(OSError): logos.find('other.example')  # Wrong name.
                began=time.monotonic()
                with patch.object(logos,'BUDGET',1),self.assertRaises(OSError): logos.find('slow.example')
                self.assertLess(time.monotonic()-began,3)

    def test_images_are_checked(self):
        for data,expected in [(png(),'image/png'),(png(9000,9000),''),(png(1,1),''),(b'<html>no</html>',''),(b'',''),(png()+b'\0'*logos.IMAGE,''),
                              (b'<svg xmlns="http://www.w3.org/2000/svg"/>','image/svg+xml'),(b'<?xml version="1.0"?><!DOCTYPE svg [<!ENTITY a "b">]><svg/>','')]:
            self.assertEqual(logos.kind(data),expected)
        def ico(image): return b'\0\0\1\0\1\0'+b'\x20\x20\0\0\1\0\x20\0'+struct.pack('<II',len(image),22)+image
        self.assertEqual(logos.kind(ico(png(32,32))),'image/x-icon');self.assertEqual(logos.kind(ico(png(20000,20000))),'')

    def test_best_icon_on_the_page(self):
        page=b'<head><link rel="icon" sizes="16x16" href="/small.png"><link rel=apple-touch-icon href="img/touch.png"></head>'
        asked=[]
        def get(url,limit,until):
            asked.append(url)
            return url,{'https://shop.example/':page,'https://shop.example/img/touch.png':png(180,180)}.get(url,b'')
        with patch.object(logos,'get',get): self.assertEqual(logos.find('shop.example'),('image/png',png(180,180),True))
        self.assertEqual(asked,['https://shop.example/','https://shop.example/img/touch.png'])
        with patch.object(logos,'get',return_value=('https://shop.example/',b'')): self.assertIsNone(logos.find('shop.example'))
        with patch.object(logos,'get',side_effect=OSError()),self.assertRaises(OSError): logos.find('shop.example')

    def test_setting_and_cache(self):
        hosts=['mail.shop.example','shop.example','gmail.com']
        with patch.object(logos,'find',return_value=('image/png',png(),True)) as find:
            self.assertEqual(logos.logos(self.store,hosts),{});self.allow(False)
            self.assertEqual(logos.logos(self.store,hosts),{});self.assertEqual(find.call_count,0)
            self.allow()
            for _ in range(2):
                found=logos.logos(self.store,hosts)
                self.assertTrue(found['mail.shop.example']['src'].startswith('data:image/png;base64,'));self.assertIsNone(found['gmail.com'])
            find.assert_called_once_with('shop.example')
        # An icon outlives an outage. A failed first try is repeated later, not at once.
        with self.store.db() as c: c.execute('update logo set expires=0')
        with patch.object(logos,'find',side_effect=OSError()) as find:
            for _ in range(2):
                self.assertTrue(logos.logos(self.store,hosts)['shop.example']);self.assertIsNone(logos.logos(self.store,['new.example'])['new.example'])
            self.assertEqual(find.call_count,2)
        with self.assertRaises(engine.Problem): logos.logos(self.store,['a.example']*17)

if __name__=='__main__': unittest.main()
