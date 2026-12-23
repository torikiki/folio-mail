"""Reproduce the Windows GUI launcher with pip's distlib 0.4.4 and ImageMagick.
Only the launcher icon resources and display metadata are customized.
"""
from pathlib import Path
import struct, subprocess, zipfile, io, shutil
import pip._vendor.distlib as distlib

here=Path(__file__).resolve().parent
folder=Path(distlib.__file__).parent
exe=bytearray((folder/'w64.exe').read_bytes())
shutil.copyfile(folder/'LICENSE.txt',here/'distlib-LICENSE.txt')
def read(fmt,offset):
    return struct.unpack_from('<'+fmt,exe,offset)
def patch(offset,data):
    exe[offset:offset+len(data)]=data

pe=read('I',60)[0]
assert read('H',pe+4)==(0x8664,)
sections=pe+24+read('H',pe+20)[0]
for num in range(read('H',pe+6)[0]):
    name,sz,rva,length,pos=read('8s4I',sections+40*num)
    if name.startswith(b'.rsrc'): break
else: raise ValueError('Missing resources')
def leaf(*ids):
    offset=pos
    for target in ids:
        count=sum(read('HH',offset+12))
        children=dict(read('II',offset+16+8*i) for i in range(count))
        offset=pos+(children[target]&0x7fffffff)
    address,length=read('II',offset)
    return pos+address-rva,length

ico=bytearray(struct.pack('<HHH',0,1,3))
group=bytearray(ico)
images=bytearray()
for n,idx in [(16,7),(32,6),(48,5)]:
    at,size=leaf(3,idx,0)
    assert read('III',at)==(40,n,n*2)
    raw=subprocess.check_output(['convert','-background','none','-size','384x384','xc:none','-draw',
        'scale 4,4 fill "#5343bb" roundrectangle 3,3 93,93 22,22 fill white polygon 22,22 76,22 61,36 37,36 22,51 fill "#ddd8ff" polygon 22,59 39,42 66,42 52,56 39,56 39,74 22,74 fill "#9cf2cf" circle 69,69 77,69','-resize',str(n)+'x'+str(n),'-flip','-depth','8','BGRA:-'])
    assert len(raw)==n*n*4
    mask=bytearray(((n+31)//32)*4*n)
    for i in range(n*n):
        if raw[4*i+3]<32:mask[i//n*((n+31)//32)*4+i%n//8]|=128>>(i%8)
    data=exe[at:at+40]+raw+mask
    assert len(data)==size
    patch(at,data)
    common=struct.pack('<BBBBHHI',n,n,0,0,1,32,size)
    ico+=common+struct.pack('<I',6+3*16+len(images))
    group+=common+struct.pack('<H',idx)
    images+=data
at,size=leaf(14,101,0)
patch(at,group.ljust(size,b'\0'))
(here/'folio.ico').write_bytes(ico+images)
for old,new in [('Simple Launcher Executable','Folio Mail'),('Simple Launcher User','Folio'),('Simple Launcher','Folio')]:
    a=old.encode('utf-16le')
    exe=exe.replace(a,new.encode('utf-16le').ljust(len(a),b'\0'))
# The interpreter is always the bundled pythonw.exe, resolved against Folio.exe.
data=io.BytesIO()
with zipfile.ZipFile(data,'w',zipfile.ZIP_STORED) as z:
    z.writestr(zipfile.ZipInfo('__main__.py'),b'from launch import main\nmain()\n')
(here.parent/'Folio.exe').write_bytes(exe+b'#!<launcher_dir>\\runtime\\pythonw.exe -B\n'+data.getvalue())
