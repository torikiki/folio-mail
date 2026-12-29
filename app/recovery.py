"""Local snapshots and SMTP submission history. No network retries."""
from contextlib import closing
from pathlib import Path
import sqlite3,os,shutil,time,threading,json,uuid
from engine import check,dumps,err,Problem

def setup(store):
    store.edit_lock=threading.RLock()
    store.backup_lock=threading.Lock()
    store.backup_status=''
    with store.db() as c:
        c.executescript("""
        create table if not exists attempts(ticket text primary key, acct integer references account on delete cascade,
            title text, stamp integer, status text, note text);
        update attempts set status='Check delivery', note='Folio stopped during submission. Check with the recipient before resending.'
            where status in ('Preparing','Sending');
        """)
        c.execute("""insert or ignore into attempts select d.ticket,m.acct,json_extract(m.data,'$.title'),m.stamp,
          'Check delivery','Unresolved submission from an earlier version.' from delivery d join message m on
          m.uid=d.ticket and m.box='draft' where d.status='pending'""")

def history(store):
    with store.db() as c:
        return [dict(r) for r in c.execute("""select a.*,m.id as draftId from attempts a
        left join message m on m.box='draft' and m.uid=a.ticket order by
        a.status='Check delivery' desc, a.stamp desc limit 100""")]

def record(c,p,status,note=''):
    c.execute("insert or replace into attempts values(?,?,?,?,?,?)",
        (p['key'],int(p['acct']),p['title'],int(time.time()),status,note))

# A chosen folder carries this file. It proves that the right drive is connected and that no other
# profile keeps its copies there, because the daily rotation deletes by file name.
MARK='.folio-backups'
KEEP=(1,2,7)

def default_location(store):
    return Path(store.path).parent/'Backups'

def plan(store):
    return store.get('backupPlan',{})

def location(store):
    folder=plan(store).get('folder')
    return Path(folder) if folder else default_location(store)

def owner(path):
    try:return (path/MARK).read_text(encoding='ascii').strip()
    except (OSError,ValueError):return None

def available(store):
    p=plan(store)
    return not p.get('folder') or owner(Path(p['folder']))==p['id']

def offline(store):
    return 'The backup folder is not available: '+str(location(store))+'. Connect the drive or choose another folder.'

def copies(path):
    try:return [dict(name=f.name,size=f.stat().st_size) for f in sorted(path.glob('Folio-*.db'),key=lambda f:f.name,reverse=True)]
    except OSError:return []

def configure(store,p):
    folder,keep=p['folder'],p['keep']
    check(isinstance(folder,str) and len(folder)<=1000 and '\x00' not in folder,'Invalid backup folder.')
    check(type(keep) is int and keep in KEEP,'Choose how many daily copies to keep.')
    old=plan(store)
    ident=old.get('id') or uuid.uuid4().hex
    # Copy as path in File Explorer adds quotes.
    folder=folder.strip().strip('"').strip()
    path=Path(folder)
    if folder:folder=str(path)
    if not folder or path==default_location(store):folder=''
    elif folder!=old.get('folder'):
        check(path.is_absolute(),'Enter the full path of the folder, including the drive.')
        try:
            check(path.parent.is_dir(),'This folder does not exist. Check the path and the drive.')
            path.mkdir(mode=0o700,exist_ok=True)
            mine=owner(path)
            check(mine==ident or not (path/MARK).exists() and not any(path.glob('Folio-*.db')),
                  'This folder already holds Folio backups. Choose an empty folder.')
            (path/MARK).write_text(ident,encoding='ascii')
        except OSError:raise Problem('Folio cannot save files in this folder. Choose another one.')
    before=str(location(store))
    new=dict(folder=folder,keep=keep,id=ident,previous=old.get('previous',''))
    moved=folder!=old.get('folder','')
    if moved:new['previous']=before
    store.set('backupPlan',new)
    if moved:
        store.backup_status=''
        daily(store)

def info(store):
    p=plan(store)
    path=location(store)
    left=copies(Path(p['previous'])) if p.get('previous') and p['previous']!=str(path) else []
    return dict(directory=str(path),folder=p.get('folder',''),keep=p.get('keep',2),default=str(default_location(store)),
                busy=store.backup_lock.locked(),error=store.backup_status if available(store) else offline(store),
                previous=dict(directory=p['previous'],count=len(left),size=sum(x['size'] for x in left)) if left else None,
                copies=copies(path)[:10])

def backup(store,manual=False):
    if not store.backup_lock.acquire(False):
        if manual:raise Problem('A backup is already running.')
        return
    temp=None
    try:
        path=location(store)
        # Never recreate a chosen folder. A missing one usually means that its drive is not connected.
        check(available(store),offline(store))
        if path==default_location(store):path.mkdir(mode=0o700,parents=True,exist_ok=True)
        day=time.strftime('%Y%m%d')
        if not manual and any(path.glob('Folio-'+day+'-auto.db')):return
        dest=path/('Folio-'+day+('-manual-'+time.strftime('%H%M%S') if manual else '-auto')+'.db')
        check(not dest.exists(),'A backup with this name exists. Wait a second and try again.')
        temp=path/'.incomplete'
        temp.unlink(missing_ok=True)
        with store.db() as c:
            size=c.execute('pragma page_count').fetchone()[0]*c.execute('pragma page_size').fetchone()[0]
            check(shutil.disk_usage(path).free>size+256*1024**2,'Not enough free disk space for a backup.')
            with closing(sqlite3.connect(temp)) as out:
                c.backup(out,pages=512,sleep=.1)
                out.execute('pragma journal_mode=delete')
                # Restored snapshots must never replay historical IMAP operations.
                with out:
                    out.execute("update account set data=json_set(data,'$.twoWay',json('false'),'$.syncDrafts',json('false'),'$.verifiedMoves',json('false')) where id>1")
                    out.execute('delete from move_attempt')
                    out.execute('delete from pending')
                    out.execute('delete from outgoing')
                    out.execute('delete from mirrors')
                    out.execute("update message set data=json_remove(data,'$.mirror') where box='draft'")
                check(out.execute('pragma quick_check').fetchone()[0]=='ok','Backup verification failed.')
        os.replace(temp,dest)
        for old in sorted(path.glob('Folio-????????-auto.db'),reverse=True)[plan(store).get('keep',2):]:
            old.unlink(missing_ok=True)
        store.backup_status=''
    except Exception as e:
        store.backup_status=err(e)
        if manual:raise
    finally:
        if temp:
            try:temp.unlink(missing_ok=True)
            except OSError:pass
        store.backup_lock.release()

def daily(store):
    threading.Thread(target=backup,args=(store,),daemon=True,name='Daily backup').start()
