"""Due follow-ups and snoozed mail. Counts only, so notifications never show message text."""
import json,time
from datetime import date,datetime,timedelta
from engine import Problem

HOUR=9

def clean(value):
    try:
        if value=='' or date.fromisoformat(value).isoformat()==value: return value
    except (TypeError,ValueError): pass
    raise Problem('Choose a valid due date.')

def wake(store,c):
    """Return snoozed mail to the inbox and remember how many to announce."""
    n=c.execute("""update message set local=json_set(local,'$.folder','Inbox','$.wakeAt',0)
        where json_extract(local,'$.wakeAt') between 1 and ?""",(int(time.time()*1000),)).rowcount
    if n>0:
        with store.assist_lock: store.woken+=n

def take_woken(store):
    with store.assist_lock: n,store.woken=store.woken,0
    return n

def counts(store,today):
    result=dict(overdue=0,today=0,tomorrow=0)
    seen=set()
    with store.db() as c:
        rows=c.execute("""select m.id,m.acct,m.local,json_extract(p.summary,'$.folder'),json_extract(p.summary,'$.mid')
            from message m join preview p on p.id=m.id where json_extract(m.local,'$.due')!=''""").fetchall()
    for i,acct,local,folder,mid in rows:
        local=json.loads(local)
        if not (local.get('needs') or local.get('trackReply')) or local.get('dismissed'): continue
        if local.get('folder',folder) in ('Trash','Drafts','Snoozed') or (acct,mid or i) in seen: continue
        seen.add((acct,mid or i))
        days=(date.fromisoformat(local['due'])-today).days
        if days<=1: result['overdue' if days<0 else 'tomorrow' if days else 'today']+=1
    return result

def daily(store,now=None):
    """Text for one reminder a day, from nine in the morning. None when there is nothing to say."""
    now=now or datetime.now()
    today=now.date()
    if now.hour<HOUR or not store.get('desktopReminders',True) or store.get('reminded')==today.isoformat(): return None
    import assistant
    n=counts(store,today)
    waiting=len(assistant.pending(store))
    store.set('reminded',today.isoformat())
    parts=[(n['overdue'],'overdue'),(n['today'],'due today'),(n['tomorrow'],'due tomorrow'),
           (waiting,'suggestion to check' if waiting==1 else 'suggestions to check')]
    return ' · '.join(f'{count} {label}' for count,label in parts if count) or None
