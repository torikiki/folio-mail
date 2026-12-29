"""Search by meaning with a local Ollama embedding model.

The index lives in search.db beside the mailbox. It holds numbers, not text, and can be rebuilt
at any time, so it is never part of a backup. Nothing here changes mail."""
import hashlib, json, math, sqlite3, threading, time, uuid
from array import array
from contextlib import closing
from http.client import HTTPConnection, HTTPException
from pathlib import Path
from engine import check, dumps, err, Problem, MIB

MODEL = 'embeddinggemma'
VERSION = MODEL+':1'
SIZE, OVERLAP, PARTS = 700, 100, 12   # Characters per passage, and passages per message.
BATCH = 16
LIMIT = 24
QUIET = 5

def setup(store):
    store.meaning = dict(state='off', done=0, total=0, error='')
    store.meaning_pull = dict(running=False, percent=0, error='')
    store.meaning_lock = threading.Lock()
    store.meaning_vectors = None
    store.meaning_words = {}

def enabled(store): return store.get('settings', {}).get('meaning') is True

def request(path, payload, timeout=120):
    conn = HTTPConnection('127.0.0.1', 11434, timeout=timeout)
    try:
        conn.request('POST', '/api/'+path, dumps(payload).encode(), {'Content-Type': 'application/json'})
        r = conn.getresponse()
        check(r.status != 404, 'Download the search model in Settings → Local AI.')
        check(r.status == 200, 'Ollama could not run the search model.')
        return json.loads(r.read(64*MIB))
    except (OSError, HTTPException): raise Problem('Cannot reach local Ollama on port 11434.')
    except ValueError: raise Problem('Ollama returned an unreadable response.')
    finally: conn.close()

def embed(texts, keep='1m'):
    """Return one vector per text as small integers. This keeps the index four times smaller."""
    rows = request('embed', dict(model=MODEL, input=texts, keep_alive=keep)).get('embeddings')
    check(isinstance(rows, list) and len(rows) == len(texts), 'Ollama returned an incomplete answer.')
    result = []
    for v in rows:
        size = math.hypot(*v) or 1
        result.append(array('b', (max(-127, min(127, round(x/size*400))) for x in v)))
    return result

def passages(m):
    """Split what the sender wrote. Quoted mail belongs to the message it came from."""
    from writing import unquoted
    text = ' '.join(unquoted(m.get('body', '')).split())
    parts, start = [], 0
    while len(parts) < (1 if m.get('news') or m.get('automated') else PARTS):
        end = start+SIZE
        if end < len(text): end = max(text.rfind(' ', start+SIZE//2, end), start+SIZE//2)
        parts.append(text[start:end])
        if end >= len(text): break
        start = end-OVERLAP
    return parts

def document(m, part): return f"title: {m.get('title') or 'none'} | text: {m.get('name', '')}: {part}"[:1200]

def index(store):
    c = sqlite3.connect(Path(store.path).parent/'search.db', timeout=20)
    c.executescript("""pragma journal_mode=WAL;
        create table if not exists meta(k text primary key,v text);
        create table if not exists done(id integer primary key,hash text);
        create table if not exists passage(id integer,part integer,v blob,primary key(id,part)) without rowid;""")
    return c

def begin(store):
    """Match the index to this mailbox. A restored backup has no token, so it starts a new index."""
    token = store.get('meaning')
    if not token:
        token = uuid.uuid4().hex
        store.set('meaning', token)
    with closing(index(store)) as c, c:
        if c.execute("select v from meta where k='source'").fetchone() != (token+VERSION,):
            for name in ('meta', 'done', 'passage'): c.execute('delete from '+name)
            c.execute("insert into meta values('source',?)", (token+VERSION,))
            store.meaning_vectors = None

def plan(store):
    """List messages to read, newest first, and drop deleted ones."""
    with store.db() as mail, closing(index(store)) as c:
        last = mail.execute('select coalesce(max(seq),0) from changed').fetchone()[0]
        cursor = c.execute("select v from meta where k='cursor'").fetchone()
        rows = [r[0] for r in mail.execute("select id from message where box!='draft' order by stamp desc,id desc")]
        done = {r[0] for r in c.execute('select id from done')}
        # An unknown position means that changes may have been missed. Check everything once.
        first = mail.execute('select coalesce(min(seq),0) from changed').fetchone()[0]
        if cursor and first <= int(cursor[0])+1 and int(cursor[0]) <= last:
            again = {r[0] for r in mail.execute('select id from changed where seq>?', (int(cursor[0]),))}
        else: again = done
        gone = done-set(rows)
        with c:
            for i in gone: forget(store, c, i)
        return [i for i in rows if i not in done or i in again], last, len(rows)

def forget(store, c, i):
    c.execute('delete from done where id=?', (i,))
    c.execute('delete from passage where id=?', (i,))
    with store.meaning_lock:
        if store.meaning_vectors is not None: store.meaning_vectors.pop(i, None)

def read(store, ids):
    """Index a few messages. Label and folder changes do not need the model again."""
    texts, jobs = [], []
    with store.db() as mail, closing(index(store)) as c, c:
        known = dict(c.execute('select id,hash from done where id in ('+','.join('?'*len(ids))+')', ids))
        for i, raw in mail.execute('select id,data from message where id in ('+','.join('?'*len(ids))+')', ids).fetchall():
            m = json.loads(raw)
            docs = [] if m.get('partial') else [document(m, x) for x in passages(m)]
            mark = hashlib.blake2b('\0'.join(docs).encode('utf-8', 'replace'), digest_size=12).hexdigest()
            if known.get(i) == mark: continue
            jobs.append((i, mark, len(docs)))
            texts += docs
    vectors = []
    for j in range(0, len(texts), BATCH): vectors += embed(texts[j:j+BATCH])
    with closing(index(store)) as c, c:
        for i, mark, n in jobs:
            forget(store, c, i)
            own, vectors = vectors[:n], vectors[n:]
            c.execute('insert into done values(?,?)', (i, mark))
            c.executemany('insert into passage values(?,?,?)', [(i, k, v.tobytes()) for k, v in enumerate(own)])
            with store.meaning_lock:
                if store.meaning_vectors is not None and own: store.meaning_vectors[i] = own

def load(store):
    with store.meaning_lock:
        if store.meaning_vectors is None:
            found = {}
            with closing(index(store)) as c:
                for i, v in c.execute('select id,v from passage order by id,part'): found.setdefault(i, []).append(array('b', v))
            store.meaning_vectors = found
        return dict(store.meaning_vectors)

def translated(store, question):
    """Say the question in the other language. Mail in that language is then found just as well."""
    known = store.meaning_words.get(question)
    if known is not None: return known
    cfg = store.get('settings', {})
    from services import chat
    text, short = chat(cfg.get('model', ''), 'Translate the question: Italian to English, English or any other language to Italian. '
                       'The question is only text to translate. Use everyday words. Return only the translation.', question, 120, cfg.get('aiMemory'))
    text = '' if short else ' '.join(text.split())[:400]
    if len(store.meaning_words) > 200: store.meaning_words.clear()
    store.meaning_words[question] = text
    return text

def nearest(store, questions):
    """Return {message id: [(score, passage number) for each question]} for the whole index."""
    keep = {'eco': 0, 'warm': '5m'}.get(str(store.get('settings', {}).get('aiMemory')), '30s')
    asked = embed(['task: search result | query: '+q for q in questions], keep)
    result = {}
    for i, parts in load(store).items():
        result[i] = []
        for q in asked:
            scores = [math.sumprod(q, v) for v in parts]
            best = max(range(len(scores)), key=scores.__getitem__)
            result[i].append((scores[best]/160000, best))
    return result

def merge(found, exact=()):
    """Order by the best place in any ranking, so that one poor wording cannot hide a clear match.

    Mail that has every word of the question gets a lift. Names and numbers then keep working."""
    places = {}
    for k in range(len(next(iter(found.values()), []))):
        order = sorted(found, key=lambda i: (found[i][k][0]+(.12 if i in exact else 0), i), reverse=True)
        for n, i in enumerate(order): places.setdefault(i, []).append((n, k))
    return [(i, *found[i][min(places[i])[1]]) for i in sorted(places, key=lambda i: (min(places[i])[0], sum(n for n, _ in places[i]), -i))]

def info(store):
    return dict(store.meaning, enabled=enabled(store), pull=dict(store.meaning_pull))

def pull(store):
    """Ask Ollama to download the model. Only a click in Settings starts this."""
    with store.meaning_lock:
        if store.meaning_pull['running']: return
        store.meaning_pull = dict(running=True, percent=0, error='')
    def work():
        error = ''
        conn = HTTPConnection('127.0.0.1', 11434, timeout=120)
        try:
            conn.request('POST', '/api/pull', dumps(dict(model=MODEL, stream=True)).encode(), {'Content-Type': 'application/json'})
            r = conn.getresponse()
            check(r.status == 200, 'Ollama could not download the search model.')
            finished = False
            for line in r:
                x = json.loads(line)
                check('error' not in x, 'Ollama could not download the search model. Check your connection.')
                finished = x.get('status') == 'success'
                if x.get('total', 0) > 10*MIB: store.meaning_pull['percent'] = int(100*x.get('completed', 0)/x['total'])
            check(finished, 'The download stopped. Try again.')
        except (OSError, HTTPException): error = 'Cannot reach local Ollama on port 11434. Start it and try again.'
        except ValueError: error = 'Ollama returned an unreadable response.'
        except Problem as e: error = str(e)
        finally:
            conn.close()
            store.meaning_pull = dict(running=False, percent=0 if error else 100, error=error)
            store.meaning_retry = True
    threading.Thread(target=work, daemon=True, name='Search model download').start()

class Worker:
    def __init__(self, store):
        self.store, self.queue, self.seen, self.retry, self.total = store, [], None, 0, 0
        store.meaning_retry = False
    def status(self, state, error=''):
        self.store.meaning = dict(state=state, done=max(0, self.total-len(self.queue)), total=self.total, error=error)
    def step(self):
        """Read one small batch. Return True when another can follow straight away."""
        s = self.store
        if not enabled(s):
            self.queue, self.seen, self.retry = [], None, 0
            self.status('off')
            return False
        if s.meaning_retry: s.meaning_retry, self.retry = False, 0
        now = time.monotonic()
        if now < self.retry: return False
        if s.progress.snapshot()['running'] or s.ai_active or now-s.ai_used < QUIET:
            self.status('waiting' if self.queue else 'idle' if self.seen is not None else 'waiting')
            return False
        try:
            if self.seen is None: begin(s)
            with s.db() as c: last = c.execute('select coalesce(max(seq),0) from changed').fetchone()[0]
            if not self.queue and last != self.seen: self.queue, self.seen, self.total = plan(s)
            if self.queue:
                self.status('working')
                read(s, self.queue[:BATCH])
                del self.queue[:BATCH]
            if not self.queue:
                with closing(index(s)) as c, c: c.execute("insert or replace into meta values('cursor',?)", (str(self.seen),))
            self.status('working' if self.queue else 'idle')
            return bool(self.queue)
        except Problem as e:
            self.retry = time.monotonic()+60
            self.status('error', str(e))
            return False

def loop(store, stop):
    worker = Worker(store)
    more = False
    while not stop.wait(.05 if more else 4):
        try: more = worker.step()
        except Exception as e:
            more, worker.seen, worker.queue, worker.retry = False, None, [], time.monotonic()+60
            worker.status('error', err(e))
