"""Parse common English and Italian mail filters, using local calendar dates."""
import re
from datetime import date, timedelta

def parse_filters(q,today=None):
    today=today or date.today()
    day=timedelta(days=1)
    week=today-day*today.weekday()
    month=today.replace(day=1)
    periods=[
        ('today|oggi',today,today+day),
        ('yesterday|ieri',today-day,today),
        ('this week|questa settimana',week,week+7*day),
        ('last week|settimana scorsa|scorsa settimana',week-7*day,week),
        ('this month|questo mese',month,(month+32*day).replace(day=1)),
        ('last month|mese scorso|scorso mese',(month-day).replace(day=1),month)]
    f={}
    labels=[]
    def take(pattern):
        nonlocal q
        m=re.search(r'\b(?:'+pattern+r')(?!\w)',q)
        if m:q=q[:m.start()]+' '+q[m.end():]
        return m
    m=take(r'(?:last|past|ultim[ie]) +(\d{1,4}) +(days?|giorni)')
    if m:
        f['dates']=(today-day*(max(1,int(m[1]))-1),today+day)
    else:
        for pattern,a,b in periods:
            if take(pattern):
                f['dates']=(a,b)
                break
    if 'dates' in f:
        a,b=f['dates']
        labels.append(str(a) if b-a==day else f'{a} – {b-day}')
    for k,pattern,label in [
        ('unread',r'unread|non lett[aeio]|da leggere','Unread'),
        ('flag',r'flagged|starred|contrassegnat[aeio]|con bandierina','Flagged'),
        ('empty',r'without attachments?|senza allegat[oi]','No attachments'),
        ('files',r'attachments?|allegat[oi]','Attachments'),
        ('pdf','pdf','PDF'),
        ('incoming',r'incoming|received|ricevut[aei]|in arrivo','Received'),
        ('sent',r'sent by me|i sent|inviat[aei] da me|ho inviato','Sent')]:
        if take(pattern):
            f[k]=True
            labels.append(label)
    q=re.sub(r'\s+',' ',q)
    m=take(r'(?:from|da|mittente) +(?!"?(?:me|ordinare|acquistare|fare|pagare|inviare|last|this|the|ieri|oggi)\b)(?:"([^"]+)"|([\w.+@-]+))')
    if m:
        f['sender']=m[1] or m[2]
        labels.append('From '+f['sender'])
    return q,f,labels

def accepts(f,m,stamp,outgoing):
    if 'dates' in f:
        a,b=f['dates']
        if not a<=date.fromtimestamp(stamp)<b:return False
    if 'sender' in f:
        import unicodedata
        sender=unicodedata.normalize('NFKD',m['name']+' '+m['address']).casefold()
        if f['sender'] not in ''.join(c for c in sender if not unicodedata.combining(c)):return False
    if ('incoming' in f and outgoing) or ('sent' in f and not outgoing):return False
    files=m.get('files',[])
    if ('files' in f and not files) or ('empty' in f and files):return False
    if 'pdf' in f and not any(x[0].lower().endswith('.pdf') for x in files):return False
    return all(m.get(k) for k in ('flag','unread') if k in f)
