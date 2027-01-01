"""IMAP write-back. Operation identity always includes account, folder, UIDVALIDITY and UID."""
import json,re,time,uuid,sqlite3
from email import policy
from email.parser import BytesHeaderParser
import engine
from engine import check,Problem,dumps,quote,cache_preview,err

def setup(s):
    with s.db() as c:
        c.executescript("""
        create table if not exists pending(id integer references message on delete cascade, field text, value text, ticket text, primary key(id,field));
        create table if not exists move_attempt(id integer primary key references message on delete cascade, target text);
        create table if not exists outgoing(acct integer references account on delete cascade, key text, mid text, raw blob,
          attempted integer default 0, primary key(acct,key));
        create table if not exists mirrors(acct integer references account on delete cascade, key text, revision text,
          box text, validity text, uid text, mid text, primary key(acct,key,revision));
        create table if not exists changed(seq integer primary key autoincrement,id integer unique);
        create trigger if not exists added12 after insert on message begin delete from changed where id=new.id; insert into changed(id) values(new.id); end;
        create trigger if not exists edited12 after update on message begin delete from changed where id=new.id; insert into changed(id) values(new.id); end;
        create trigger if not exists removed12 after delete on message begin delete from changed where id=old.id; insert into changed(id) values(old.id); end;
        """)
        c.execute('delete from changed where seq<(select max(seq)-100000 from changed)')
    s.instance=uuid.uuid4().hex

def configure(c,i,old,a):
    if old.get('twoWay')!=a.get('twoWay',False):
        c.execute('delete from pending where id in (select id from message where acct=?)',(i,))
        if a.get('twoWay'):
            # No historical actions are uploaded. Preserve older local folder organization.
            c.execute("""update message set local=json_remove(local,'$.unread','$.flag') where acct=?
             and box like 'imap:%' and (json_type(local,'$.unread') is not null or json_type(local,'$.flag') is not null)""",(i,))
        else:
            c.execute('delete from outgoing where acct=?',(i,))
    if old.get('syncDrafts') and not a.get('syncDrafts'):
        c.execute('delete from mirrors where acct=?',(i,))
        c.execute("update message set data=json_remove(data,'$.mirror') where acct=? and box='draft'",(i,))

def enqueue(c,r,patch,local):
    if not r['box'].startswith('imap:') or not r['enabled']:return False
    queued=False
    for field in ('unread','flag','folder'):
        if field not in patch:continue
        value=patch[field]
        if field=='folder':
            if local.get('folder')=='Snoozed' and value=='Inbox':continue
            if value not in ('Archive','Inbox','Trash') and not str(value).startswith('box:'):continue
        elif type(value)!=bool:continue
        c.execute('insert or replace into pending values(?,?,?,?)',(r['id'],field,dumps(value),uuid.uuid4().hex))
        queued=True
    return queued

def pending_count(s):
    with s.db() as c:
        return c.execute('select count(*) from pending').fetchone()[0]+c.execute('select count(*) from outgoing').fetchone()[0]

def select(cl,name,write=False,expected=None):
    if not write:
        v=engine.examine(cl,name)
    else:
        check(cl.select(quote(name),readonly=False)[0]=='OK','Folder is not writable.')
        x=cl.response('UIDVALIDITY')[1][0]
        check(x and x.isdigit(),'Missing folder identity. No changes written.')
        v=x.decode()
    check(expected is None or expected==v,'Server rebuilt the folder. Old actions cannot be applied.')
    return v

def destination(a,role):
    if role.startswith('box:'):
        prefix='box:'+str(a['id'])+':'
        check(role.startswith(prefix),'Select a folder in the same mailbox.')
        name=role[len(prefix):]
        check(name in a['selected'] and any(b['id']==name and not b['role'] for b in a['boxes']),'Destination is no longer a selected folder.')
        return name
    dest=[b['id'] for b in a['boxes'] if b.get('role')==role]
    check(len(dest)==1 and dest[0] in a['selected'],'No unique synced '+role+' folder. Refresh folders and check Accounts.')
    return dest[0]

def ack(s,r,target=None,mapping=None):
    with s.db() as c:
        c.execute('begin immediate')
        row=c.execute('select * from message where id=?',(r['id'],)).fetchone()
        if not row:return
        local=json.loads(row['local'])
        field=r['field']
        value=json.loads(r['value'])
        data=json.loads(row['data'])
        if c.execute('delete from pending where ticket=?',(r['ticket'],)).rowcount and local.get(field)==value:
            local.pop(field,None)
        if target and target!=row['box'][5:]:
            if not mapping:
                # The destination UID is unknown. Reconcile from both server folders.
                c.execute('delete from message where id=?',(r['id'],))
                return
            c.execute('delete from move_attempt where id=?',(r['id'],))
            c.execute('update message set box=?,validity=?,uid=? where id=?',('imap:'+target,*mapping,r['id']))
        data[field]=value
        c.execute('update message set data=?,local=? where id=?',(dumps(data),dumps(local),r['id']))
        cache_preview(c,r['id'],data)

REVIEW_MOVE='A previous move may have copied mail. Check both folders in webmail and review Pending sync. No automatic repeat.'

def copy_mapping(cl,uid):
    lines=cl.response('COPYUID')[1]
    if not lines or len(lines)!=1 or not lines[0]:return
    values=lines[0].split()
    if (len(values)==3 and values[1]==uid.encode() and
        all(re.fullmatch(rb'[1-9][0-9]{0,9}',v) and int(v)<=4294967295 for v in values)):
        return values[0].decode(),values[2].decode()

def message_size(cl,uid):
    ok,rows=cl.uid('FETCH',uid,'(UID FLAGS RFC822.SIZE)')
    check(ok=='OK','Could not check the message.')
    for line in rows:
        if not isinstance(line,bytes):continue
        found=re.search(rb'\bUID (\d+)\b',line,re.I)
        size=re.search(rb'\bRFC822.SIZE (\d+)\b',line,re.I)
        if found and found[1]==uid.encode() and size and re.search(rb'\bFLAGS \(',line):
            if b'\\deleted' not in {f.lower() for f in engine.imaplib.ParseFlags(line)}:
                return int(size[1])

def verified_move(s,cl,r,target):
    # Source is selected read-write and its UIDVALIDITY has already been checked.
    uid=r['uid']
    size=message_size(cl,uid)
    check(size is not None,'Could not verify the source message. No copy attempted.')
    cl.response('COPYUID')
    with s.db() as c:
        c.execute('begin immediate')
        check(c.execute('select 1 from pending where ticket=?',(r['ticket'],)).fetchone(),'Move changed. Sync again.')
        # Commit before COPY. Losing any reply must never cause another automatic COPY.
        check(c.execute('insert or ignore into move_attempt values(?,?)',(r['id'],target)).rowcount,REVIEW_MOVE)
    ok,_=cl.uid('COPY',uid,quote(target))
    if ok=='NO':
        with s.db() as c:c.execute('delete from move_attempt where id=?',(r['id'],))
        raise Problem('Server refused the copy. Original left in place.')
    check(ok=='OK',REVIEW_MOVE)
    mapping=copy_mapping(cl,uid)
    check(mapping,'No exact COPYUID received. Original left in place. '+REVIEW_MOVE)
    select(cl,target,False,mapping[0])
    check(message_size(cl,mapping[1])==size,'Destination check failed. Original left in place. '+REVIEW_MOVE)
    select(cl,r['box'][5:],True,r['validity'])
    check(message_size(cl,uid)==size,'Source changed. '+REVIEW_MOVE)
    with s.db() as c:
        check(c.execute('select 1 from pending where ticket=?',(r['ticket'],)).fetchone(),REVIEW_MOVE)
    check(cl.uid('STORE',uid,'+FLAGS.SILENT',r'(\Deleted)')[0]=='OK',REVIEW_MOVE)
    check(cl.uid('EXPUNGE',uid)[0]=='OK',REVIEW_MOVE)
    return mapping

def upload_actions(s,cl,a,caps):
    with s.db() as c:
        rows=c.execute("""select p.*,m.box,m.validity,m.uid from pending p join message m on m.id=p.id
             where m.acct=? order by m.box,p.id,p.field='folder'""",(a['id'],)).fetchall()
    active=None
    blocked=set()
    for r in rows:
        if s.progress.halt.is_set():return
        with s.db() as c:
            if not c.execute('select 1 from pending where ticket=?',(r['ticket'],)).fetchone():continue
        name=r['box'][5:]
        uid=r['uid']
        check(uid.isdigit() and int(uid)>0,'Invalid message identifier.')
        if (name,r['validity']) in blocked:continue
        if active!=(name,r['validity']):
            try:select(cl,name,True,r['validity'])
            except Problem as ex:
                active=None
                blocked.add((name,r['validity']))
                if name+' · '+str(ex) not in s.progress.snapshot()['alerts']:s.progress.issue(name+' · '+str(ex))
                continue
            active=(name,r['validity'])
        field=r['field']
        val=json.loads(r['value'])
        try:
            if field=='folder':
                target=destination(a,val)
                mapping=None
                if name!=target:
                    with s.db() as c:
                        check(not c.execute('select 1 from move_attempt where id=?',(r['id'],)).fetchone(),REVIEW_MOVE)
                    if 'MOVE' in caps or 'IMAP4REV2' in caps:
                        cl.response('COPYUID')
                        check(cl.uid('MOVE',uid,quote(target))[0]=='OK','Server declined move to '+val+'.')
                        mapping=copy_mapping(cl,uid)
                    else:
                        check('UIDPLUS' in caps,a['name']+' · No MOVE or UIDPLUS. No copy or deletion attempted. Use Settings → Pending sync to keep the move local or cancel it.')
                        check(a.get('verifiedMoves'),a['name']+' · No MOVE. Review Pending sync, then enable verified moves in Accounts to use UIDPLUS. No copy or deletion attempted.')
                        active=None  # The verification opens another folder, including on failure.
                        mapping=verified_move(s,cl,r,target)
                ack(s,r,target,mapping)
            else:
                add=val if field=='flag' else not val
                flag=r'(\Flagged)' if field=='flag' else r'(\Seen)'
                check(cl.uid('STORE',uid,('+' if add else '-')+'FLAGS.SILENT',flag)[0]=='OK','Server declined the flag change.')
                ack(s,r)
            s.progress.inc(written=1)
        except Problem as ex:
            if str(ex) not in s.progress.snapshot()['alerts']:s.progress.issue(str(ex))

def matches(cl,mid):
    # SEARCH is a substring match. Confirm the full header before accepting a hit.
    ok,rows=cl.uid('SEARCH',None,'UNDELETED','HEADER','Message-ID',quote(mid))
    check(ok=='OK' and rows and rows[0] is not None,'Could not verify the server copy.')
    result=[]
    for uid in rows[0].split():
        check(uid.isdigit(),'Invalid server message identifier.')
        raw=engine.literal(cl,int(uid),'HEADER')
        check(raw,'Could not read the server copy.')
        h=BytesHeaderParser(policy=policy.default).parsebytes(raw)
        if str(h.get('Message-ID','')).strip()==mid:result.append(uid.decode())
    return result

def sent_copies(s,cl,a):
    with s.db() as c:
        keys=c.execute('select key,mid,attempted from outgoing where acct=?',(a['id'],)).fetchall()
    if not keys:return
    name=destination(a,'Sent')
    validity=select(cl,name)
    for key,mid,attempted in keys:
        if s.progress.halt.is_set():return
        found=matches(cl,mid)
        # Gmail files sent mail by itself, sometimes a little later. Never upload a second copy.
        if not found and engine.gmail(a['host']):continue
        if not found:
            check(not attempted,'Sent copy unverified. Check webmail. No second upload or SMTP retry was attempted.')
            with s.db() as c:
                row=c.execute('select raw from outgoing where acct=? and key=?',(a['id'],key)).fetchone()
                if not row:continue
                c.execute('update outgoing set attempted=1 where acct=? and key=?',(a['id'],key))
            ok,_=cl.append(quote(name),r'(\Seen)',None,row[0])
            if ok!='OK':
                with s.db() as c:c.execute('update outgoing set attempted=0 where acct=? and key=?',(a['id'],key))
                raise Problem('Sent copy rejected by IMAP. SMTP submission is separate.')
            found=matches(cl,mid)
        check(found,'Sent copy not yet visible. Will check again without resending.')
        with s.db() as c:
            c.execute('begin immediate')
            if c.execute('select 1 from message where acct=? and box=? and validity=? and uid=?',(a['id'],'imap:'+name,validity,found[0])).fetchone():
                c.execute("delete from message where acct=? and box='sent' and uid=?",(a['id'],key))
            else:
                c.execute("update message set box=?,validity=?,uid=? where acct=? and box='sent' and uid=?",('imap:'+name,validity,found[0],a['id'],key))
            c.execute('delete from outgoing where acct=? and key=?',(a['id'],key))
        s.progress.inc(written=1)

def draft_copy(s,cl,a,name,validity,key):
    # Snapshot all parts in the same read transaction. No network calls under a DB lock.
    with s.db() as c:
        c.execute('begin')
        r=c.execute("select id,data from message where acct=? and box='draft' and uid=?",(a['id'],key)).fetchone()
        versions=c.execute('select * from mirrors where acct=? and key=?',(a['id'],key)).fetchall()
        d=json.loads(r['data']) if r else {}
        if r and not d.get('mirror'):return
        if r and c.execute('select 1 from delivery where ticket=?',(key,)).fetchone():return
        rev=d.get('revision')
        current=next((v for v in versions if v['revision']==rev),None)
        if r and not current:
            files=[tuple(x) for x in c.execute('select name,content from part where id=? order by idx',(r['id'],))]
    if r and not current:
        p=dict(d,to=d['recipients'])
        msg,_=engine.build(a,p,files,as_draft=True)
        mid='<folio-'+uuid.uuid4().hex+'@'+a['address'].split('@')[-1]+'>'
        msg.replace_header('Message-ID',mid)
        if d['bcc']:msg['Bcc']=d['bcc']
        raw=msg.as_bytes()
        with s.db() as c:c.execute("insert into mirrors values(?,?,?,?,?,'',?)",(a['id'],key,rev,name,validity,mid))
        ok,_=cl.append(quote(name),r'(\Draft \Seen)',None,raw)
        if ok!='OK':
            with s.db() as c:c.execute('delete from mirrors where mid=?',(mid,))
            raise Problem('Server rejected a draft. The local draft is safe.')
        with s.db() as c:current=c.execute('select * from mirrors where mid=?',(mid,)).fetchone()
    if current and not current['uid']:
        check(current['box']==name and current['validity']==validity,'Draft folder changed. Review webmail.')
        found=matches(cl,current['mid'])
        check(len(found)==1,'Draft upload uncertain. Verify in webmail. No duplicate upload attempted.')
        with s.db() as c:c.execute('update mirrors set uid=? where mid=?',(found[0],current['mid']))
        s.progress.inc(written=1)
    for old in versions:
        if old['revision']==rev:continue
        check(old['box']==name and old['validity']==validity,'Old draft identity changed. Check webmail.')
        uid=old['uid']
        check(uid.isdigit(),'Unverified older draft. Review webmail.')
        found=matches(cl,old['mid'])
        if uid in found:
            # Remove only a known immutable UID from a previous Folio upload.
            check(cl.uid('STORE',uid,'+FLAGS.SILENT',r'(\Deleted)')[0]=='OK','Cannot retire old draft.')
            check(cl.uid('EXPUNGE',uid)[0]=='OK','Could not finish replacing the previous draft.')
        with s.db() as c:c.execute('delete from mirrors where mid=?',(old['mid'],))

def drafts(s,cl,a,caps):
    if not a.get('syncDrafts'):return
    with s.db() as c:
        keys=[x[0] for x in c.execute("""select uid from message where acct=? and box='draft' and json_extract(data,'$.mirror')=1
             union select key from mirrors where acct=?""",(a['id'],a['id']))]
    if not keys:return
    check('UIDPLUS' in caps or 'IMAP4REV2' in caps,'Draft copies require UIDPLUS. Drafts remain local.')
    name=destination(a,'Drafts')
    validity=select(cl,name,True)
    for key in keys:
        if s.progress.halt.is_set():return
        try:draft_copy(s,cl,a,name,validity,key)
        except Problem as e:s.progress.issue(str(e))

def flush(s,cl,a):
    if not a.get('twoWay'):return
    caps={str(x).upper() for x in getattr(cl,'capabilities',())}
    # Many servers advertise MOVE/UIDPLUS only after login.
    if hasattr(cl,'capability'):
        ok,lines=cl.capability()
        if ok=='OK' and lines and lines[0]:caps.update(lines[0].decode('ascii','ignore').upper().split())
    a['_caps']=caps
    for fn in (lambda:upload_actions(s,cl,a,caps),lambda:sent_copies(s,cl,a),lambda:drafts(s,cl,a,caps)):
        try:fn()
        except Problem as e:s.progress.issue(a['name']+' · '+str(e))

def review(s):
    with s.db() as c:
        rows=[dict(r) for r in c.execute("""select m.acct,substr(m.box,6) source,json_extract(m.data,'$.title') title,
            p.ticket,p.field,p.value,x.target attemptedTarget from pending p join message m on m.id=p.id
            left join move_attempt x on x.id=p.id and p.field='folder' order by p.rowid limit 100""")]
        for row in rows:
            row['value']=json.loads(row['value'])
            row['source']=engine.displaybox(row['source'])
            if row['attemptedTarget']:row['attemptedTarget']=engine.displaybox(row['attemptedTarget'])
        for r in c.execute("""select o.acct,a.title,o.attempted from outgoing o left join attempts a on a.ticket=o.key limit 100"""):
            rows.append(dict(acct=r['acct'],title=r['title'],field='Sent',value='Checking server' if r['attempted'] else 'Awaiting upload'))
    return rows

def cancel(s,ticket,keep_local=False):
    with engine.folder_lock,s.db() as c:
        check(not s.progress.snapshot()['running'],'Wait for the current sync to finish.')
        c.execute('begin immediate')
        r=c.execute('select m.id,m.local,p.field,p.value from pending p join message m on m.id=p.id where p.ticket=?',(ticket,)).fetchone()
        check(r,'This change is no longer pending. Refresh the list.')
        local=json.loads(r['local'])
        if keep_local:
            check(r['field']=='folder' and local.get('folder')==json.loads(r['value']),'Only pending folder moves can be kept local.')
        elif local.get(r['field'])==json.loads(r['value']):local.pop(r['field'],None)
        if r['field']=='folder':c.execute('delete from move_attempt where id=?',(r['id'],))
        c.execute('update message set local=? where id=?',(dumps(local),r['id']))
        c.execute('delete from pending where ticket=?',(ticket,))
