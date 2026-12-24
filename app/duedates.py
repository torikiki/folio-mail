"""Turn English and Italian deadline phrases into dates, counted from the day a message was sent."""
import re,unicodedata
from datetime import date,timedelta

DAY=timedelta(days=1)
WEEKDAYS={name:n for n,names in enumerate((
    'monday lunedi','tuesday martedi','wednesday mercoledi','thursday giovedi',
    'friday venerdi','saturday sabato','sunday domenica')) for name in names.split()}
MONTHS={name:n for n,names in enumerate((
    'january gennaio jan gen','february febbraio feb','march marzo mar','april aprile apr','may maggio mag',
    'june giugno jun giu','july luglio jul lug','august agosto aug ago','september settembre sept sep set',
    'october ottobre oct ott','november novembre nov','december dicembre dec dic'),1) for name in names.split()}
MONTH='('+'|'.join(sorted(MONTHS,key=len,reverse=True))+')'
WEEKDAY=r'\b('+'|'.join(WEEKDAYS)+r')\b'
YEAR=r'(?:,?\s+(20\d\d))?\b'
CUE=re.compile(r'\b(?:by|before|until|due (?:by|on|before|date|today|tomorrow)|deadline|no later than|within|entro|prima d\w+|scadenza|scade)\b')
NUMBER={'a':1,'one':1,'un':1,'una':1,'two':2,'due':2,'three':3,'tre':3}

def norm(text):
    return ''.join(c for c in unicodedata.normalize('NFKD',text.casefold()) if not unicodedata.combining(c))

def dated(base,day,month,year=None):
    try: result=date(int(year) if year else base.year,int(month),int(day))
    except ValueError: return None
    if not year and (base-result).days>60:
        try: result=result.replace(year=base.year+1)
        except ValueError: return None
    return result

def find(q,base):
    m=re.search(r'\b(20\d\d)-(\d\d)-(\d\d)\b',q)
    if m: return dated(base,m[3],m[2],m[1])
    m=re.search(r'\b(\d{1,2})(?:st|nd|rd|th|°)?\s+(?:of\s+|di\s+)?'+MONTH+r'\b\.?'+YEAR,q)
    if m: return dated(base,m[1],MONTHS[m[2]],m[3])
    m=re.search(r'\b'+MONTH+r'\.?\s+(\d{1,2})(?:st|nd|rd|th)?\b(?!:)'+YEAR,q)
    if m: return dated(base,m[2],MONTHS[m[1]],m[3])
    # Day first, as written in Italy. Swap only when that cannot be a date.
    m=re.search(r'\b(\d{1,2})(?:/(\d{1,2})(?:/(20\d\d|\d\d))?|\.(\d{1,2})\.(20\d\d|\d\d))\b',q)
    if m and m[0]!='24/7':
        day,month,year=m[1],m[2] or m[4],m[3] or m[5]
        if int(month)>12: day,month=month,day
        return dated(base,day,month,'20'+year if year and len(year)==2 else year)
    if re.search(r'\b(?:dopodomani|day after tomorrow)\b',q): return base+2*DAY
    if re.search(r'\b(?:tomorrow|domani|domattina)\b',q): return base+DAY
    if re.search(r'\b(?:today|tonight|oggi|stasera|eod|end of (?:the )?day|(?:in|fine) giornata)\b',q): return base
    m=re.search(r'\b(\d{1,3}|'+'|'.join(NUMBER)+r')\s+(hours?|ore|days?|giorn[oi]|weeks?|settiman[ae])\b',q)
    if m:
        n=int(m[1]) if m[1].isdigit() else NUMBER[m[1]]
        if m[2] in ('hour','hours','ore'): n=-(-n//24)
        elif m[2][0] in 'ws': n*=7
        return base+n*DAY
    monday=base-base.weekday()*DAY
    upcoming=re.search(r'\b(?:next week|prossima settimana|settimana prossima)\b',q)
    m=re.search(WEEKDAY,q)
    # "Second Sunday of March" and "every Friday" are not the coming weekday.
    if m and re.search(r'\b(?:first|second|third|fourth|last|every|each|prim[oa]|second[oa]|terz[oa]|quart[oa]|ultim[oa]|ogni|scors[oa])\s+'+m[1]+r'\b|\b'+m[1]+r'\s+scors[oa]\b',q): return None
    if m:
        if upcoming: return monday+(7+WEEKDAYS[m[1]])*DAY
        return base+((WEEKDAYS[m[1]]-base.weekday()-1)%7+1)*DAY
    if upcoming: return monday+11*DAY
    if re.search(r'\b(?:end of (?:the |this )?week|fine settimana)\b',q):
        return max(base,monday+4*DAY)
    if re.search(r'\b(?:end of (?:the |this )?month|fine (?:del )?mese)\b',q):
        return (base.replace(day=1)+32*DAY).replace(day=1)-DAY

def parse(text,base,cue=False):
    """Return a date on or after base, or None. With cue, require a word such as "by" or "entro"."""
    q=norm(text)
    if cue:
        m=CUE.search(q)
        if not m: return None
        q=q[m.start():]
    result=find(q,base)
    return result if result and base<=result<=base+400*DAY else None
