"""Look up correspondents from cached headers. No network or message writes."""
import json
import re
import unicodedata
from email.utils import getaddresses
from functools import lru_cache

from smart import accepts


def fold(value):
    return ''.join(ch for ch in unicodedata.normalize('NFKD', value.casefold())
                   if not unicodedata.combining(ch))


def words(text):
    return re.findall(r'[^\W_]+', fold(text))


DOMAIN = r'[a-z0-9][a-z0-9-]*(?:\.[a-z0-9][a-z0-9-]*)*'
PERSON = r"[a-z][a-z'’-]*(?: [a-z][a-z'’-]*){0,3}"
PREFIX = re.compile(r'^(?:(?:please|can you|could you|find|search for|search|look for|look up|show me|show|'
                    r'cerca|trova|trovami|cercami|mostrami|mi|puoi|per favore|a|an|una?|'
                    r'contact|contatto|named|called|di nome) )+')
LINK = r'(?:with (?:an? )?|con (?:un[ao]? )?)'
MAIL = r'(?:e-?mail|mail)'
PATTERNS = [
    rf'({PERSON}) {LINK}({DOMAIN}) (?:{MAIL}(?: address)?|address)',
    rf'({PERSON}) {LINK}(?:indirizzo (?:{MAIL} )?|dominio |{MAIL} |address )(?:di |at |da |@)?({DOMAIN})',
    rf'({PERSON}) (?:at |from |di |della |presso |che lavora (?:da|per) |who works (?:at|for) |@)({DOMAIN})',
    rf"(?:what is |what's |qual e )?({PERSON})(?:'s)? (?:{MAIL} address|email|address)",
    rf"(?:l'|la |il )?(?:indirizzo (?:{MAIL} )?|{MAIL} )(?:di |for |of )({PERSON})",
]
INTENT = re.compile(r"\b(?:contact|contatto|contatti|address|indirizzo|dominio|works at|lavora|"
                    r"chi e|who is|personal email|company email|e-?mail di)\b|@")


def interpret(q):
    text = ' '.join(fold(q).strip(' ?!.,').split())
    text = PREFIX.sub('', text).replace("’","'")
    text = re.sub(r"^(?:what is |what's |qual e )?(.+?)'s (?:e-?mail|mail)(?: address)?$",r"contact \1",text)
    if text.startswith('contact ') and re.fullmatch(PERSON,text[8:]):
        return dict(name=text[8:])
    text = re.sub(r" at (?:an? )?([\w.-]+) email address$",r" at \1",text)
    text = re.sub(r"^(?:emails? |messages? |mail |messaggi )?(?:from|da) ", "", text)
    text = text.removesuffix('.*')
    if re.fullmatch(r'[\w.+-]+@'+DOMAIN, text):
        return dict(address=text)
    if re.fullmatch('@'+DOMAIN, text):
        return dict(domain=text[1:])
    for pattern in PATTERNS:
        m = re.fullmatch(pattern, text)
        if not m:
            continue
        name = m[1].removesuffix(' email')
        if set(words(name)) & set('how who when show find what about last week yesterday this oggi ieri invoice invoices unread pdf order orders sent received attachments messages emails mail from fatture ordini messaggi ricevuti allegati'.split()):
            continue
        if len(m.groups()) == 1:
            return dict(name=name)
        if m[2] in ('today','yesterday','ieri','oggi','attachments','attachment','allegato','allegati','unread','pdf','files','email','mail','address'):
            continue
        return dict(name=name, domain=m[2])
    if re.match(r'^(?:find (?:a )?contact|contact|contatto|cerca (?:il )?contatto|who is|chi e) ', fold(q)):
        text = re.sub(r'^(?:who is|chi e|il contatto) ', '', text)
        if re.fullmatch(PERSON, text):
            return dict(name=text)
    return None


def model_plan(q, response):
    """Only accept literal, query-grounded values. Never execute model output."""
    try:
        plan = json.loads(response.strip())
    except (ValueError, AttributeError):
        return None
    if not isinstance(plan, dict) or plan.get('intent') != 'contact':
        return None
    result = {}
    for key, pattern in [('name', PERSON), ('domain', DOMAIN), ('address', r'[\w.+-]+@'+DOMAIN)]:
        value = plan.get(key)
        if not value:
            continue
        if not isinstance(value, str) or len(value) > 160:
            return None
        value = fold(value.strip()).lstrip('@')
        if not re.fullmatch(pattern, value) or not re.search(r'(?<!\w)'+re.escape(value)+r'(?!\w)', fold(q)):
            return None
        result[key] = value
    return result or None


def prepare(c):
    # A queue entry and its message share a transaction. The index is disposable.
    if c.execute("select 1 from sqlite_master where name='people_pending'").fetchone():
        return
    c.executescript("""
        begin immediate;
        create table if not exists people_pending(id integer primary key references message on delete cascade);
        create table if not exists people_ref(
          id integer references message on delete cascade, role text, email text, name text,
          tokens text, domain text, primary key(id,role,email)) without rowid;
        create index if not exists people_email on people_ref(email);
        create index if not exists people_domain on people_ref(domain);
        create trigger if not exists people_new after insert on message begin
          insert into people_pending values(new.id) on conflict do nothing;
        end;
        create trigger if not exists people_edit after update of data on message begin
          delete from people_ref where id=new.id;
          insert into people_pending values(new.id) on conflict do nothing;
        end;
        insert or ignore into people_pending select id from message;
        commit;
    """)


def refresh(c):
    prepare(c)
    @lru_cache(maxsize=4096)
    def split(header):
        if not header:
            return []
        try:
            return getaddresses([header])
        except (ValueError, IndexError, RecursionError):
            return []

    @lru_cache(maxsize=8192)
    def keys(name, email):
        local, domain = email.rsplit('@', 1)
        return ' '+' '.join(words(name+' '+local))+' ', domain

    limit = c.execute('select max(id) from people_pending').fetchone()[0]
    if limit is None:
        return
    while True:
        c.execute('begin immediate')
        rows = c.execute("""select q.id,m.box,p.summary from people_pending q
            join message m on m.id=q.id left join preview p on p.id=q.id
            where q.id<=? order by q.id limit 500""", (limit,)).fetchall()
        if not rows:
            c.commit()
            break
        refs = []
        for i,box,summary in rows:
            if box=='draft' or not summary:
                continue
            m = json.loads(summary)
            for role, pairs in [('From', [(m.get('name',''),m.get('address',''))]),
                                ('To', split(m.get('recipients',''))), ('Cc', split(m.get('cc','')))]:
                for name, addr in pairs:
                    if not addr:continue
                    addr = addr.strip().casefold()
                    if addr.count('@') != 1 or ' ' in addr or not all(addr.split('@')):
                        continue
                    tokens, domain = keys(name, addr)
                    refs.append((i,role,addr,name,tokens,domain))
        c.executemany('insert or ignore into people_ref values(?,?,?,?,?,?)', refs)
        c.executemany('delete from people_pending where id=?', [(r[0],) for r in rows])
        c.commit()


def lookup(store, plan, scope, filters=None, labels=None):
    labels = list(labels or [])
    filters = filters or {}
    clauses, args = [], []
    if plan.get('address'):
        clauses.append('r.email=?')
        args.append(plan['address'])
        labels.append(plan['address'])
    if plan.get('domain'):
        domain = plan['domain']
        if '.' in domain:
            clauses.append("(r.domain=? or r.domain glob ?)")
            args.extend([domain,'*.'+domain])
        else:
            clauses.append("(r.domain=? or r.domain glob ? or r.domain glob ?)")
            args.extend([domain,domain+'.*','*.'+domain+'.*'])
        labels.append('@'+domain+('' if '.' in domain else '.*'))
    if plan.get('name'):
        for term in words(plan['name']):
            clauses.append('instr(r.tokens,?)>0')
            args.append(' '+term+' ')
        labels.append(plan['name'])
    if scope:
        clauses.append('m.acct=?')
        args.append(scope)
    own = {a['address'].casefold() for a in store.accounts() if a.get('address')}
    contacts, hits = {}, {}
    with store.people_lock, store.db() as c:
        refresh(c)
        c.execute('begin')
        sql = """select distinct m.acct,r.email,r.name from people_ref r
            cross join message m on m.id=r.id cross join preview p on p.id=r.id
            where """+' and '.join(clauses)+"""
            and m.box!='draft' and coalesce(json_extract(m.local,'$.folder'),
                json_extract(p.summary,'$.folder'),'') not in ('Trash','Drafts')
            and coalesce(json_extract(p.summary,'$.folder'),'') not in ('Trash','Drafts')"""
        # A display name learned from one message resolves bare addresses in others.
        names = {}
        for acct,addr,name in c.execute(sql,args):
            key = (acct,addr)
            if key not in names or (name and '@' not in name):
                names[key] = name or addr
        for (acct, addr),name in names.items():
            for i,role,stamp,local,raw in c.execute("""select r.id,r.role,m.stamp,m.local,p.summary
                from people_ref r cross join message m on r.id=m.id cross join preview p on p.id=m.id
                where r.email=? and m.acct=? and m.box!='draft'""",(addr,acct)):
                m = json.loads(raw)
                if m.get('folder') in ('Trash','Drafts'):
                    continue
                outgoing = m.get('folder')=='Sent' or m['address'].casefold() in own
                m.update(json.loads(local))
                if m.get('folder') in ('Trash','Drafts') or not accepts(filters,m,stamp,outgoing):
                    continue
                contacts[addr] = name
                hit = hits.setdefault(i,dict(id=i,acct=acct,stamp=stamp,name=m['name'],address=m['address'],
                    title=m['title'],excerpt=m.get('body','')[:250],outgoing=outgoing,
                    likely=False,related=[],people=[],headerOnly=bool(m.get('partial'))))
                hit['people'].append(dict(name=name,address=addr,role=role))
    ordered = sorted(hits.values(),key=lambda x:(x['stamp'],x['id']),reverse=True)
    return dict(contact=True, contacts=[dict(address=a,name=n) for a,n in contacts.items()],
                filters=labels,requests=False,order=False,scanned=len(ordered),partial=0,hits=ordered)
