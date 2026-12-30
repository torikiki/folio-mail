"""Create, change and delete events in CalDAV calendars, with guests. Callers hold the calendar lock.

Many calendar servers email the invitations themselves (RFC 6638). For the others Folio sends them from the account.
"""
from datetime import date,datetime,timedelta,timezone
from hashlib import sha256
from http.client import HTTPSConnection
from urllib.parse import unquote,urljoin,urlsplit,quote
import re
from xml.etree import ElementTree
from email import utils
import time
from engine import check,encoded,tls,MIB,Problem,addrlist,build,err,smtp

THEIRS='Only the organiser can change this event. Answer or remove it in your calendar app.'
SERIES='Folio cannot change a repeating event that has guests. Use your calendar app.'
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
        if method=='OPTIONS' and res.status in (400,403,404,405,501):return res.status,'',raw
        check(res.status!=403 or not re.search(rb'organizer|attendee|schedul',raw,re.I),'The calendar server did not accept the guests of this event.')
        check(res.status not in (403,405),'This calendar does not allow changes.')
        check(res.status!=507,'This calendar is full.')
        check(res.status in (200,201,204,404,410,412) or method=='PROPFIND' and res.status==207,'The calendar returned HTTP '+str(res.status)+'. The event was not changed.')
        return res.status,res.getheader('DAV' if method=='OPTIONS' else 'ETag') or '',raw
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

def many(event,name):
    value=event.get(name,[])
    return value if isinstance(value,list) else [value]

def address(person):
    """The email address of an organiser or guest. Some servers store another name and keep the address beside it."""
    value=str(person)
    return (value[7:] if value.lower().startswith('mailto:') else str(getattr(person,'params',{}).get('EMAIL',''))).strip().lower()

def identity(store,key,c,pw):
    """Who organises events in this calendar, and who emails the invitations: its server, or Folio."""
    a=store.account(c['linked']) if c.get('linked') else None
    own=a['address'].lower() if a else c['user'].lower() if '@' in c['user'] else ''
    old=store.organisers.get(key)
    if old and old['own']==own and time.monotonic()-old['at']<3600:return old
    _,offers,_=send(c,pw,'OPTIONS',folder(c))
    server='calendar-auto-schedule' in offers.lower()
    names=[]
    if server:
        def ask(path,prop):
            body=f'<D:propfind xmlns:D="DAV:" xmlns:C="urn:ietf:params:xml:ns:caldav"><D:prop>{prop}</D:prop></D:propfind>'
            status,_,raw=send(c,pw,'PROPFIND',path,body.encode(),Depth='0',Content_Type='application/xml; charset=utf-8')
            check(status==207 and b'<!DOCTYPE' not in raw.upper() and b'\0' not in raw,'Unsupported calendar response.')
            return ElementTree.fromstring(raw)
        principal=ask(folder(c),'<D:current-user-principal/>').findtext('.//{DAV:}current-user-principal/{DAV:}href')
        if principal:
            u=urlsplit(urljoin(c['url'],principal))
            if u.netloc==urlsplit(c['url']).netloc:
                hrefs=ask(u.path,'<C:calendar-user-address-set/>').findall('.//{urn:ietf:params:xml:ns:caldav}calendar-user-address-set/{DAV:}href')
                names=[(h.text or '').strip().lower() for h in sorted(hrefs,key=lambda h:h.get('preferred')!='1')]
    mails=[n[7:] for n in names if n.startswith('mailto:') and '@' in n]
    me=own if own in mails or not mails else mails[0]
    result=dict(at=time.monotonic(),own=own,names={*names,*('mailto:'+m for m in (me,own) if m)},address=me,name=(a or {}).get('fromName',''),
                sends='server' if server and me else 'mail' if a and a.get('smtp') else '')
    if server:store.organisers[key]=result
    return result

def organiser(event,me):
    person=event.get('ORGANIZER')
    return person is not None and (str(person).strip().lower() in me['names'] or 'mailto:'+address(person) in me['names'])

def invited(event,me):
    """Guests by address, without the organiser."""
    found={}
    for person in many(event,'ATTENDEE'):
        if str(person).strip().lower() not in me['names'] and 'mailto:'+address(person) not in me['names']:
            found[address(person) or str(person).lower()]=person
    return found

def people(value):
    check(isinstance(value,str) and len(value)<=20000,'Enter valid email addresses separated by commas.')
    addrlist(value)
    found={}
    for name,mail in utils.getaddresses([value]) if value.strip() else []:found.setdefault(mail.lower(),name.strip())
    check(len(found)<=100,'Folio can invite up to 100 guests.')
    return found

def set_guests(event,me,wanted,moved):
    """Write the organiser and the guests. Guests who stay keep their answer, unless the time has changed."""
    import icalendar
    old=invited(event,me)
    lines=[p for p in many(event,'ATTENDEE') if not any(p is q for q in old.values())]
    def person(mail,name,**extra):
        p=icalendar.vCalAddress('mailto:'+mail)
        for k,v in {**({'CN':name} if name else {}),**extra}.items():p.params[k]=icalendar.vText(v)
        return p
    if 'ORGANIZER' not in event:event['ORGANIZER']=person(me['address'],me['name'])
    if not lines:lines=[person(me['address'],me['name'],ROLE='CHAIR',PARTSTAT='ACCEPTED')]
    for mail,name in wanted.items():
        p=old.get(mail)
        if p is None or moved:
            name=name or str(getattr(p,'params',{}).get('CN',''))
            p=person(mail,name,ROLE='REQ-PARTICIPANT',PARTSTAT='NEEDS-ACTION',RSVP='TRUE')
        lines.append(p)
    event.pop('ATTENDEE',None)
    event['ATTENDEE']=lines

def when(event):
    whole,start,end=span(event)
    show=lambda t:date.fromisoformat(t[:10]).strftime('%d/%m/%Y')
    if whole:return show(start)+('' if start==end else ' – '+show(end))
    zone=datetime.fromisoformat(start).astimezone().strftime('%z')
    return show(start)+' '+start[11:]+' – '+('' if start[:10]==end[:10] else show(end)+' ')+end[11:]+f' (UTC{zone[:3]}:{zone[3:]})'

def tell(store,c,pw,cal,method,guests,subject):
    """Email an invitation or a cancellation. The event itself is already saved, so report a problem instead of failing."""
    import icalendar
    if not guests:return ''
    try:
        a=store.account(c['linked'])
        cal=icalendar.Calendar.from_ical(cal.to_ical())
        cal.pop('METHOD',None);cal.add('method',method)
        event=cal.walk('VEVENT')[0]
        # Reminders are personal.
        event.subcomponents=[x for x in event.subcomponents if x.name!='VALARM']
        if method=='CANCEL':
            event['ATTENDEE']=[p for p in many(event,'ATTENDEE') if address(p) in guests]
            event.pop('STATUS',None);event.add('status','CANCELLED')
        title=' '.join(str(event.get('summary','Event')).split())
        lines=[title,when(event),str(event.get('location','')),'',str(event.get('description',''))]
        msg,targets=build(a,dict(to=', '.join(guests),cc='',bcc='',title=subject+': '+title,body='\n'.join(lines).strip()+'\n'),[])
        source=cal.to_ical()
        msg.add_alternative(source.decode(),subtype='calendar',params=dict(method=method),cte='base64')
        msg.add_attachment(source,maintype='application',subtype='ics',filename='invite.ics')
        with smtp(a,pw) as client:refused=client.sendmail(a['address'],targets,msg.as_bytes())
        return 'The mail server refused these guests: '+', '.join(refused) if refused else ''
    except Exception as e:
        return ('The cancellation' if method=='CANCEL' else 'The invitation')+' may not have been sent. '+err(e)

def undelivered(c,pw,path):
    """Servers that send invitations note a failure beside the guest."""
    try:event=load(c,pw,path)[2]
    except (Problem,OSError):return ''
    failed=[address(p) for p in many(event,'ATTENDEE') if re.match('[345]',str(getattr(p,'params',{}).get('SCHEDULE-STATUS','')))]
    return 'The calendar server could not invite: '+', '.join(failed) if failed else ''

def details(store,key,c,pw,href):
    cal,parts,e,_,mark=load(c,pw,href)
    whole,start,end=span(e)
    has=any('ATTENDEE' in x for x in parts)
    me=identity(store,key,c,pw) if has else None
    host=e.get('ORGANIZER')
    guests=[dict(address=k,name=str(p.params.get('CN','')),answer=str(p.params.get('PARTSTAT','')).upper()) for k,p in invited(e,me).items()] if has else []
    return dict(guests=guests,mine=not has or host is None or organiser(e,me),sends=me['sends'] if me else '',
                organiser=(str(host.params.get('CN','')) or address(host)) if host is not None else '',
                href=href,mark=mark,title=str(e.get('summary','')),place=str(e.get('location','')),notes=str(e.get('description','')),
                allDay=whole,start=start,end=end,repeats=len(parts)>1 or any(k in x for x in parts for k in ('RRULE','RDATE','RECURRENCE-ID')))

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

def save(store,key,c,pw,p):
    """Returns what went wrong with the invitations, if anything. The event is saved then."""
    import icalendar
    check(writable(c),'This calendar is read-only in Folio.')
    text,whole,start,end=fields(p)
    names=(('title','SUMMARY'),('place','LOCATION'),('notes','DESCRIPTION'))
    kind={'Content_Type':'text/calendar; charset=utf-8'}
    href=p.get('href')
    mark=p.get('mark')
    guests=people(p['guests']) if 'guests' in p else None
    me=None
    def ready():
        nonlocal me
        me=identity(store,key,c,pw)
        check(me['sends'],'Folio cannot invite guests from this calendar. Add its mail account with a server for sending.')
        for own in [g for g in guests or {} if 'mailto:'+g in me['names']]:guests.pop(own)
    if guests:ready()
    if not href:
        uid=str(p.get('key',''))
        check(re.fullmatch(r'[0-9a-f-]{32,40}',uid),'Close this event and create it again.')
        cal=icalendar.Calendar();cal.add('prodid','-//Folio Mail//EN');cal.add('version','2.0')
        event=icalendar.Event();event.add('uid',uid)
        touch(event);set_times(event,whole,start,end)
        for k,name in names:set_text(event,name,text[k])
        if guests:set_guests(event,me,guests,False)
        cal.add_component(event)
        path=folder(c)+uid+'.ics'
        status,_,_=send(c,pw,'PUT',path,cal.to_ical(),If_None_Match='*',**kind)
        if status!=412:
            check(status in (200,201,204),'The calendar no longer exists.')
            if not guests:return ''
            return undelivered(c,pw,path) if me['sends']=='server' else tell(store,c,pw,cal,'REQUEST',guests,'Invitation')
        # An earlier attempt reached the server but its answer was lost. Bring that copy up to date.
        href,mark=path,None
    cal,parts,event,etag,now=load(c,pw,href)
    check(mark in (None,now),CHANGED)
    has=any('ATTENDEE' in e for e in parts)
    if has and not me:ready()
    check(not has or 'ORGANIZER' not in event or organiser(event,me),THEIRS)
    repeats=len(parts)>1 or any(k in event for k in ('RRULE','RDATE','RECURRENCE-ID'))
    check(not repeats or not(has or guests),SERIES)
    old=span(event)
    moved=False
    if (whole,start,end)!=(old[0],*((date.fromisoformat if old[0] else datetime.fromisoformat)(x) for x in old[1:])):
        check(not repeats,'Folio cannot move a repeating event. Change its time in your calendar app.')
        set_times(event,whole,start,end)
        moved=True
    before_guests=invited(event,me) if has else {}
    if guests is None:guests=dict.fromkeys(before_guests,'')
    if has or guests:set_guests(event,me,guests,moved)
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
    if not(before_guests or guests):return ''
    if me['sends']=='server':return undelivered(c,pw,place(c,href))
    gone=icalendar.Calendar.from_ical(cal.to_ical())
    gone.walk('VEVENT')[0]['ATTENDEE']=list(before_guests.values())
    return ' '.join(filter(None,(tell(store,c,pw,cal,'REQUEST',guests,'Updated' if before_guests else 'Invitation'),
                                 tell(store,c,pw,gone,'CANCEL',[g for g in before_guests if g not in guests],'Cancelled'))))

def remove(store,key,c,pw,p):
    check(writable(c),'This calendar is read-only in Folio.')
    cal,parts,event,etag,now=load(c,pw,p['href'])
    check(p.get('mark')==now,CHANGED)
    guests={}
    if any('ATTENDEE' in e for e in parts):
        me=identity(store,key,c,pw)
        check('ORGANIZER' not in event or organiser(event,me),THEIRS)
        check(len(parts)==1 and not any(k in event for k in ('RRULE','RDATE','RECURRENCE-ID')),SERIES)
        guests=invited(event,me)
        check(not guests or me['sends'],'Folio cannot tell the guests of this event. Delete it in your calendar app.')
    status,_,_=send(c,pw,'DELETE',place(c,p['href']),**same_version(etag))
    check(status!=412,CHANGED)
    if not guests or me['sends']=='server':return ''
    event['SEQUENCE']=int(event.get('SEQUENCE',0))+1
    touch(event)
    return tell(store,c,pw,cal,'CANCEL',list(guests),'Cancelled')
