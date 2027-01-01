"""Folio local data and mail adapters. IMAP changes require per-account opt-in. Folder management is explicit."""
import socket, errno, base64, ctypes, email, hashlib, html, imaplib, json, os, re, smtplib, sqlite3, ssl, threading, time, uuid
from contextlib import contextmanager, closing
from email import policy, utils
from email.message import EmailMessage
from email.headerregistry import Address
from email.parser import BytesParser
from html.parser import HTMLParser
from pathlib import Path

imaplib._MAXLINE=max(imaplib._MAXLINE,32*1024*1024)
MIB = 1024**2
MAX = 32*MIB
class Problem(Exception): pass
def check(ok, text):
    if not ok: raise Problem(text)
def encoded(data):
    return base64.b64encode(data).decode('ascii')
def decoded(data):
    return base64.b64decode(data, validate=True)
def dumps(x):
    return json.dumps(x, ensure_ascii=True, separators=(',',':'))
def tls():
    return ssl.create_default_context()
REJECTED='Account rejected. Check the username, password, IMAP access and app-password requirements.'
def err(e):
    if isinstance(e,Problem): return str(e)
    if isinstance(e,ssl.SSLCertVerificationError): return 'TLS certificate check failed. Verify the server name and certificate.'
    if isinstance(e,ssl.SSLEOFError): return 'The secure connection closed unexpectedly.'
    if isinstance(e,ssl.SSLError): return 'Secure connection failed. Check TLS settings and port.'
    if isinstance(e,TimeoutError): return 'Connection timed out while waiting for a response.'
    if isinstance(e,socket.gaierror): return 'Could not resolve the server name. Check DNS and the hostname.'
    if isinstance(e,ConnectionRefusedError): return 'Connection refused. Check the server and port.'
    if isinstance(e,ConnectionError): return 'The connection was interrupted.'
    if isinstance(e,imaplib.IMAP4.readonly): return 'The server switched this folder to read-only mode.'
    if isinstance(e,imaplib.IMAP4.abort): return 'IMAP connection interrupted. Retry sync.'
    if isinstance(e,smtplib.SMTPAuthenticationError): return REJECTED
    # Sign-in failures are reported by imap(). Anything else is a refused command.
    if isinstance(e,imaplib.IMAP4.error): return 'The mail server declined a request. Sync again. If this continues, check the folder in webmail.'
    if isinstance(e,smtplib.SMTPException): return 'SMTP error. Check recipients and server settings. Verify delivery before retrying.'
    if isinstance(e,OSError):
        code=getattr(e,'winerror',None) or e.errno
        if e.errno==errno.ENOSPC:return 'Local storage is full. Free space before syncing again.'
        if isinstance(e,PermissionError):return 'Access denied by the operating system. Check permissions.'
        return 'Operating system error'+(' '+str(code) if code else '')+' ('+type(e).__name__+').'

    return 'Could not complete the operation ('+type(e).__name__+').'
def protect(raw, inverse=False):
    """Use user-scoped Windows DPAPI. There is deliberately no plaintext fallback."""
    check(os.name=='nt','Remembering credentials requires Windows.')
    from ctypes import wintypes as w
    class Blob(ctypes.Structure):
        _fields_=[('size',w.DWORD),('ptr',ctypes.c_void_p)]
    mem=ctypes.create_string_buffer(raw)
    src=Blob(len(raw),ctypes.cast(mem,ctypes.c_void_p))
    dst=Blob()
    dll=ctypes.WinDLL('crypt32',use_last_error=True)
    fn=dll.CryptUnprotectData if inverse else dll.CryptProtectData
    fn.argtypes=[ctypes.POINTER(Blob),ctypes.c_void_p,ctypes.c_void_p,ctypes.c_void_p,ctypes.c_void_p,w.DWORD,ctypes.POINTER(Blob)]
    fn.restype=w.BOOL
    check(fn(ctypes.byref(src),None,None,None,None,1,ctypes.byref(dst)),'Windows could not unlock these credentials. Re-enter your password.')
    try: return ctypes.string_at(dst.ptr,dst.size)
    finally:
        free=ctypes.windll.kernel32.LocalFree
        free.argtypes=[ctypes.c_void_p]
        free.restype=ctypes.c_void_p
        free(dst.ptr)

class Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ignore=0
        self.out=[]
        self.href=''
    def handle_starttag(self,t,attrs):
        if t in ('style','script','head','title'): self.ignore+=1
        if self.ignore: return
        if t in ('div','tr','br','p','li','h1','h2','h3','blockquote'): self.out.append('\n')
        if t=='li': self.out.append('• ')
        if t=='a':
            h=dict(attrs).get('href') or ''
            self.href=h if re.match('^https?://',h,re.I) else ''
    def handle_endtag(self,t):
        if t in ('style','script','head','title'): self.ignore=max(0,self.ignore-1)
        if self.ignore: return
        if t in ('div','p','tr'): self.out.append('\n')
        if t=='td': self.out.append(' ')
        if t=='a' and self.href:
            self.out.append(' <'+self.href+'> ')
            self.href=''
    def handle_data(self,d):
        if not self.ignore: self.out.append(d)
def plain(source):
    p=Text()
    p.feed(source)
    return re.sub('\n{3,}','\n\n','\n'.join(' '.join(t.split()) for t in ''.join(p.out).splitlines())).strip()
def clean(s):
    return ' '.join(str(s or '').split()).replace('\x00','')[:2048]
def safe_name(n):
    v=re.sub(r'[\x00-\x1f<>:"/\\|?*\u202a-\u202e\u2066-\u2069]','_',n).strip(' .')[:180] or 'file'
    if re.search(r'\.(exe|com|bat|cmd|msi|ps1|reg|scr|lnk|url|vbs|js|jar|hta|pif|wsf|cpl|scf|iso|sh|dll|html?|svg)$',v,re.I): v+='.download'
    return v
def field(msg,key):
    try: return clean(msg.get(key,''))
    except Exception: return ''
def parse(raw):
    check(0<len(raw)<=MAX,'Message is empty or over 32 MiB.')
    msg=BytesParser(policy=policy.default).parsebytes(raw)
    subj=field(msg,'Subject')
    sender=field(msg,'From')
    to=field(msg,'To')
    check(sender or subj or to,'No email headers found.')
    try: stamp=int(utils.parsedate_to_datetime(field(msg,'Date')).timestamp())
    except Exception: stamp=int(time.time())
    if not 0<stamp<32503680000: stamp=int(time.time())
    name,addr=utils.parseaddr(sender)
    def text(kind):
        part=msg.get_body(preferencelist=(kind,))
        if part is None: return ''
        try: return part.get_content()
        except Exception: return (part.get_payload(decode=True) or b'').decode('utf-8','replace')
    body=text('plain').strip()
    rich=text('html')
    if not body: body=plain(rich)
    parts=[]
    images={}
    for part in msg.walk():
        if part.get_content_maintype()=='multipart': continue
        fname=part.get_filename()
        cid=field(part,'Content-ID').strip('<>').lower()
        kind=part.get_content_type()
        if cid and kind in ('image/png','image/jpeg','image/webp','image/gif') and 'cid:'+cid in rich.lower():
            image=part.get_payload(decode=True)
            if image and len(image)<=8*MIB:
                images[cid]='data:'+kind+';base64,'+encoded(image)
                continue
        if not (fname or part.is_attachment() or part.get_content_type()=='text/calendar'): continue
        content=part.get_payload(decode=True)
        if content is None and part.get_content_type()=='message/rfc822': content=part.get_payload(0).as_bytes()
        if content is not None:
            parts.append((safe_name(clean(fname or ('Invitation.ics' if part.get_content_type()=='text/calendar' else 'Attachment'))),content))
    refs=re.findall(r'<[^<>\s]+>',field(msg,'References')+' '+field(msg,'In-Reply-To'))
    ids=re.findall(r'<[^<>\s]+>',field(msg,'Message-ID'))
    data=dict(title=subj or '(No subject)',address=addr or sender,name=name or addr or sender or 'Unknown sender',
              recipients=to,cc=field(msg,'Cc'),reply=field(msg,'Reply-To') or addr or sender,body=body.replace('\r\n','\n')[:300000],
              mid=ids[0] if ids else '',refs=list(dict.fromkeys(refs))[-40:],
              automated=field(msg,'Auto-Submitted').lower().split(';')[0].strip() not in ('','no'),
              news=bool(msg.get('List-Unsubscribe') or msg.get('List-Id') or field(msg,'Precedence').lower() in ('bulk','list')),
              stamp=stamp,inline=images,rich=rich[:2000000], files=[[n,len(b)] for n,b in parts])
    return data,parts

def preview_data(m):
    if not m.get('inline') and len(dumps(m))<=1600:return dumps(m)
    result={k:v for k,v in m.items() if k not in ('rich','inline','html','body')}
    result.update(body=m['body'][:1600],lazy=True)
    return dumps(result)

def cache_preview(c,i,m):
    retry=-1 if 'inline' not in m and 'cid:' in m.get('rich','').lower() and not m.get('partial') else m.get('partial',0)
    c.execute('insert or replace into preview(id,summary,retry) values(?,?,?)',(i,preview_data(m),retry))

class Store:
    def __init__(self,path):
        self.path=path
        self.keys={}
        self.feeds={}
        self.organisers={}
        self.update_lock=threading.Lock()
        self.progress=Progress()
        self.sync_queue={}
        self.flushing=None
        self.pending_config={}
        with self.db() as c:
            c.executescript("""
            pragma journal_mode=WAL;
            create table if not exists config(k text primary key, v text);
            create table if not exists account(id integer primary key autoincrement, data text, secret blob);
            create table if not exists message(id integer primary key autoincrement, acct integer references account on delete cascade,
                box text, validity text, uid text, data text, local text default '{}', stamp integer, unique(acct,box,validity,uid));
            create table if not exists part(id integer references message on delete cascade, idx integer, name text, content blob, primary key(id,idx));
            create index if not exists chronology on message(stamp desc);
            create table if not exists preview(id integer primary key references message on delete cascade,summary text,retry integer);
            create trigger if not exists clear_old_preview after update of data on message
                begin delete from preview where id=NEW.id; end;
            create table if not exists delivery(ticket text primary key,status text);
            """)
            c.execute("insert or ignore into account(id,data) values(1,?)",(dumps(dict(name='Local',address='',kind='local')),))
        # Populate compact summaries for old profiles. Never modify original message data.
        with self.db() as c:
            ids=[r[0] for r in c.execute('select m.id from message m where not exists(select 1 from preview p where p.id=m.id)')]
            for j in range(0,len(ids),100):
                group=ids[j:j+100]
                for i,raw in c.execute('select id,data from message where id in ('+','.join('?'*len(group))+')',group):
                    cache_preview(c,i,json.loads(raw))
                c.commit()
        import recovery
        recovery.setup(self)
        import mail_sync
        mail_sync.setup(self)
        import watcher
        watcher.setup(self)
        import assistant
        assistant.setup(self)
        import logos
        logos.setup(self)
        import meaning
        meaning.setup(self)
        self.search_lock=threading.Lock()
        self.people_lock=threading.Lock()
        self.search_index=None
        self.search_cursor=None
    @contextmanager
    def db(self):
        with closing(sqlite3.connect(self.path,timeout=20)) as c:
            c.row_factory=sqlite3.Row
            c.execute('pragma foreign_keys=ON')
            with c: yield c
    def set(self,k,v):
        with self.db() as c:
            c.execute('insert or replace into config values(?,?)',(k,dumps(v)))
    def get(self,k,default=None):
        with self.db() as c:
            r=c.execute('select v from config where k=?',(k,)).fetchone()
            return json.loads(r[0]) if r else default
    def accounts(self):
        with self.db() as c:
            return [dict(json.loads(r['data']),id=r['id'],remember=bool(r['secret']),unlocked=bool(r['secret'] or r['id'] in self.keys)) for r in c.execute('select * from account order by id')]
    def account(self,i):
        a=next((a for a in self.accounts() if a['id']==i),None)
        check(a,'Unknown account.')
        return a
    def password(self,i):
        if i in self.keys: return self.keys[i]
        with self.db() as c:
            r=c.execute('select secret from account where id=?',(i,)).fetchone()
        check(r and r[0],'Open Accounts and re-enter your password for this session.')
        return protect(r[0],True).decode()
    def register(self,a,pw,remember=False,idx=0):
        secret=protect(pw.encode()) if remember else None
        with self.db() as c:
            if idx:
                check(idx!=1 and self.account(idx)['address']==a['address'] and self.account(idx)['host']==a['host'],'Use a new account for a different mailbox.')
                import mail_sync
                mail_sync.configure(c,idx,self.account(idx),a)
                c.execute('update account set data=?,secret=? where id=?',(dumps(a),secret,idx))
            else:
                check(not any(b['address'].lower()==a['address'].lower() and b.get('host')==a['host'] for b in self.accounts()),'Account already exists.')
                idx=c.execute('insert into account(data,secret) values(?,?)',(dumps(a),secret)).lastrowid
        self.set('discovery:'+str(idx),{})
        self.keys[idx]=pw
        return idx
    def forget(self,i):
        with folder_lock,self.edit_lock:
            check(not self.progress.snapshot()['running'],'Wait for sync to finish before removing this account.')
            with self.db() as c:
                check(not c.execute("select 1 from attempts where acct=? and status in ('Preparing','Sending')",(i,)).fetchone(),'Wait for submission to finish.')
            self._forget(i)
    def _forget(self,i):
        check(i>1,'Cannot remove the local mailbox.')
        with self.db() as c: c.execute('delete from account where id=?',(i,))
        with self.db() as c:
            c.execute("delete from config where k=? or k like ? or k like ?",('discovery:'+str(i),'cal:auto'+str(i)+'-%','updated:cal:auto'+str(i)+'-%'))
        self.keys.pop(i,None)
    def detail(self,i):
        m=json.loads(self.row(i)['data'])
        return {k:m[k] for k in ('rich','inline','body','html') if k in m}
    def body_search(self,terms):
        terms=list(dict.fromkeys(t.lower() for t in terms if t))
        check(len(terms)<=100,'Too many search words.')
        import fast
        return fast.body_search(self,terms)
    def put(self,acct,box,validity,uid,m,parts,local=None):
        with self.db() as c:
            c.execute("""insert into message(acct,box,validity,uid,data,stamp,local) values(?,?,?,?,?,?,?)
              on conflict(acct,box,validity,uid) do update set data=excluded.data,stamp=excluded.stamp""",
              (acct,box,validity,str(uid),dumps(m),m['stamp'],dumps(local or {})))
            idx=c.execute('select id from message where acct=? and box=? and validity=? and uid=?',(acct,box,validity,str(uid))).fetchone()[0]
            cache_preview(c,idx,m)
            c.execute('delete from part where id=?',(idx,))
            c.executemany('insert into part values(?,?,?,?)',[(idx,j,n,b) for j,(n,b) in enumerate(parts)])
        return idx
    def ingest(self,raw):
        m,parts=parse(raw)
        m.update(folder='Inbox',unread=True)
        return self.put(1,'local','eml',hashlib.sha256(raw).hexdigest(),m,parts)
    def attachment(self,i,j):
        with self.db() as c:
            r=c.execute('select name,content from part where id=? and idx=?',(i,j)).fetchone()
            check(r,'Attachment unavailable.')
            return r[0],r[1]
    def row(self,i):
        with self.db() as c:
            r=c.execute('select * from message where id=?',(i,)).fetchone()
            check(r,'Message no longer available.')
            return r
    def update(self,i,values):
        return self.update_many([i],values)
    def update_many(self,ids,values):
        check(isinstance(ids,list) and ids and all(type(i) is int and i>0 for i in ids),'Invalid message selection.')
        patch={k:v for k,v in values.items() if k in ('flag','folder','unread','wakeAt','needs','promise','label','pin','muted','trackReply','dismissed','due')}
        if 'due' in patch:
            import reminders
            patch['due']=reminders.clean(patch['due'])
        with self.db() as c:
            c.execute('begin immediate')
            import mail_sync
            queued=False
            for i in dict.fromkeys(ids):
                r=c.execute("""select m.id,m.box,m.local,json_extract(a.data,'$.twoWay') enabled
                    from message m join account a on m.acct=a.id where m.id=?""",(i,)).fetchone()
                check(r,'Message no longer available. Refresh and try again.')
                local=json.loads(r['local'])
                queued=mail_sync.enqueue(c,r,patch,local) or queued
                c.execute('update message set local=? where id=?',(dumps({**local,**patch}),i))
            return queued
    def snapshot(self,compact=False):
        result=[]
        with self.db() as c:
            sql='select id,acct,uid,box,data,local from message order by stamp desc,id desc'
            if compact:sql='select m.id,acct,uid,box,coalesce(p.summary,m.data) as data,local from message m left join preview p on p.id=m.id order by stamp desc,m.id desc'
            for r in c.execute(sql):
                base=json.loads(r['data'])
                patch=json.loads(r['local'])
                if patch.get('wakeAt') and patch['wakeAt']<=time.time()*1000:
                    patch.update(folder='Inbox',wakeAt=0)
                    c.execute('update message set local=? where id=? and local=?',(dumps(patch),r['id'],r['local']))
                result.append({**base,**patch,'acct':r['acct'],'id':r['id'],'key':r['uid'] if r['box']=='draft' else ''})
        return dict(accounts=self.accounts(),messages=result,settings=self.get('settings',{}),windows=os.name=='nt')


def validhost(h):
    h=h.strip()
    check(re.fullmatch(r'[a-zA-Z0-9._-]{1,253}',h),'Enter a server name without a URL or port.')
    return h
def addrlist(s):
    check(not re.search(r'[\r\n\x00]',s),'Invalid address.')
    values=utils.getaddresses([s]) if s.strip() else []
    check(all(re.fullmatch(r'[^@\s<>,;]+@[^@\s<>,;]+',v) and v.isascii() for n,v in values),'Enter valid email addresses separated by commas.')
    return [v for n,v in values]
def quote(s):
    check(not re.search(r'[\r\n\x00]',s),'Invalid mailbox name.')
    return '"'+s.replace('\\','\\\\').replace('"','\\"')+'"'
def displaybox(s):
    def decode(m):
        v=m[1].replace(',','/')
        if not v: return '&'
        try: return base64.b64decode(v+'===').decode('utf-16be')
        except Exception: return m[0]
    return re.sub(r'&([A-Za-z0-9+,]*)-',decode,s)
GMAIL=('imap.gmail.com','imap.googlemail.com')
# Gmail has no archive folder. Archived mail is what All Mail holds beyond these places.
GMAIL_ARCHIVE='"-in:inbox -in:sent -in:drafts"'
def gmail(host):
    return str(host or '').lower() in GMAIL
def list_boxes(cl):
    status,lines=cl.list()
    check(status=='OK','Could not list folders.')
    google=gmail(getattr(cl,'host',''))
    hidden=[]
    boxes={'INBOX':dict(id='INBOX',name='Inbox',role='Inbox')}
    for raw in lines or []:
        if isinstance(raw,tuple): raw=raw[0].rsplit(b' ',1)[0]+b' '+raw[1]
        if not raw: continue
        r=re.match(rb'\(([^)]*)\) ("(?:\\.|[^"])*"|NIL) (.+)',raw)
        if not r: continue
        sep=r[2][1:-1].decode('ascii').replace('\\\\','\\') if r[2]!=b'NIL' else ''
        name=r[3].decode('ascii','replace')
        if name.startswith('"') and name.endswith('"'): name=re.sub(r'\\(.)',r'\1',name[1:-1])
        if name.upper()=='INBOX':
            boxes['INBOX'].update(sep=sep,protected=True)
            continue
        if not name.isascii():continue
        if b'\\noselect' in r[1].lower():
            hidden.append(name);continue
        # Starred and Important only repeat mail that is in other Gmail folders.
        if google and {b'\\flagged',b'\\important'} & set(r[1].lower().split()):continue
        role=next((x for x in ('Sent','Archive','Trash','Drafts') if ('\\'+x.lower()).encode() in r[1].lower().split()),'')
        if google and b'\\all' in r[1].lower().split():role='Archive'
        if not role and not google and name.lower() in ('sent','sent items','posta inviata','sent messages'): role='Sent'
        protected=bool(role or b'\\haschildren' in r[1].lower() or set(r[1].lower().split()) & {b'\\all',b'\\junk',b'\\flagged',b'\\important'} or name.lower() in ('trash','archive','drafts','spam','junk','bozze','cestino','archivio','posta indesiderata'))
        leaf=displaybox(name).lower().split(sep)[-1] if sep else displaybox(name).lower()
        if not role and not google:role={'trash':'Trash','deleted items':'Trash','posta eliminata':'Trash','cestino':'Trash',
              'archive':'Archive','archivio':'Archive','drafts':'Drafts','bozze':'Drafts','sent':'Sent',
              'sent items':'Sent','posta inviata':'Sent','sent messages':'Sent'}.get(leaf,'') if not sep or sep not in name or name.upper().startswith('INBOX'+sep) else ''
        protected=bool(protected or role)
        boxes[name]=dict(id=name,name=displaybox(name),role=role,sep=sep,protected=protected)
    for child in hidden:
        for folder in boxes.values():
            if folder.get('sep') and child.startswith(folder['id']+folder['sep']):folder['protected']=True
    return list(boxes.values())
@contextmanager
def imap(a,pw):
    if a['port']==143:
        try:
            cl=imaplib.IMAP4(a['host'],143,timeout=20)
            try:
                check('STARTTLS' in cl.capabilities,'No STARTTLS.')
                cl.starttls(ssl_context=tls())
            except Exception:
                cl.shutdown()
                raise
        except (Problem,OSError,imaplib.IMAP4.error) as error:
            if isinstance(error,ssl.SSLError): raise
            try:
                cl=imaplib.IMAP4_SSL(a['host'],993,ssl_context=tls(),timeout=20)
                a['actualPort']=993
            except Exception:
                raise Problem('Secure IMAP failed. Check STARTTLS on 143 or implicit TLS on 993. No credentials were sent.') from None
    else:
        cl=imaplib.IMAP4_SSL(a['host'],a['port'],ssl_context=tls(),timeout=30)
    try:
        # LOGIN takes a quoted user name, imaplib quotes the password.
        try:
            if pw.isascii(): cl.login(quote(a['user']),pw)
            else: cl.authenticate('PLAIN',lambda _:('\0'+a['user']+'\0'+pw).encode())
        except imaplib.IMAP4.abort: raise
        except imaplib.IMAP4.error as e: raise Problem(REJECTED) from e
        yield cl
    finally:
        try:
            if not getattr(getattr(cl,'sock',None),'_closed',False):cl.logout()
        except Exception:
            try: cl.shutdown()
            except Exception:pass
def sender_name(value):
    check(isinstance(value,str) and len(value)<=160 and not re.search(r'[\x00-\x1f\x7f]',value),
          'Use a single line of up to 160 characters for the From name.')
    return value.strip()

def register(store,p):
    idx=int(p.get('id',0))
    address=p['address'].strip()
    check(addrlist(address)==[address],'Enter one mailbox address.')
    a=dict(host=validhost(p['host']),port=int(p.get('port') or 993),address=address,user=p.get('user','').strip() or address,
           name=clean(p.get('name')) or address,limit=0 if str(p.get('limit'))=='0' else min(1000,max(10,int(p.get('limit') or 100))),
           allFolders=bool(p.get('allFolders')),autoCal=bool(p.get('autoCal',True)),
           signature=p.get('signature','')[:50000],kind='imap',smtp='',smtpPort=0)
    if p.get('smtp'):
        a.update(smtp=validhost(p['smtp']),smtpPort=int(p.get('smtpPort') or 587))
        check(a['smtpPort'] in (465,587),'Use 465 for TLS or 587 for STARTTLS.')
    check(0<a['port']<65536 and a['user'].isascii(),'Check IMAP port and login.')
    if idx:
        old=store.account(idx)
        check(all(old.get(k)==a[k] for k in ('address','host','port','user')),'Add a separate account to change the server or login.')
        check(old.get('smtp')==a['smtp'] or p.get('password') or not a['smtp'],'Re-enter the password for a new SMTP server.')
    a['fromName']=sender_name(p.get('fromName',old.get('fromName','') if idx else ''))
    pw=p.get('password') or (store.password(idx) if idx else '')
    # Google shows app passwords in four groups. The spaces are not part of them.
    if gmail(a['host']) and re.fullmatch(r'\s*(?:[a-z]{4}\s+){3}[a-z]{4}\s*',pw or ''):pw=re.sub(r'\s','',pw)
    check(pw and not re.search(r'[\r\n\x00]',pw),'Enter a password or app password.')
    with imap(a,pw) as cl: a['boxes']=list_boxes(cl)
    if a['smtp']:
        try:
            with smtp(a,pw) as client: client.noop()
        except Exception as e: raise Problem('IMAP passed. SMTP login failed. '+err(e)+' Clear SMTP to use read-only mail.') from e
    choices=p.get('selected') if idx else ['INBOX']
    a['selected']=[b['id'] for b in a['boxes'] if a['allFolders'] or b['id']=='INBOX' or b['id'] in (choices or [])]
    a['twoWay']=p.get('twoWay') is True
    a['verifiedMoves']=a['twoWay'] and p.get('verifiedMoves') is True
    a['syncDrafts']=a['twoWay'] and p.get('syncDrafts') is True
    if a['twoWay']:
        for b in a['boxes']:
            if b['role'] in ('Archive','Trash','Sent') or b['role']=='Drafts' and a['syncDrafts']:
                if b['id'] not in a['selected']:a['selected'].append(b['id'])
    with folder_lock:
        # A server mutation already in flight must finish before changing
        # write permissions. Persist unrelated preferences immediately.
        remember=p.get('remember',False)
        if idx and store.flushing==idx:
            current=store.account(idx)
            modes=('twoWay','verifiedMoves','syncDrafts')
            if any(bool(current.get(k))!=a[k] for k in modes):
                interim={**a,**{k:bool(current.get(k)) for k in modes}}
                interim['selected']=current['selected']
                store.register(interim,pw,remember,idx)
                store.pending_config[idx]=a
                enqueue_sync(store,[idx])
                return dict(id=idx,pending=True)
        result=store.register(a,pw,remember,idx)
        store.pending_config.pop(result,None)
        if store.progress.snapshot()['running']:enqueue_sync(store,[result])
        return result
def examine(cl,box):
    ok,_=cl.select(quote(box),readonly=True)
    check(ok=='OK','Cannot open folder read-only.')
    val=cl.response('UIDVALIDITY')[1][0]
    check(val and val.isdigit(),'Missing IMAP UID validity. Cache kept unchanged.')
    return val.decode()
def literal(cl,uid,field):
    typ,data=cl.uid('FETCH',str(uid),'(UID BODY.PEEK['+field+'])')
    if typ!='OK': return None
    for r in data:
        if isinstance(r,tuple) and len(r)>1:
            found=re.search(rb'\bUID (\d+)',r[0])
            if not found or int(found[1])==uid: return r[1]
    return None
class Progress:
    """One running job per backend. Snapshots contain counters, never message data."""
    def __init__(self):
        self.guard=threading.RLock()
        self.state=dict(running=False,phase='idle',job='')
        self.halt=threading.Event()  # Folio is quitting: stop at the next safe point and start nothing new.
    def begin(self,ids):
        with self.guard:
            if self.state['running']: return False
            self.started=self.changed=time.monotonic()
            self.duration=None
            self.mean=None
            self.rolling=None
            self.samples=0
            self.state=dict(job=uuid.uuid4().hex,running=True,phase='connecting',
                            account='',folder='',accounts=len(ids),folders=0,scanned=0,
                            folderNumber=0,checked=0,checks=0,total=0,done=0,added=0,
                            written=0,skipped=0,headers=0,bytes=0,alerts=[],finished=0)
            return True
    def step(self,**values):
        with self.guard:
            self.state.update(values)
            self.changed=time.monotonic()
    def inc(self,**values):
        with self.guard:
            self.step(**{k:self.state[k]+v for k,v in values.items()})
    def issue(self,text):
        with self.guard:
            self.step(alerts=self.state['alerts']+[text])
    def item(self,started,size,partial,success):
        with self.guard:
            if success:
                sample=max(0.001,time.monotonic()-started)
                self.samples+=1
                self.mean=(self.mean or 0)+(sample-(self.mean or 0))/self.samples
                self.rolling=sample if self.rolling is None else .85*self.rolling+.15*sample
            self.inc(done=1,added=int(success),skipped=int(not success),
                     headers=int(success and partial),bytes=size)
    def finish(self):
        with self.guard:
            self.duration=time.monotonic()-self.started
            s=self.state
            phase='partial' if s['alerts'] or s['skipped'] or s['done']<s['total'] or self.halt.is_set() else 'complete'
            self.step(running=False,phase=phase,finished=int(time.time()*1000))
    def snapshot(self,compact=False):
        with self.guard:
            s=dict(self.state)
            if not s['job']:return s
            now=time.monotonic()
            s['elapsed']=round(self.duration if self.duration is not None else now-self.started,1)
            s['quiet']=int(now-self.changed) if s['running'] else 0
            s['eta']=None
            left=max(0,s['total']-s['done'])
            if s['running'] and self.samples>=2 and left and s['quiet']<12:
                # Give the latest downloads extra weight but retain the whole-run average.
                seconds=.55*self.mean+.45*self.rolling
                s['eta']=max(1,round(left*seconds))
            return s

def scan_folder(store,cl,a,box):
    import fast
    marker=fast.marker(cl,a,box)
    validity=examine(cl,box['id'])
    archive=gmail(a['host']) and box['role']=='Archive'
    typ,rows=cl.uid('SEARCH',None,'UNDELETED',*(['X-GM-RAW',GMAIL_ARCHIVE] if archive else []))
    check(typ=='OK' and rows and rows[0] is not None,'Could not enumerate mailbox.')
    allids=sorted(int(v) for v in rows[0].split())
    with store.db() as c:
        prev=list(c.execute('select m.id,uid,validity,p.retry from message m left join preview p on p.id=m.id where acct=? and box=?',(a['id'],'imap:'+box['id'])))
    saved={int(r['uid']):r['id'] for r in prev if r['validity']==validity and r['retry']!=-1 and (a['limit'] or not 0<(r['retry'] or 0)<=MAX)}
    targets=(allids[-a['limit']:] if a['limit'] else allids)[::-1]
    if box['role']=='Drafts':
        with store.db() as c:
            own={int(x[0]) for x in c.execute('select uid from mirrors where acct=? and box=? and validity=? and uid!=?',(a['id'],box['id'],validity,''))}
        targets=[uid for uid in targets if uid not in own]
    available=set(allids)
    stale=[(r['id'],) for r in prev if r['validity']!=validity or int(r['uid']) not in available]
    if marker and marker[0]==validity:
        targets=fast.delta(store,cl,a,box,marker,targets,saved)
    else:marker=None
    return (validity,targets,saved,stale,marker)

def sync_box(store,cl,a,box,plan,progress,reselect):
    idx=a['id']
    validity,targets,saved,stale,marker=plan
    if reselect:
        check(examine(cl,box['id'])==validity,'Folder identity changed. Please sync again.')
    budget=40*MIB
    skipped=progress.snapshot()['skipped']
    for offset in range(0,len(targets),100):
        batch=targets[offset:offset+100]
        if progress.halt.is_set():return
        progress.step(phase='checking')
        ok,items=cl.uid('FETCH',','.join(map(str,batch)),'(UID FLAGS RFC822.SIZE)')
        check(ok=='OK','Folder metadata failed to load.')
        meta={}
        for line in items:
            if not isinstance(line,bytes): continue
            uid=re.search(rb'\bUID (\d+)',line)
            size=re.search(rb'RFC822.SIZE (\d+)',line)
            if uid and size: meta[int(uid[1])]=(int(size[1]),imaplib.ParseFlags(line))
        progress.inc(checked=len(batch))
        cached=[saved[uid] for uid in batch if uid in saved]
        with store.db() as c:
            records=dict(c.execute('select id,summary from preview where id in ('+','.join('?'*len(cached))+')',cached)) if cached else {}
            for uid in cached:
                if uid in records:records[uid]=json.loads(records[uid])
        for uid in batch:
            if uid not in meta:
                progress.inc(skipped=1,done=int(uid not in saved))
                continue
            size,flags=meta[uid]
            flags={v.lower() for v in flags}
            patch=dict(unread=b'\\seen' not in flags,flag=b'\\flagged' in flags,answered=b'\\answered' in flags)
            if uid in saved:
                old=records.get(saved[uid])
                if old and any(old.get(k,False if k=='answered' else None)!=v for k,v in patch.items()):
                    with store.db() as c:
                        c.execute('begin immediate')
                        row=c.execute('select data from message where id=?',(saved[uid],)).fetchone()
                        if row:
                            complete={**json.loads(row[0]),**patch}
                            c.execute('update message set data=? where id=?',(dumps(complete),saved[uid]))
                            cache_preview(c,saved[uid],complete)
                continue
            # The next sync continues here. The folder marker is not stored yet.
            if progress.halt.is_set():return
            partial=size>MAX if not a['limit'] else size>2*MIB or size>budget
            progress.step(phase='downloading')
            started=time.monotonic()
            raw=literal(cl,uid,'HEADER' if partial else '')
            if not raw:
                progress.item(started,0,partial,False)
                continue
            budget-=len(raw)
            try: m,parts=parse(raw)
            except Exception:
                progress.item(started,len(raw),partial,False)
                continue
            m.update(**patch,folder=box['role'] or ('box:'+str(idx)+':'+box['id']),partial=size if partial else 0)
            store.put(idx,'imap:'+box['id'],validity,str(uid),m,parts)
            progress.item(started,len(raw),partial,True)
    with store.db() as c:
        c.executemany('delete from message where id=?',stale)
        if box['role']=='Drafts':
            c.execute("""delete from message where acct=? and box=? and json_extract(data,'$.mid') in
                       (select mid from mirrors where acct=?)""",(idx,'imap:'+box['id'],idx))
        if box['role']=='Sent' and gmail(a['host']):
            # Gmail files sent mail by itself. Keep the local copy, with its follow-up, in place of the download.
            for old,new,uid in c.execute("""select l.id,m.id,m.uid from message l join message m on m.acct=l.acct and m.box=?
                    and json_extract(m.data,'$.mid')=json_extract(l.data,'$.mid')
                    where l.acct=? and l.box='sent' and json_extract(l.data,'$.mid')!=''
                    and not exists(select 1 from outgoing where acct=l.acct and key=l.uid)""",('imap:'+box['id'],idx)).fetchall():
                c.execute('delete from message where id=?',(new,))
                c.execute('update message set box=?,validity=?,uid=? where id=?',('imap:'+box['id'],validity,uid,old))
    if marker and progress.snapshot()['skipped']==skipped:
        import fast
        store.set(fast.key(a,box),marker)

def interrupted(e):
    if isinstance(e,imaplib.IMAP4.readonly):return False
    return (isinstance(e,(TimeoutError,ConnectionError,ssl.SSLEOFError,imaplib.IMAP4.abort))
            or isinstance(e,OSError) and e.errno in (errno.ENETRESET,errno.ENETDOWN,errno.ENETUNREACH,
                                                      errno.ENOTCONN,errno.EHOSTUNREACH,errno.ETIMEDOUT))

class ReadSession:
    # Reconnect only for reads. Never replay a write after losing its response.
    def __init__(self,stack,store,a):
        self.stack,self.store,self.a=stack,store,a
        self.client=None
        self.reconnects=0

    def get(self):
        if self.client is None:
            if self.reconnects:
                self.store.progress.step(phase='reconnecting')
                check(self.reconnects<=4,'Several IMAP interruptions. Sync again when the connection is stable.')
            try:
                self.client=self.stack.enter_context(imap(self.a,self.store.password(self.a['id'])))
            except Exception as e:
                if not self.reconnects:raise
                raise Problem('Could not reconnect. '+err(e)) from e
            if self.reconnects and getattr(self.client,'sock',None):
                self.client.sock.settimeout(60)
        return self.client

    def discard(self):
        self.reconnects+=1
        # A timed-out stream cannot safely process another command, even LOGOUT.
        if getattr(self.client,'sock',None):
            try:self.client.shutdown()
            except OSError:pass
        self.client=None
        self.stack.close()

    def scan(self,b):
        for attempt in range(2):
            cl=self.get()
            self.store.progress.step(phase='scanning',folder=b['name'])
            try:return scan_folder(self.store,cl,self.a,b)
            except Exception as e:
                if not interrupted(e):raise
                self.discard()
                if attempt:raise
                # Avoid repeating an optional STATUS or MODSEQ request after a timeout.
                caps=self.a.get('_caps',getattr(cl,'capabilities',()))
                self.a['_caps']=set(caps)-{'CONDSTORE'}

def enqueue_sync(store,ids):
    store.sync_queue.update(dict.fromkeys(ids))
    store.progress.step(queued=list(store.sync_queue))

def flush_current(store,client,a):
    import mail_sync
    idx=a['id']
    with folder_lock:
        if store.progress.halt.is_set():return
        current=store.account(idx)
        if any(bool(current.get(k))!=bool(a.get(k)) for k in ('twoWay','verifiedMoves','syncDrafts')):
            return
        store.flushing=idx
    try:
        mail_sync.flush(store,client,a)
    finally:
        with folder_lock:
            store.flushing=None
            config=store.pending_config.pop(idx,None)
            if config:
                try:
                    store.register(config,store.password(idx),store.account(idx)['remember'],idx)
                except Exception as exc:
                    store.progress.issue('Write settings could not be applied. Review account settings. '+err(exc))

def run_sync(store,ids):
    job=store.progress
    while True:
        try:
            sync_batch(store,ids)
        except Exception as exc:
            job.issue(err(exc))
        with folder_lock:
            if job.halt.is_set():store.sync_queue.clear()
            if not store.sync_queue:
                job.finish()
                return
            ids=list(store.sync_queue)
            store.sync_queue.clear()
            job.step(queued=[],phase='connecting',account='',folder='')
            job.inc(accounts=len(ids))

def sync_batch(store,ids):
    from contextlib import ExitStack
    job=store.progress
    try:
        accounts=[store.account(i) for i in ids]
        job.inc(folders=sum(len(a['selected']) for a in accounts))
        planned=[]
        for a in accounts:
            if job.halt.is_set():break
            job.step(phase='connecting',account=a['name'],folder='')
            entries=[]
            try:
                # Retain a single connection for the usual single-account case.
                with ExitStack() as session:
                    reads=ReadSession(session,store,a)
                    client=reads.get()
                    if a.get('allFolders'):
                        fresh=list_boxes(client)
                        with store.db() as c:
                            c.execute('begin immediate')
                            row=c.execute('select data from account where id=?',(a['id'],)).fetchone()
                            if not row:continue
                            new=json.loads(row[0])
                            if new.get('allFolders'):
                                job.inc(folders=len(fresh)-len(a['selected']))
                                a['boxes']=new['boxes']=fresh
                                a['selected']=new['selected']=[f['id'] for f in fresh]
                                c.execute('update account set data=? where id=?',(dumps(new),a['id']))
                    import mail_sync
                    try:flush_current(store,client,a)
                    except Exception as e:
                        if not interrupted(e):raise
                        job.issue(a['name']+' · Upload interrupted. Check Pending sync and webmail. '+err(e))
                        reads.discard()
                    for b in a['boxes']:
                        if b['id'] not in a['selected']:continue
                        if job.halt.is_set():break
                        job.step(phase='scanning',folder=b['name'])
                        try: plan=reads.scan(b)
                        except Exception as e:
                            job.issue(a['name']+' / '+b['name']+' · Folder scan · '+err(e))
                            if reads.client is None and (reads.reconnects>=4 or not interrupted(e)):
                                raise Problem('Sync stopped for this account. Retry when connected.') from e
                            continue
                        finally: job.inc(scanned=1)
                        validity,targets,saved,stale,marker=plan
                        job.inc(total=sum(uid not in saved for uid in targets),checks=len(targets))
                        entries.append((b,plan))
                    if len(accounts)==1:
                        transfer(store,a,reads,entries,True)
                    elif entries: planned.append((a,entries))
            except Exception as e: job.issue(a['name']+' · '+err(e))
        # Reconnect for each account so a long first download cannot expire later sessions.
        for a,entries in planned:
            if job.halt.is_set():break
            job.step(phase='reconnecting',account=a['name'],folder='')
            try:
                with ExitStack() as session:
                    transfer(store,a,ReadSession(session,store,a),entries,False)
            except Exception as e: job.issue(a['name']+' · '+err(e))
        job.step(phase='finishing')
    except Exception as e: job.issue(err(e))


def transfer(store,a,reads,entries,reuse):
    progress=store.progress
    for b,plan in entries:
        if progress.halt.is_set():return
        client=reads.get()
        progress.inc(folderNumber=1)
        progress.step(phase='checking',folder=b['name'])
        try:
            sync_box(store,client,a,b,plan,progress,
                     not (reuse and len(a['selected'])==1))
        except Exception as e:
            progress.issue(a['name']+' / '+b['name']+' · Reading mail · '+err(e))
            if interrupted(e):reads.discard()

def start_sync(store,ids):
    with folder_lock:return _start_sync(store,ids)

def stop_sync(store,seconds=5):
    """Folio is quitting. Changes on their way to the server finish first. A slow download may be cut off: what is
    already saved stays, and the next sync fetches the rest."""
    job=store.progress
    with folder_lock:job.halt.set()  # No upload starts after this.
    end=time.monotonic()+seconds
    while job.snapshot()['running'] and (store.flushing is not None or time.monotonic()<end):time.sleep(.05)

def _start_sync(store,ids):
    if store.progress.halt.is_set():return store.progress.snapshot()
    ids=list(dict.fromkeys(map(int,ids)))
    enabled={a['id'] for a in store.accounts() if a.get('kind')=='imap' and a['unlocked']}
    check(ids and set(ids)<=enabled,'Select an unlocked account.')
    if store.progress.begin(ids):
        threading.Thread(target=run_sync,args=(store,ids),daemon=True,name='Folio sync').start()
    else:
        enqueue_sync(store,ids)
    return store.progress.snapshot()

def sync(store,idx):
    # Synchronous entry point used by engine tests.
    check(store.progress.begin([idx]),'Sync already in progress.')
    run_sync(store,[idx])
    data=store.progress.snapshot()
    if data['alerts']: raise Problem('; '.join(data['alerts']))
    return dict(added=data['added'],skipped=data['skipped'])

def fetch_body(store,i):
    row=store.row(i)
    old=json.loads(row['data'])
    check(0<old.get('partial',0)<=MAX,'Message exceeds the 32 MiB download limit.')
    a=store.account(row['acct'])
    with imap(a,store.password(a['id'])) as cl:
        check(examine(cl,row['box'][5:])==row['validity'],'The folder changed. Sync again.')
        raw=literal(cl,int(row['uid']),'')
        check(raw,'Message no longer available.')
        data,parts=parse(raw)
        store.put(a['id'],row['box'],row['validity'],row['uid'],{**old,**data,'partial':0},parts)

def original(store,i):
    """The untouched message, read from the server on request. Folio stores only its parsed parts."""
    row=store.row(i)
    check(row['box'].startswith('imap:'),'Folio does not keep the original of imported mail and drafts.')
    check(json.loads(row['data']).get('partial',0)<=MAX,'Message exceeds the 32 MiB download limit.')
    a=store.account(row['acct'])
    with imap(a,store.password(a['id'])) as cl:
        check(examine(cl,row['box'][5:])==row['validity'],'The folder changed. Sync again.')
        raw=literal(cl,int(row['uid']),'')
    check(raw,'Message no longer available.')
    return encoded(raw)

def draft_parts(store,p):
    out=[]
    total=0
    for x in p.get('files',[]):
        if 'id' in x: n,b=store.attachment(int(x['id']),int(x['idx']))
        else: n,b=safe_name(x['name']),decoded(x['data'])
        total+=len(b)
        check(total<=20*MIB,'Attachments exceed 20 MiB in total.')
        out.append((n,b))
    return out
def check_edit(store,p):
    with store.db() as c:
        check(not c.execute("select 1 from delivery where ticket=?",(p['key'],)).fetchone(),
              'This draft has a send attempt. Check Outbox before making a new message.')
        if 'previous' in p:
            old=c.execute("select json_extract(data,'$.revision') from message where box='draft' and uid=?",(p['key'],)).fetchone()
            check(((old[0] or 'legacy') if old else '')==p['previous'],
                  'This draft changed in another window. Copy your edits before reopening it.')

def draft(store,p):
    with store.edit_lock:
        check_edit(store,p)
        return _draft(store,p)

def _draft(store,p):
    a=store.account(int(p['acct']))
    files=draft_parts(store,p)
    check(re.fullmatch('[a-zA-Z0-9-]{8,64}',p['key']),'Invalid draft key.')
    data=dict(mirror=bool(a.get('syncDrafts')),name='Me',address=a['address'],recipients=p['to'],cc=p['cc'],bcc=p['bcc'],title=p['title'],body=p['body'],html=p['html'],
              revision=p.get('revision') or uuid.uuid4().hex,folder='Drafts',stamp=int(time.time()),files=[[n,len(b)] for n,b in files],refs=p.get('refs',[]),mid='')
    row=store.put(a['id'],'draft','1',p['key'],data,files)
    with store.db() as c:
        c.execute("delete from message where box='draft' and uid=? and id!=?",(p['key'],row))
    return row
def build(a,p,files,as_draft=False):
    targets=[] if as_draft else list(dict.fromkeys(addrlist(p['to'])+addrlist(p['cc'])+addrlist(p['bcc'])))
    check(as_draft or targets and p['to'].strip(),'Enter at least one recipient in To.')
    msg=EmailMessage(policy=policy.SMTP)
    # The account label is private. The SMTP envelope always uses the bare mailbox.
    name=sender_name(a.get('fromName',''))
    msg['From']=Address(display_name=name,addr_spec=a['address']) if name else a['address']
    msg['To']=p['to']
    if p['cc']: msg['Cc']=p['cc']
    msg['Subject']=p['title']
    msg['Date']=utils.formatdate(localtime=True)
    msg['Message-ID']=utils.make_msgid(domain=a['address'].split('@')[-1])
    refs=[r for r in p.get('refs',[]) if re.fullmatch(r'<[^<>\s]+>',r)]
    if refs:
        msg['In-Reply-To']=refs[-1]
        msg['References']=' '.join(refs[-25:])
    msg.set_content(p['body'],cte='quoted-printable')
    if p.get('html'):
        images={}
        def inline(match):
            url=match[2]
            if url not in images:
                try: blob=decoded(match[4])
                except Exception:return match[0]
                if not blob or len(blob)>8*MIB:return match[0]
                images[url]=(utils.make_msgid(),match[3].lower(),blob)
            return match[1]+'cid:'+images[url][0][1:-1]+'"'
        markup=re.sub(r'(<img\b[^>]*?\bsrc=")(data:image/(png|jpeg|gif|webp);base64,([A-Za-z0-9+/=]+))"',inline,p['html'],flags=re.I)
        msg.add_alternative('<html><body>'+markup+'</body></html>',subtype='html',cte='quoted-printable')
        part=msg.get_payload()[-1]
        for cid,subtype,blob in images.values():
            part.add_related(blob,maintype='image',subtype=subtype,cid=cid,disposition='inline')
    import mimetypes
    for n,b in files:
        kind=mimetypes.guess_type(n)[0] or 'application/octet-stream'
        major,minor=kind.split('/',1)
        msg.add_attachment(b,maintype=major,subtype=minor,filename=n)
    return msg,targets
@contextmanager
def smtp(a,pw):
    host,port=a['smtp'],a['smtpPort']
    client=smtplib.SMTP_SSL(host,port,context=tls(),timeout=35) if port==465 else smtplib.SMTP(host,port,timeout=35)
    try:
        if port==587:
            client.ehlo()
            client.starttls(context=tls())
            client.ehlo()
        client.login(a['user'],pw)
        yield client
    finally:
        try: client.quit()
        except Exception: client.close()

def deliver(store,p):
    a=store.account(int(p['acct']))
    check(a.get('smtp') and p.get('confirmed') is True,'SMTP is disabled or send was not confirmed.')
    files=draft_parts(store,p)
    msg,targets=build(a,p,files)
    key=p['key']
    pw=store.password(a['id'])
    with store.edit_lock, store.db() as c:
        if 'revision' in p:
            check_edit(store,dict(p,previous=p['revision']))
        check(c.execute('insert or ignore into delivery values(?,?)',(key,'pending')).rowcount,'This draft already has a send attempt. Check Sent before trying again.')
        import recovery
        recovery.record(c,p,'Preparing')
    submitted=False
    try:
        with smtp(a,pw) as client:
            with store.db() as c: recovery.record(c,p,'Sending')
            raw=msg.as_bytes()
            submitted=True
            refused=client.sendmail(a['address'],targets,raw)
        data,_=parse(raw)
        data.update(folder='Sent',unread=False,bcc=p['bcc'])
        i=store.put(a['id'],'sent','1',key,data,files)
        with store.db() as c:
            if a.get('twoWay'):
                c.execute('insert into outgoing(acct,key,mid,raw) values(?,?,?,?)',(a['id'],key,data['mid'],raw))
            recovery.record(c,p,'Partly accepted' if refused else 'Accepted',('Refused: '+', '.join(refused)) if refused else 'Accepted by SMTP')
            c.execute('update delivery set status=? where ticket=?',('accepted',key))
            c.execute("delete from message where acct=? and box='draft' and uid=?",(a['id'],key))
        return dict(id=i,refused=list(refused))
    except Exception as e:
        if not submitted or isinstance(e,(smtplib.SMTPRecipientsRefused,smtplib.SMTPSenderRefused,smtplib.SMTPDataError)):
            with store.db() as c:
                c.execute('delete from delivery where ticket=?',(key,))
                recovery.record(c,p,'Failed', 'Submission failed. Review the saved draft and account settings before retrying.')

            raise
        with store.db() as c: recovery.record(c,p,'Check delivery','Submission interrupted. Verify with the recipient before resending.')
        raise Problem('Delivery status uncertain. Check your mailbox before sending another copy. This draft is locked against retries.') from e


def encode_folder(name):
    def enc(m):
        return '&'+base64.b64encode(m[0].encode('utf-16be')).decode().rstrip('=').replace('/',',')+'-'
    return re.sub(r'[^\x20-\x7e]+',enc,name.replace('&','&-'))

folder_lock=threading.Lock()
def folder_edit(store,p):
    with folder_lock:
        i=int(p['account'])
        a=store.account(i)
        check(a['kind']=='imap' and a['unlocked'],'Unlock the mailbox first.')
        check(not store.progress.snapshot()['running'],'Please wait for mail sync to finish.')
        op=p['action']
        with imap(a,store.password(i)) as cl:
            boxes=list_boxes(cl)
            index={b['id']:b for b in boxes}
            target=p.get('target','')
            check(not target or target in index,'Folder changed. Refresh folders first.')
            b=index.get(target,index['INBOX'])
            sep=b.get('sep','/')
            created=''
            removed=''
            if op=='create':
                name=p['name'].strip()
                check(name and len(name)<=128 and not re.search(r'[\x00-\x1f\x7f*%]',name) and (not sep or sep not in name),'Enter a single folder name without wildcards or separators.')
                check(not target or sep,'This server does not allow subfolders.')
                created=(target+sep if target else '')+encode_folder(name)
                check(created.lower() not in {x.lower() for x in index},'Folder already exists.')
                check(cl.create(quote(created))[0]=='OK','Server declined folder creation.')
            elif op=='delete':
                check(target and not b.get('protected') and not b['role'] and p.get('confirm')==target,'Confirm an unprotected custom folder.')
                check(not sep or not any(x.startswith(target+sep) for x in index),'Remove subfolders first.')
                ok,lines=cl.status(quote(target),'(MESSAGES)')
                check(ok=='OK' and lines and re.search(rb'\(MESSAGES 0\)\s*$',lines[0],re.I),'Only empty folders can be deleted.')
                check(cl.delete(quote(target))[0]=='OK','Server declined folder deletion.')
                removed=target
            else:check(op=='refresh','Invalid action.')
            if op!='refresh':boxes=list_boxes(cl)
        with store.db() as c:
            c.execute('begin immediate')
            row=c.execute('select data from account where id=?',(i,)).fetchone()
            check(row,'Account no longer available.')
            data=json.loads(row[0])
            data['boxes']=boxes
            data['selected']=[f['id'] for f in boxes if data.get('allFolders') or f['id'] in data['selected'] or f['id'] in ('INBOX',created)]
            c.execute('update account set data=? where id=?',(dumps(data),i))
            if removed:c.execute("delete from message where acct=? and box=?",(i,'imap:'+removed))
        return created
