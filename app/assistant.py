"""Background follow-up suggestions from local Ollama.

The worker reads cached mail and stores proposals in its own table. It never changes
messages, lists or due dates. Only a decision made in the interface can do that."""
import json,re,time
from engine import Problem,check,err

RECENT=7*86400     # Offer suggestions for mail from the last week.
CONTEXT=60*86400   # Look further back for linked messages.
QUIET=20           # Leave the model to the person for a moment after they use it.
RETRY=300

def setup(store):
    import threading
    store.assist_lock=threading.Lock()
    store.assist=dict(state='off',left=0,error='')
    store.ai_active=store.woken=0
    store.ai_used=-QUIET
    store.ai_retry=False
    with store.db() as c:
        c.execute("""create table if not exists suggestion(id integer primary key references message on delete cascade,
            context text,status text,reason text default '',quote text default '',due text default '',stamp integer)""")
        # Before 0.16, sent mail was not checked for promises. Offer it once more.
        if not c.execute("select 1 from config where k='promises'").fetchone():
            c.execute("""delete from suggestion where status in ('none','failed') and id in
                (select id from preview where json_extract(summary,'$.folder')='Sent')""")
            c.execute("insert into config values('promises','true')")

class interactive:
    """Marks a request the person is waiting for. The worker starts nothing new meanwhile."""
    def __init__(self,store): self.store=store
    def __enter__(self):
        with self.store.assist_lock: self.store.ai_active+=1
    def __exit__(self,*_):
        with self.store.assist_lock:
            self.store.ai_active-=1
            self.store.ai_used=time.monotonic()

def enabled(cfg):
    model=cfg.get('model','')
    return bool(cfg.get('autoReview') is True and isinstance(model,str) and model and 'cloud' not in model.lower())

def tracked(local):
    """Something I must do (needs, promise) or an answer I expect (trackReply)."""
    return any(local.get(k) is True for k in ('needs','promise','trackReply'))

def messages(c,since):
    """Newest first, one row per message, with the same conversation links as the interface."""
    own={r['id']:json.loads(r['data']).get('address','').lower() for r in c.execute('select id,data from account')}
    links={}
    def root(key):
        while key in links:
            if links[key] in links: links[key]=links[links[key]]
            key=links[key]
        return key
    copies={}
    for r in c.execute("""select m.id,m.acct,m.stamp,m.local,coalesce(p.summary,m.data) data from message m
            left join preview p on p.id=m.id where m.box!='draft' and (m.stamp>=? or json_extract(m.local,'$.needs')=1
            or json_extract(m.local,'$.promise')=1 or json_extract(m.local,'$.trackReply')=1) order by m.stamp desc,m.id desc""",(since,)):
        m={**json.loads(r['data']),**json.loads(r['local'])}
        folder=m.get('folder')
        if folder in ('Trash','Drafts'): continue
        out=folder=='Sent' or bool(own.get(r['acct']) and own[r['acct']]==m.get('address','').lower())
        mid=m.get('mid','').strip().lower()
        key=(r['acct'],mid or r['id'])
        row=dict(id=r['id'],acct=r['acct'],stamp=r['stamp'],key=key,folder=folder,out=out,
                 tracked=(m.get('trackReply') is True or m.get('promise') is True) if out else m.get('needs') is True,dismissed=m.get('dismissed') is True,
                 skip=bool(m.get('partial') or m.get('muted')),bulk=bool(m.get('news') or m.get('automated')))
        best=copies.get(key)
        if best:
            row['tracked']=best['tracked']=row['tracked'] or best['tracked']
            row['dismissed']=best['dismissed']=row['dismissed'] or best['dismissed']
        if not best or best['folder'] not in ('Inbox','Sent') and folder in ('Inbox','Sent'): copies[key]=row
        for ref in m.get('refs',[]):
            a,b=root((r['acct'],ref.strip().lower())),root(key)
            if a!=b: links[b]=a
    rows=list(copies.values())
    for m in rows: m['thread']=root(m['key'])
    return rows

def plan(store,now=None):
    """Choose what to review, as (message id, linked ids). Each message is offered once."""
    now=int(now or time.time())
    with store.db() as c:
        rows=messages(c,now-CONTEXT)
        known={r['id']:r for r in c.execute('select id,context,status from suggestion')}
    threads={}
    for m in rows: threads.setdefault(m['thread'],[]).append(m)
    jobs=[]
    latest=set()
    for m in rows:
        first=(m['thread'],m['out']) not in latest
        latest.add((m['thread'],m['out']))
        if m['skip'] or m['dismissed'] or m['folder']=='Snoozed': continue
        linked=threads[m['thread']]
        ids=[m['id']]+[x['id'] for x in linked if x is not m][:4]
        old=known.get(m['id'])
        changed=not old or old['context']!=context(ids)
        if m['tracked']:
            # Only a later message can show that a follow-up is finished.
            due=changed and any(x['stamp']>m['stamp'] for x in linked)
        elif old: due=changed and old['status'] in ('open','promise')
        else: due=first and not m['bulk'] and m['stamp']>=now-RECENT and m['folder']==('Sent' if m['out'] else 'Inbox')
        if due: jobs.append((m['id'],ids))
    return jobs

def context(ids):
    return ' '.join(map(str,ids))

def recorded(c,i):
    row=c.execute('select status from suggestion where id=?',(i,)).fetchone()
    return row and row[0]

def save(store,i,ids,result,failed=False,known=False):
    """Keep an answer. Without one, remember the check so that it is not repeated.

    A background check passes the status it started from. A decision made meanwhile wins."""
    result=result or {}
    with store.db() as c:
        if known is not False and recorded(c,i)!=known: return
        row=c.execute('select local from message where id=?',(i,)).fetchone()
        if not row: return
        local=json.loads(row[0])
        status=result.get('status')
        # Suggest only what would change a list.
        if status not in (('resolved',) if tracked(local) else ('open','promise')): status='failed' if failed else 'none'
        c.execute('insert or replace into suggestion values(?,?,?,?,?,?,?)',(i,context(ids),status,
            result.get('reason',''),result.get('quote',''),result.get('due',''),int(time.time())))

def pending(store):
    result=[]
    with store.db() as c:
        for r in c.execute("""select s.*,m.local,json_extract(p.summary,'$.folder') folder from suggestion s join message m on m.id=s.id
                join preview p on p.id=m.id where s.status in ('open','promise','resolved') order by m.stamp desc,m.id desc"""):
            local=json.loads(r['local'])
            if local.get('dismissed') or local.get('muted') or tracked(local)!=(r['status']=='resolved'): continue
            if local.get('folder',r['folder']) in ('Trash','Drafts','Snoozed'): continue
            result.append({k:r[k] for k in ('id','status','reason','quote','due')})
    return result

def decide(store,i,accept):
    check(type(i) is int and type(accept) is bool,'Invalid decision.')
    with store.db() as c:
        c.execute('update suggestion set status=? where id=?',('accepted' if accept else 'skipped',i))

def info(store):
    with store.db() as c:
        rows=c.execute('select id,status from suggestion').fetchall()
    return dict(store.assist,enabled=enabled(store.get('settings',{})),pending=pending(store),
                checked=[r['id'] for r in rows if r['status']!='failed'],failed=sum(r['status']=='failed' for r in rows))

class Worker:
    """One review at a time. Waits for sync, for the person and for Ollama."""
    def __init__(self,store):
        self.store=store
        self.queue=[]
        self.seen=self.model=None
        self.retry=0
        self.misses={}
    def status(self,state,error=''):
        self.store.assist=dict(state=state,left=len(self.queue),error=error)
    def step(self):
        """Do at most one review. Return True when another can follow straight away."""
        import review
        s=self.store
        cfg=s.get('settings',{})
        if not enabled(cfg):
            self.queue,self.seen,self.retry=[],None,0
            self.status('off')
            return False
        if s.ai_retry or cfg['model']!=self.model:
            s.ai_retry,self.model,self.retry=False,cfg['model'],0
        now=time.monotonic()
        if now<self.retry: return False
        if s.progress.snapshot()['running'] or s.ai_active or now-s.ai_used<QUIET:
            self.status('waiting')
            return False
        with s.db() as c: version=(cfg['model'],c.execute('select coalesce(max(seq),0) from changed').fetchone()[0])
        if version!=self.seen: self.queue,self.seen=plan(s),version
        if not self.queue:
            self.status('idle')
            return False
        self.status('working')
        i,ids=self.queue[0]
        with s.db() as c: known=recorded(c,i)
        try: save(s,i,ids,review.review(s,dict(id=i,ids=ids)),known=known)
        except review.Unavailable as e:
            # Keep the message for later, unless it is the one that keeps failing.
            self.misses[i]=self.misses.get(i,0)+1
            self.retry=time.monotonic()+RETRY
            if self.misses[i]>=3:
                save(s,i,ids,None,True,known)
                self.queue.pop(0)
            self.status('error',str(e))
            return False
        except Problem: save(s,i,ids,None,True,known)
        self.queue.pop(0)
        self.status('working' if self.queue else 'idle')
        return bool(self.queue)

def loop(store,stop):
    worker=Worker(store)
    more=False
    while not stop.wait(1 if more else 5):
        try: more=worker.step()
        except Exception as e:
            more=False
            worker.seen,worker.retry=None,time.monotonic()+60
            worker.status('error',err(e))
