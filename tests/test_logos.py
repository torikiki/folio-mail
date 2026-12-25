"""Sender icons with fictional sites. No request leaves the test."""
import struct
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import engine, logos

def png(w=64,h=64):
    return b'\x89PNG\r\n\x1a\n'+b'\0\0\0\rIHDR'+struct.pack('>II',w,h)+b'\x08\x06\0\0\0'+b'\0'*20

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
