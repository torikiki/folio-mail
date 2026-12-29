"""Create, change and delete events in CalDAV calendars. Callers hold the calendar lock."""
from datetime import date,datetime,timedelta,timezone
from hashlib import sha256
from http.client import HTTPSConnection
from urllib.parse import unquote,urljoin,urlsplit,quote
import re
from engine import check,encoded,tls,MIB

GUESTS='This event has guests. Change it in your calendar app, so that they are told.'
CHANGED='This event has changed in the meantime. Close it and open it again.'

def folder(c):return urlsplit(c['url']).path.rstrip('/')+'/'

def place(c,href):
    """The path of an event inside its own calendar. The password never goes to another server."""
    path=quote(urlsplit(urljoin(c['url'],href)).path,safe="/:@!$&'()*+,;=-._~%")
    rest=path[len(folder(c)):]
    return path if path.startswith(folder(c)) and rest and not {'.','..'}&set(unquote(rest).split('/')) else ''

def writable(c):return c.get('kind')!='link' and not c.get('readonly')

def send(c,pw,method,path,body=None,**headers):
    u=urlsplit(c['url'])
    check(u.scheme=='https' and path,'This event is not in this calendar.')
    conn=HTTPSConnection(u.hostname,u.port or 443,context=tls(),timeout=30)
    try:
        headers={k.replace('_','-'):v for k,v in headers.items()}
        conn.request(method,path,body,{**headers,'Authorization':'Basic '+encoded((c['user']+':'+pw).encode())})
        res=conn.getresponse()
        raw=res.read(8*MIB+1)
        check(res.status!=401,'The calendar did not accept the password. Check the account.')
        check(res.status not in (403,405),'This calendar does not allow changes.')
        check(res.status!=507,'This calendar is full.')
        check(res.status in (200,201,204,404,410,412),'The calendar returned HTTP '+str(res.status)+'. The event was not changed.')
        return res.status,res.getheader('ETag') or '',raw
    finally:conn.close()

def load(c,pw,href):
    """Read one event as it is on the server now."""
    import icalendar
    status,etag,raw=send(c,pw,'GET',place(c,href))
    check(status==200,'This event no longer exists. Refresh the calendar.')
    check(len(raw)<=8*MIB,'This event is too large.')
    cal=icalendar.Calendar.from_ical(raw)
    parts=cal.walk('VEVENT')
    check(parts,'This is not an event.')
    main=next((e for e in parts if 'RECURRENCE-ID' not in e),parts[0])
    # Some servers send no version mark. Compare the content instead.
    return cal,parts,main,etag,etag or 'content:'+sha256(raw).hexdigest()

def span(event):
    begin=event.decoded('dtstart')
    if 'DTEND' in event:end=event.decoded('dtend')
    elif 'DURATION' in event:end=begin+event.decoded('duration')
    else:end=begin if isinstance(begin,datetime) else begin+timedelta(days=1)
    if not isinstance(begin,datetime):
        return True,begin.isoformat(),max(begin,end-timedelta(days=1)).isoformat()
    local=lambda t:(t.astimezone() if t.tzinfo else t).strftime('%Y-%m-%dT%H:%M')
    return False,local(begin),local(end)

def details(c,pw,href):
    cal,parts,e,_,mark=load(c,pw,href)
    whole,start,end=span(e)
    return dict(href=href,mark=mark,title=str(e.get('summary','')),place=str(e.get('location','')),notes=str(e.get('description','')),
                allDay=whole,start=start,end=end,repeats=len(parts)>1 or any(k in x for x in parts for k in ('RRULE','RDATE','RECURRENCE-ID')),
                guests=any('ATTENDEE' in x for x in parts))

def fields(p):
    text={}
    for k,limit in (('title',300),('place',300),('notes',20000)):
        v=p.get(k,'')
        check(isinstance(v,str) and len(v)<=limit and '\x00' not in v,'This text is too long.')
        text[k]=v.replace('\r\n','\n').strip()
    check(text['title'],'Enter a title.')
    whole=p.get('allDay') is True
    try:
        if whole:start,end=(date.fromisoformat(str(p[k])[:10]) for k in ('start','end'))
        else:start,end=(datetime.strptime(str(p[k])[:16],'%Y-%m-%dT%H:%M') for k in ('start','end'))
        check(1970<=start.year and end.year<=2200,'Choose a valid date.')
    except (ValueError,KeyError):check(False,'Choose a start and an end.')
    check(end>=start,'The event ends before it starts.')
    return text,whole,start,end

def set_times(event,whole,start,end):
    for k in ('DTSTART','DTEND','DURATION'):event.pop(k,None)
    if whole:end+=timedelta(days=1)
    # The typed time is this computer's time. UTC is exact and needs no time zone table.
    else:start,end=(t.astimezone().astimezone(timezone.utc) for t in (start,end))
    event.add('dtstart',start);event.add('dtend',end)

def set_text(event,name,value):
    event.pop(name,None)
    if name=='DESCRIPTION':event.pop('X-ALT-DESC',None)
    if value:event.add(name,value)

def touch(event):
    now=datetime.now(timezone.utc).replace(microsecond=0)
    for k in ('DTSTAMP','LAST-MODIFIED'):
        event.pop(k,None);event.add(k,now)

def same_version(etag):
    # A weak mark cannot be used to protect a write.
    return {} if not etag or etag.startswith('W/') else {'If_Match':etag}

def save(c,pw,p):
    import icalendar
    check(writable(c),'This calendar is read-only in Folio.')
    text,whole,start,end=fields(p)
    names=(('title','SUMMARY'),('place','LOCATION'),('notes','DESCRIPTION'))
    kind={'Content_Type':'text/calendar; charset=utf-8'}
    href=p.get('href')
    mark=p.get('mark')
    if not href:
        key=str(p.get('key',''))
        check(re.fullmatch(r'[0-9a-f-]{32,40}',key),'Close this event and create it again.')
        cal=icalendar.Calendar();cal.add('prodid','-//Folio Mail//EN');cal.add('version','2.0')
        event=icalendar.Event();event.add('uid',key)
        touch(event);set_times(event,whole,start,end)
        for k,name in names:set_text(event,name,text[k])
        cal.add_component(event)
        path=folder(c)+key+'.ics'
        status,_,_=send(c,pw,'PUT',path,cal.to_ical(),If_None_Match='*',**kind)
        if status!=412:
            check(status in (200,201,204),'The calendar no longer exists.')
            return
        # An earlier attempt reached the server but its answer was lost. Bring that copy up to date.
        href,mark=path,None
    cal,parts,event,etag,now=load(c,pw,href)
    check(mark in (None,now),CHANGED)
    check(not any('ATTENDEE' in e for e in parts),GUESTS)
    repeats=len(parts)>1 or any(k in event for k in ('RRULE','RDATE','RECURRENCE-ID'))
    old=span(event)
    if (whole,start,end)!=(old[0],*((date.fromisoformat if old[0] else datetime.fromisoformat)(x) for x in old[1:])):
        check(not repeats,'Folio cannot move a repeating event. Change its time in your calendar app.')
        set_times(event,whole,start,end)
    for k,name in names:
        before=str(event.get(name,''))
        if before.replace('\r\n','\n').strip()==text[k]:continue
        # Dates of a series that were given their own text keep it.
        for e in parts:
            if str(e.get(name,''))==before:set_text(e,name,text[k])
    for e in parts:
        e['SEQUENCE']=int(e.get('SEQUENCE',0))+1
        touch(e)
    status,_,_=send(c,pw,'PUT',place(c,href),cal.to_ical(),**same_version(etag),**kind)
    check(status!=412,CHANGED)
    check(status in (200,201,204),'This event no longer exists. Refresh the calendar.')

def remove(c,pw,p):
    check(writable(c),'This calendar is read-only in Folio.')
    _,parts,_,etag,now=load(c,pw,p['href'])
    check(p.get('mark')==now,CHANGED)
    check(not any('ATTENDEE' in e for e in parts),GUESTS)
    status,_,_=send(c,pw,'DELETE',place(c,p['href']),**same_version(etag))
    check(status!=412,CHANGED)
