"""Update the Windows app from its GitHub releases, when asked in Settings.

Folio downloads and checks the new version, then closes. A copy of this file, run by a copy of the bundled Python
outside the program folder, swaps the files and opens the new version. The previous version returns if it does not load.
That part uses only the standard library.
"""
import json,os,re,shutil,subprocess,sys,time,zipfile
from hashlib import sha256
from pathlib import Path

VERSION='0.18.12'
REPO='torikiki/folio-mail'
BASE=Path(__file__).resolve().parents[1]
NEW,OLD='_new','_previous'
MIB=1024**2
NEEDED=('Folio.exe','app/folio.py','app/ui.js','app/index.html','app/update.py','native/WebView2Loader.dll','runtime/pythonw.exe','vendor/icalendar/__init__.py')

def number(text):
    found=re.fullmatch(r'v?(\d{1,4})\.(\d{1,4})\.(\d{1,4})',text or '')
    return tuple(map(int,found.groups())) if found else None

def package(version):return f'Folio-{version}-Windows-x64'

def fetch(url,limit,sink=None):
    """Read from GitHub only. Nothing about the user is sent."""
    from http.client import HTTPSConnection
    from urllib.parse import urljoin,urlsplit
    from engine import check,Problem,tls
    for _ in range(5):
        u=urlsplit(url)
        host=u.hostname or ''
        check(u.scheme=='https' and u.port in (None,443) and (host in ('api.github.com','github.com') or host.endswith('.githubusercontent.com')),
              'GitHub sent an unexpected address. Nothing was installed.')
        conn=HTTPSConnection(host,443,context=tls(),timeout=30)
        try:
            conn.request('GET',u.path+('?'+u.query if u.query else ''),headers={'User-Agent':'Folio','Accept':'application/vnd.github+json' if host=='api.github.com' else '*/*'})
            res=conn.getresponse()
            if res.status in (301,302,303,307,308):
                url=urljoin(url,res.getheader('Location') or '')
                continue
            check(res.status not in (403,429),'GitHub is limiting requests. Try again in an hour.')
            check(res.status==200,'GitHub returned HTTP '+str(res.status)+'. Try again later.')
            total,parts=0,[]
            while chunk:=res.read(MIB):
                total+=len(chunk)
                check(total<=limit,'The download is larger than expected. Nothing was installed.')
                sink(chunk) if sink else parts.append(chunk)
            return b''.join(parts)
        finally:conn.close()
    raise Problem('GitHub redirects too often. Try again later.')

def latest():
    from engine import check
    data=json.loads(fetch(f'https://api.github.com/repos/{REPO}/releases/latest',2*MIB))
    found=number(data.get('tag_name'))
    check(found and not data.get('draft') and not data.get('prerelease'),'GitHub has no finished Folio release.')
    version='.'.join(map(str,found))
    files={a['name']:a for a in data.get('assets',[])}
    zipped,sums=files.get(package(version)+'.zip'),files.get(package(version)+'.zip.sha256')
    check(zipped and sums,'This release is not complete yet. Try again in a few minutes.')
    start=f'https://github.com/{REPO}/releases/download/v{version}/'
    check(all(a['browser_download_url']==start+a['name'] for a in (zipped,sums)),'GitHub sent an unexpected address. Nothing was installed.')
    return dict(version=version,newer=found>number(VERSION),notes=str(data.get('body') or '').replace('\r','').strip().split('\n\n')[0][:2000],
                size=int(zipped['size']),url=start+zipped['name'],sums=start+sums['name'],digest=zipped.get('digest') or '')

def supported(store):
    return os.name=='nt' and hasattr(store,'desktop_test') and (BASE/'runtime'/'pythonw.exe').is_file() and not (BASE/'.git').exists()

def workspace(store):return Path(store.path).parent/'update'

def info(store):
    new=latest()
    return dict(current=VERSION,version=new['version'],newer=new['newer'],notes=new['notes'],size=new['size'],can=supported(store),
                page=f'https://github.com/{REPO}/releases/latest')

def unpack(archive,version,target):
    from engine import check
    top=package(version)+'/'
    with zipfile.ZipFile(archive) as z:
        items=[i for i in z.infolist() if not i.is_dir()]
        check(sum(i.file_size for i in items)<=600*MIB and len(items)<=20000,'The download is larger than expected. Nothing was installed.')
        for i in items:
            parts=i.filename.split('/')
            check(i.filename.startswith(top) and len(parts)>1 and all(p not in ('','.','..') and not re.search(r'[\\:*?"<>|\x00-\x1f]',p) for p in parts)
                  and parts[1] not in (NEW,OLD),'The download contains an unexpected file. Nothing was installed.')
        for i in items:
            dest=target.joinpath(*i.filename.split('/')[1:])
            dest.parent.mkdir(parents=True,exist_ok=True)
            with z.open(i) as source,open(dest,'wb') as out:shutil.copyfileobj(source,out)
    check(all((target/n).is_file() for n in NEEDED) and f"VERSION='{version}'" in (target/'app/update.py').read_text(encoding='utf-8'),
          'The download is not a complete Folio version. Nothing was installed.')

def prepare(store,wanted):
    """Download, check and unpack. The running version is not touched."""
    from engine import check,Problem
    import recovery
    check(supported(store),'Updates work in the Windows app. Open Folio with Folio.exe.')
    check(store.update_lock.acquire(False),'An update is already being prepared.')
    home=workspace(store)
    try:
        new=latest()
        check(new['newer'],'You already have the latest version.')
        check(new['version']==wanted,'A newer version has just appeared. Choose Update again.')
        clear(home,True)
        check(not home.exists(),'Files of an earlier update are still in use. Restart your computer, then update again.')
        home.mkdir(parents=True)
        staged=BASE/NEW
        try:
            if staged.exists():clear(staged)
            staged.mkdir()
        except OSError:raise Problem('Folio cannot change its own folder. Move the Folio folder to a place such as Documents, then update.') from None
        check(min(shutil.disk_usage(p).free for p in (BASE,home))>500*MIB,'Not enough free disk space for the update.')
        archive=home/'package.zip'
        total=sha256()
        with open(archive,'wb') as out:
            def sink(chunk):
                total.update(chunk);out.write(chunk)
            fetch(new['url'],min(new['size'],300*MIB),sink)
        listed=fetch(new['sums'],4096).decode('ascii','replace').split()
        check(listed[:2]==[total.hexdigest(),package(wanted)+'.zip'] and new['digest'] in ('','sha256:'+total.hexdigest()),
              'The download is damaged. Nothing was installed. Try again.')
        unpack(archive,wanted,staged)
        archive.unlink()
        recovery.backup(store)
        check(not store.backup_status,'Folio could not make a backup first. '+str(store.backup_status))
        shutil.copytree(BASE/'runtime',home/'runtime')
        shutil.copyfile(BASE/'app'/'update.py',home/'helper.py')
        store.update_ready=wanted
        return dict(version=wanted)
    except Exception:
        clear(BASE/NEW,True)
        clear(home,True)
        raise
    finally:store.update_lock.release()

def hand_over(store):
    """Start the helper. It waits until this process has closed the profile."""
    from engine import check
    version=getattr(store,'update_ready','')
    check(version and (BASE/NEW).is_dir(),'Prepare the update again.')
    home=workspace(store)
    subprocess.Popen([str(home/'runtime'/'pythonw.exe'),'-B',str(home/'helper.py'),str(BASE),str(home),version,'test' if store.desktop_test else ''],
                     cwd=str(home),close_fds=True,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    store.update_ready=''

def loaded(store):
    """The window has loaded its mail. Tell a waiting helper, or tidy up after it."""
    home=workspace(store)
    if not home.is_dir() or store.update_lock.locked() or getattr(store,'update_ready',''):return
    if (home/'result.json').is_file():(home/'started').write_text(VERSION,encoding='ascii')
    else:clear(home,True)

def result(store):
    path=workspace(store)/'result.json'
    try:data=json.loads(path.read_text(encoding='utf-8'))
    except (OSError,ValueError):return None
    path.unlink(missing_ok=True)
    return data

# --- The helper. Only the standard library from here on.

def clear(path,quiet=False):
    """Delete a folder, including read-only parts. OneDrive marks the folders it syncs as read-only, copies keep
    the mark, and Windows refuses to delete them. With quiet, whatever is still in use stays."""
    def retry(action,name,error):
        try:
            if action not in (os.unlink,os.rmdir):raise error
            os.chmod(name,0o700);action(name)
        except OSError:
            if not quiet:raise
    shutil.rmtree(path,onexc=retry)

def patient(action,*args,seconds=30):
    # Windows can hold a file for a moment after a program closes, for example while it is scanned.
    until=time.monotonic()+seconds
    while True:
        try:return action(*args)
        except OSError:
            if time.monotonic()>until:raise
            time.sleep(.25)

def closed(lock,seconds):
    """Wait until no Folio window uses this profile."""
    def attempt():
        with open(lock,'a+b') as f:
            if os.name=='nt':
                import msvcrt
                f.seek(0);msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
                f.seek(0);msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)
    try:patient(attempt,seconds=seconds)
    except OSError:return False
    return True

def swap(base,seconds=30):
    """Move the new files in and the old ones to _previous. Undo everything if one move fails."""
    new,old=base/NEW,base/OLD
    if old.exists():patient(clear,old,seconds=seconds)
    old.mkdir()
    moved=[]
    def move(a,b):
        patient(os.rename,a,b,seconds=seconds);moved.append((a,b))
    try:
        for item in sorted(new.iterdir()):
            here=base/item.name
            if here.exists():move(here,old/item.name)
            move(item,here)
    except OSError:
        for a,b in reversed(moved):patient(os.rename,b,a,seconds=seconds)
        raise
    clear(new,True)

def restore(base,seconds=30):
    """Put the previous version back."""
    failed=base/NEW
    if failed.exists():patient(clear,failed,seconds=seconds)
    failed.mkdir()
    for item in sorted((base/OLD).iterdir()):
        here=base/item.name
        if here.exists():patient(os.rename,here,failed/item.name,seconds=seconds)
        patient(os.rename,item,here,seconds=seconds)
    clear(failed,True)
    clear(base/OLD,True)

def start(base,test):
    return subprocess.Popen([str(base/'Folio.exe')]+(['--test-profile'] if test else []),cwd=str(base))

def stop(proc):
    if os.name=='nt':
        subprocess.run(['taskkill','/PID',str(proc.pid),'/T','/F'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=0x08000000,check=False)
    else:proc.kill()

def opened(home,version,proc,seconds):
    until=time.monotonic()+seconds
    while time.monotonic()<until:
        try:
            if (home/'started').read_text(encoding='ascii')==version:return True
        except OSError:pass
        # Folio.exe leaves early if someone else opened the window first. Give that window a moment.
        if proc.poll() is not None:until=min(until,time.monotonic()+15)
        time.sleep(.25)
    return False

def apply(base,home,version,test=False,wait=120,seconds=30):
    note=lambda **data:(home/'result.json').write_text(json.dumps(data),encoding='utf-8')
    lock=home.parent/'instance.lock'
    if not closed(lock,wait):
        note(error='Folio did not close, so the update was not installed.')
        return False
    try:swap(base,seconds)
    except OSError:
        note(error='Windows did not allow the program files to be replaced. The update was not installed.')
        start(base,test)
        return False
    (home/'started').unlink(missing_ok=True)
    note(version=version)
    proc=None
    try:
        proc=start(base,test)
        if opened(home,version,proc,wait):return True
    except OSError:pass
    if proc:stop(proc)
    closed(lock,wait)
    try:restore(base,seconds)
    except OSError:
        note(error='The update did not work and the previous version could not be put back completely. Extract the Folio ZIP again.')
        return False
    note(error=f'Folio {version} did not open on this computer, so the previous version is back.')
    start(base,test)
    return False

if __name__=='__main__':apply(Path(sys.argv[1]),Path(sys.argv[2]),sys.argv[3],sys.argv[4]=='test')
