"""Optional sender icons, read from the sender's own website and kept in the profile.

Off by default: a website can see this computer's IP address. Only the main domain is asked,
once, so an address made for one recipient cannot report anything. An icon is not proof of identity."""
import ipaddress, re, socket, struct, threading, time
from html.parser import HTMLParser
from http.client import HTTPSConnection, HTTPException
from urllib.parse import urljoin, urlsplit
from engine import check, encoded, tls

PORT = 443
BUDGET = 8              # Seconds for one website, all requests together.
PAGE = 256*1024
IMAGE = 160*1024
FOUND, MISSING, OFFLINE = 90*86400, 21*86400, 6*3600
slots = threading.Semaphore(4)

# Mailbox providers. Their users are people, not the provider.
BRANDS = set('gmail googlemail hotmail outlook live msn yahoo ymail rocketmail icloud aol gmx proton protonmail tutanota yandex'.split())
PERSONAL = set("""me.com mac.com pm.me hey.com mail.com email.com fastmail.com tuta.io tuta.com web.de freenet.de t-online.de mail.ru
    zoho.com libero.it virgilio.it tiscali.it alice.it tim.it tin.it inwind.it iol.it email.it pec.it legalmail.it
    orange.fr wanadoo.fr free.fr laposte.net sfr.fr bluewin.ch comcast.net att.net verizon.net btinternet.com sky.com
    qq.com 163.com 126.com""".split())
SECOND = set('co com net org gov edu ac ne or go gob gouv mil sch ltd plc me nhs'.split())

def site(host):
    """The registrable domain of a company address, or nothing for people and unusable names."""
    try: host=str(host).strip().rstrip('.').encode('idna').decode().lower()
    except UnicodeError: return ''
    labels=host.split('.')
    if len(host)>253 or len(labels)<2 or not all(re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?',x) for x in labels): return ''
    if labels[-1].isdigit(): return ''
    size=3 if len(labels)>2 and len(labels[-1])==2 and labels[-2] in SECOND else 2
    host='.'.join(labels[-size:])
    return '' if host in PERSONAL or labels[-size] in BRANDS else host

def public(host):
    """Resolve once and connect to that address, so a name cannot lead into the local network."""
    for info in socket.getaddrinfo(host,443,type=socket.SOCK_STREAM):
        ip=ipaddress.ip_address(info[4][0])
        ip=getattr(ip,'ipv4_mapped',None) or ip
        if ip.is_global and not ip.is_multicast: return str(ip)
    raise OSError('No public address.')

class Connection(HTTPSConnection):
    line=None
    def connect(self):
        self.sock=socket.create_connection((public(self.host),PORT),self.timeout)
        self.sock=self.line=self._context.wrap_socket(self.sock,server_hostname=self.host)
    def cut(self):
        # The response keeps its own reference, so closing the socket would not end a slow read.
        try:
            if self.line: self.line.shutdown(socket.SHUT_RDWR)
        except OSError: pass

def get(url,limit,until):
    """Read one HTTPS address, following a few redirects. Returns (final address, content or nothing)."""
    for _ in range(4):
        u=urlsplit(url)
        left=until-time.monotonic()
        if u.scheme!='https' or not u.hostname or u.username or u.port not in (None,443): return url,b''
        if left<=0: raise TimeoutError()
        conn=Connection(u.hostname,443,context=tls(),timeout=min(4,left))
        # A server that sends one byte at a time must not hold the slot.
        stop=threading.Timer(left,conn.cut)
        stop.daemon=True
        stop.start()
        try:
            conn.request('GET',(u.path or '/')+('?'+u.query if u.query else ''),headers={'User-Agent':'Mozilla/5.0','Accept':'*/*','Accept-Encoding':'identity'})
            res=conn.getresponse()
            if res.status in (301,302,303,307,308):
                url=urljoin(url,res.getheader('Location') or '')
                continue
            if res.status==429 or res.status>=500: raise OSError('Website busy.')
            if res.status!=200: return url,b''
            data=res.read(limit+1)
            if time.monotonic()>=until: raise TimeoutError()
            return url,data
        except (AttributeError,ValueError) as e: raise OSError('Connection closed.') from e
        finally:
            stop.cancel()
            conn.close()
    return url,b''

class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.found=[]
    def handle_starttag(self,tag,attrs):
        a={k:v or '' for k,v in attrs}
        rel=a.get('rel','').lower().split()
        if tag!='link' or not a.get('href'): return
        touch='apple-touch-icon' in rel or 'apple-touch-icon-precomposed' in rel
        if not touch and 'icon' not in rel: return
        size=max([int(x) for x in re.findall(r'(\d{1,4})x',a.get('sizes','').lower())] or [180 if touch else 0])
        self.found.append((touch,size,a['href'].strip()))

def kind(data):
    """Accept small images that browsers show without running anything. Check the real size first."""
    if not data or len(data)>IMAGE: return ''
    def png(d): return d[:8]==b'\x89PNG\r\n\x1a\n' and len(d)>33 and all(16<=n<=1024 for n in struct.unpack('>II',d[16:24]))
    if png(data): return 'image/png'
    if data[:6] in (b'GIF87a',b'GIF89a') and all(16<=n<=1024 for n in struct.unpack('<HH',data[6:10])): return 'image/gif'
    if data[:4]==b'\0\0\1\0' and len(data)>=22:
        count=struct.unpack('<H',data[4:6])[0]
        if not 1<=count<=32 or len(data)<6+16*count: return ''
        for i in range(count):
            size,start=struct.unpack('<II',data[14+16*i:22+16*i])
            image=data[start:start+size]
            if image[:4]==b'\x89PNG' and not png(image): return ''
        return 'image/x-icon'
    head=data[:2000].lstrip(b'\xef\xbb\xbf \t\r\n').lower()
    if head.startswith((b'<svg',b'<?xml',b'<!--')) and b'<svg' in head and b'<!entity' not in data.lower(): return 'image/svg+xml'
    return ''

def find(domain):
    """Returns (kind, image, fills its tile), or nothing when the site has no usable icon."""
    until=time.monotonic()+BUDGET
    base,page,failed='https://'+domain+'/',b'',False
    for start in (base,'https://www.'+domain+'/'):
        try:
            base,page=get(start,PAGE,until)
            if page: break
        except (OSError,HTTPException,ValueError): failed=True
    links=Links()
    try: links.feed(page[:PAGE].decode('utf-8','replace'))
    except (ValueError,AssertionError): pass
    # Large icons first. Touch icons are drawn to fill their tile.
    ranked=sorted(links.found,key=lambda x:(not x[0],-min(x[1],256)))[:3]
    tries=[(touch,urljoin(base,href)) for touch,_,href in ranked]
    if not any(touch for touch,_ in tries): tries.append((True,urljoin(base,'/apple-touch-icon.png')))
    tries.append((False,urljoin(base,'/favicon.ico')))
    for touch,url in dict((u,(t,u)) for t,u in tries).values():
        try: _,data=get(url,IMAGE,until)
        except (OSError,HTTPException,ValueError):
            failed=True
            continue
        mime=kind(data)
        if mime: return mime,data,touch
    # Only a complete answer means that there is no icon.
    if failed: raise OSError('Website unavailable.')
    return None

def setup(store):
    with store.db() as c:
        c.execute('create table if not exists logo(domain text primary key,kind text,data blob,fill integer,expires integer)')

def enabled(store):
    return store.get('settings',{}).get('appearance',{}).get('logos') is True

def lookup(store,domain):
    with store.db() as c: row=c.execute('select * from logo where domain=?',(domain,)).fetchone()
    now=int(time.time())
    if row and row['expires']>now: return row
    with slots:
        if not enabled(store): return None
        try: result,keep=find(domain),FOUND
        except (OSError,HTTPException): result,keep=None,OFFLINE
        else:
            if not result: keep=MISSING
    with store.db() as c:
        # A site that is down keeps the icon it had.
        if not result and row and row['kind']: c.execute('update logo set expires=? where domain=?',(now+keep,domain))
        else: c.execute('insert or replace into logo values(?,?,?,?,?)',(domain,*(result or ('',b'',False)),now+keep))
        return c.execute('select * from logo where domain=?',(domain,)).fetchone()

def logos(store,hosts):
    check(isinstance(hosts,list) and len(hosts)<=16 and all(isinstance(h,str) and len(h)<=253 for h in hosts),'Invalid sender list.')
    if not enabled(store): return {}
    names={h:site(h) for h in hosts}
    found={}
    def work(domain):
        try: found[domain]=lookup(store,domain)
        except Exception: found[domain]=None
    threads=[threading.Thread(target=work,args=(d,),daemon=True) for d in set(names.values()) if d]
    for t in threads: t.start()
    for t in threads: t.join()
    result={}
    for host,domain in names.items():
        row=found.get(domain)
        result[host]=dict(src='data:'+row['kind']+';base64,'+encoded(row['data']),fill=bool(row['fill'])) if row and row['kind'] else None
    return result
