"""Change feed and conservative CONDSTORE optimization."""
import re,imaplib,json,time,os,sqlite3
from engine import dumps
import mail_sync

def marker(cl,a,box):
    caps=a.get('_caps',getattr(cl,'capabilities',()))
    if 'CONDSTORE' not in caps:return
    try:
        ok,lines=cl.status(mail_sync.quote(box['id']),'(UIDVALIDITY HIGHESTMODSEQ)')
        if ok!='OK':return
        line=lines[0] or b''
        v=re.search(rb'UIDVALIDITY (\d+)',line,re.I)
        n=re.search(rb'HIGHESTMODSEQ (\d+)',line,re.I)
        if v and n and int(n[1]):return [v[1].decode(),int(n[1]),a['limit']]
    except imaplib.IMAP4.abort:raise
    except (imaplib.IMAP4.error,IndexError,TypeError):return

def key(a,box):
    # Refresh legacy flag snapshots once to include IMAP Answered.
    return 'modseq:v2:'+str(a['id'])+':'+box['id']

def delta(s,cl,a,box,now,targets,saved):
    before=s.get(key(a,box))
    if not before or before[0]!=now[0] or before[2]!=now[2] or before[1]>now[1]:return targets
    changed=set()
    if now[1]!=before[1]:
        try:
            ok,rows=cl.uid('SEARCH',None,'UNDELETED','MODSEQ',str(before[1]+1))
            if ok!='OK' or not rows or rows[0] is None:return targets
            raw=re.sub(rb'\s*\(MODSEQ \d+\)\s*$',b'',rows[0],flags=re.I)
            changed=set(map(int,raw.split()))
        except imaplib.IMAP4.abort:raise
        except (ValueError,imaplib.IMAP4.error):return targets
    return [uid for uid in targets if uid not in saved or uid in changed]

def state(s,p):
    messages=[]
    deleted=[]
    with s.db() as c:
        first=bool(p.get('first'))
        now=int(time.time()*1000)
        if not first or not c.execute('select 1 from message limit 1 offset 200').fetchone():
            c.execute("""update message set local=json_set(local,'$.folder','Inbox','$.wakeAt',0)
            where json_extract(local,'$.wakeAt') between 1 and ?""",(now,))
        last=c.execute('select coalesce(max(seq),0) from changed').fetchone()[0]
        cursor=p.get('cursor')
        full=p.get('instance')!=s.instance or type(cursor)!=int or not 0<=last-cursor<=100000
        sql="""select m.id,m.acct,m.uid,m.box,coalesce(p.summary,m.data),m.local from message m
           left join preview p on p.id=m.id """
        args=()
        if full:sql+='order by m.stamp desc,m.id desc'+(' limit 201' if first else '')
        else:
            sql+='where m.id in (select id from changed where seq>?)'
            args=(cursor,)
            deleted=[r[0] for r in c.execute('select id from changed where seq>? and not exists(select 1 from message where id=changed.id)',args)]
        for i,acct,uid,box,summary,local in c.execute(sql,args):
            m=json.loads(summary)
            if len(m.get('body',''))>320:
                m['body']=m['body'][:320]
                m['lazy']=True
                for field in ('html','inline','rich'):m.pop(field,None)
            m.update(json.loads(local))
            m.update(id=i,acct=acct,key=uid if box=='draft' else '',remote=box.startswith('imap:'))
            messages.append(m)
    partial=first and len(messages)>200
    return dict(desktop=hasattr(s,'desktop_test'),partial=partial,instance='' if partial else s.instance,cursor=last,full=full,deleted=deleted,messages=messages,
                accounts=s.accounts(),settings=s.get('settings',{}),windows=os.name=='nt',pending=mail_sync.pending_count(s))

def body_search(s,terms):
    # Rebuildable temporary FTS5 index. SQLite deletes the temp database on close.
    # Preserve substring matching, including punctuation and one- or two-character terms.
    hits={k:[] for k in terms}
    with s.search_lock,s.db() as c:
        c.execute('begin')
        if s.search_index is None:
            try:
                ix=sqlite3.connect('',check_same_thread=False)
                ix.execute("create virtual table posts using fts5(body, tokenize='trigram')")
                s.search_index=ix
            except sqlite3.Error:
                s.search_index=False
        ix=s.search_index
        long=[t for t in terms if ix and len(t)>=3 and '\x00' not in t]
        try:
            if long:
                last=c.execute('select coalesce(max(seq),0) from changed').fetchone()[0]
                with ix:
                    if s.search_cursor is None:
                        ix.execute('delete from posts')
                        data=c.execute("select id,json_extract(data,'$.body') from message")
                    else:
                        data=c.execute("""select x.id,json_extract(m.data,'$.body') from changed x left join message m on x.id=m.id where x.seq>?""",(s.search_cursor,))
                    for i,body in data:
                        if s.search_cursor is not None:ix.execute('delete from posts where rowid=?',(i,))
                        if body:ix.execute('insert into posts(rowid,body) values(?,?)',(i,body.lower()))
                s.search_cursor=last
                for t in long:
                    hits[t]=[r[0] for r in ix.execute('select rowid from posts where posts match ? and instr(body,?) order by rowid',('"'+t.replace('"','""')+'"',t))]
        except sqlite3.Error:
            s.search_cursor=None
            long=[]
            hits={k:[] for k in terms}
        short=[t for t in terms if t not in long]
        if short:
            for i,body in c.execute("select id,json_extract(data,'$.body') from message"):
                normalized=(body or '').lower()
                for t in short:
                    if t in normalized:hits[t].append(i)
    return hits
