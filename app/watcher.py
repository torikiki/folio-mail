"""One optional, read-only IMAP IDLE connection per enabled mailbox."""
import threading,time
import engine
def setup(s):
    s.watch_lock=threading.Lock()
    s.watchers={}
    s.retry_watch={}
    s.notified=threading.Event()
def watch(s,a):
    i=a['id']
    try:
        with engine.imap(a,s.password(i)) as cl:
            ok,lines=cl.capability()
            if ok!='OK' or not lines or not lines[0] or b'IDLE' not in lines[0].upper().split():
                s.retry_watch[i]=time.monotonic()+3600
                return
            engine.examine(cl,'INBOX')
            while time.monotonic()-s.watchers.get(i,0)<35:
                with cl.idle(duration=25) as idle:
                    for kind,_ in idle:
                        if kind in ('EXISTS','EXPUNGE','FETCH','RECENT'):
                            s.notified.set()
                            break
                        if kind=='BYE':return
    except Exception:
        # Ordinary polling remains active if the mailbox limits IMAP sessions.
        s.retry_watch[i]=time.monotonic()+300
    finally:
        with s.watch_lock:s.watchers.pop(i,None)
def pulse(s):
    with s.watch_lock:
        if hasattr(engine.imaplib.IMAP4,'idle'):
            for a in s.accounts():
                i=a['id']
                if not a.get('twoWay') or not a.get('unlocked') or s.retry_watch.get(i,0)>time.monotonic():continue
                running=i in s.watchers
                s.watchers[i]=time.monotonic()
                if not running:threading.Thread(target=watch,args=(s,a),daemon=True,name='Inbox changes').start()
        ready=s.notified.is_set()
        if ready:s.notified.clear()
        return ready
