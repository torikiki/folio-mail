"""Versioned, allow-listed Folio settings transfer. Never copy secrets or mail."""
from urllib.parse import urlsplit
import json,re,uuid
from engine import check,dumps,validhost,addrlist,Problem,sender_name

FORMAT='Folio settings'
RESERVED={'Inbox','Drafts','Sent','Snoozed','Archive','Trash','Needs attention',
          'Waiting for reply','Flagged','People','Newsletters','Attachments',
          'constructor','prototype','__proto__','toString','valueOf','hasOwnProperty'}
def string(v,n=512,multi=False):
    check(isinstance(v,str) and len(v)<=n and '\x00' not in v and (multi or not re.search(r'[\r\n]',v)),'Invalid or oversized settings field.')
    return v
def integer(v,lo,hi):
    check(type(v) is int and lo<=v<=hi,'Number outside permitted range.')
    return v
def values(a):
    prefs=a.get('appearance',{})
    density=prefs.get('density','Compact')
    size=prefs.get('size','Small')
    check(density in ('Dense','Compact','Relaxed') and size in ('Extra small','Small','Standard','Large'),'Unknown display settings.')
    layout=a.get('layout',{})
    settings=dict(appearance=dict(density=density,size=size,faces=prefs.get('faces',True) is True),
                  layout=dict(mini=layout.get('mini') is True,nav=integer(layout.get('nav',0),0,300),
                              list=integer(layout.get('list',0),0,640)),
                  labels={},custom={},model=string(a.get('model',''),120))
    if 'autoImages' in prefs:settings['appearance']['autoImages']=prefs['autoImages'] is True
    if prefs.get('theme') in ('Light','Dark'):settings['appearance']['theme']=prefs['theme']
    used=set(RESERVED)
    for k in ['labels','custom']:
        pairs=a.get(k,{})
        check(type(pairs) is dict and len(pairs)<=1000,'Invalid view or label list.')
        for name,value in pairs.items():
            name=string(name,36)
            check(name and not name.startswith('box:') and name not in used,'Invalid or duplicate label or view.')
            value=string(value,2000)
            if k=='labels':check(re.fullmatch(r'#[\da-fA-F]{6}',value),'Invalid label colour.')
            settings[k][name]=value
            used.add(name)
    return settings
def profile(b):
    address=string(b['address'])
    check(addrlist(address)==[address],'Invalid mailbox address.')
    smtp=validhost(string(b['smtp'])) if b.get('smtp') else ''
    check(not smtp or b['smtpPort'] in (465,587),'Unsupported SMTP port.')
    a=dict(name=string(b['name'],2048),fromName=sender_name(b.get('fromName','')),kind='imap',address=address,user=string(b['user']),
           host=validhost(string(b['host'])),port=integer(b['port'],1,65535),smtp=smtp,
           smtpPort=int(b['smtpPort']) if smtp else 0,signature=string(b.get('signature',''),50000,True),
           limit=0 if b.get('limit')==0 else integer(b['limit'],10,1000),allFolders=b.get('allFolders') is True,autoCal=b.get('autoCal',True) is True,boxes=[],selected=[])
    check(len(b['boxes'])<=10000 and type(b['selected']) is list,'Invalid mailbox folders.')
    for f in b['boxes']:
        check(f['role'] in ('Inbox','Trash','Sent','Archive','Drafts',''),'Invalid folder role.')
        key=string(f['id'],4096)
        a['boxes'].append(dict(id=key,name=string(f['name'],4096),role=f['role']))
        if key in b['selected'] or key=='INBOX': a['selected'].append(key)
    check('INBOX' in a['selected'],'Missing inbox.')
    return a
def calendar_profile(c):
    check(c.get('kind')!='link','Private calendar links stay on this computer.')
    url=string(c['url'],4096)
    u=urlsplit(url)
    check(u.scheme=='https' and u.hostname and not u.username and not u.password and not u.query and not u.fragment,
          'Calendar URLs with credentials, queries or fragments cannot be transferred.')
    return dict(name=string(c['name']),url=url,user=string(c['user']))
def export_settings(store):
    cals=[]; skipped=0
    for c in store.get('cal',{}).values():
        try: cals.append(calendar_profile(c))
        except (Problem,ValueError): skipped+=1
    return dict(format=FORMAT,version=1,settings=values(store.get('settings',{})),
        accounts=[profile(a) for a in store.accounts() if a.get('kind')=='imap'],
        calendars=cals,omittedCalendars=skipped)
def transfer(store,data,apply=False):
    try:
        check(isinstance(data,dict) and data.get('format')==FORMAT and data.get('version')==1,'Choose a Folio settings file (version 1).')
        check(len(data['accounts'])<=100 and len(data['calendars'])<=100,'Too many profiles.')
        prefs=values(data['settings'])
        accounts=[profile(b) for b in data['accounts']]
        calendars=[calendar_profile(c) for c in data['calendars']]
    except (ValueError,TypeError,KeyError,AttributeError,IndexError):
        raise Problem('This settings file is incomplete or invalid.') from None
    stats=dict(added=0,existing=0,calendars=0,addresses=[],labels=len(prefs['labels']),views=len(prefs['custom']))
    if apply:check(not store.progress.snapshot()['running'],'Finish sync before importing settings.')
    with store.db() as c:
        c.execute('begin immediate')
        old={r['k']:json.loads(r['v']) for r in c.execute("select k,v from config where k in ('cal','settings')")}
        have=old.get('settings',{})
        # Sidebar keys may include per-account folder IDs. Keep this machine's layout.
        if 'autoImages' not in prefs['appearance'] and 'autoImages' in have.get('appearance',{}):
            prefs['appearance']['autoImages']=have.get('appearance',{}).get('autoImages',True) is True
        # Contacting websites is a choice for each computer.
        if have.get('appearance',{}).get('logos') is True:prefs['appearance']['logos']=True
        if 'sidebar' in have:prefs['sidebar']=have['sidebar']
        prefs['smartQuestions']=have.get('smartQuestions',[])
        # Local AI habits belong to this computer.
        for k in ('autoReview','aiMemory','meaning'):
            if k in have:prefs[k]=have[k]
        for k,other in [('labels','custom'),('custom','labels')]:
            check(not set(prefs[k]).intersection(have.get(other,{})),'A view and label share the same name. Import cancelled.')
            prefs[k]={**have.get(k,{}),**prefs[k]}
        keys={(a['address'].lower(),a['host'].lower()) for (raw,) in c.execute('select data from account where id>1') for a in [json.loads(raw)]}
        for a in accounts:
            k=(a['address'].lower(),a['host'].lower())
            if k in keys:
                stats['existing']+=1
                continue
            keys.add(k)
            stats['added']+=1
            stats['addresses'].append(dict(address=a['address'],host=a['host'],smtp=a['smtp']))
            if apply:c.execute('insert into account(data,secret) values(?,NULL)',(dumps(a),))
        cals=old.get('cal',{})
        for b in calendars:
            if any(c['user']==b['user'] and c['url']==b['url'] for c in cals.values()):continue
            stats['calendars']+=1
            cals[uuid.uuid4().hex]=dict(b,secret='')
        if apply:
            c.executemany('insert or replace into config values(?,?)',[('settings',dumps(prefs)),('cal',dumps(cals))])
    return stats
