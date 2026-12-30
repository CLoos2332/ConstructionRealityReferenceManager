"""Patch one icon resource into a Go-built unsigned PE32+ launcher.

No build runtime dependency. Does not modify code or data apart from normal
IMAGE_RESOURCE_DIRECTORY / section table updates. Fail if an existing resource
section is present or there is insufficient room for a new section header.
"""
from pathlib import Path
import struct
import sys


def u16(data, p):return struct.unpack_from('<H',data,p)[0]
def u32(data, p):return struct.unpack_from('<I',data,p)[0]
def set_u16(data,p,v):struct.pack_into('<H',data,p,v)
def set_u32(data,p,v):struct.pack_into('<I',data,p,v)
def align(v,a):return (v+a-1)//a*a

def ico_largest_png(icon):
    count=u16(icon,4)
    if icon[:4]!=b'\0\0\1\0' or count==0:raise ValueError('Not an ICO file')
    choices=[]
    for i in range(count):
        at=6+i*16
        w,h=icon[at] or 256,icon[at+1] or 256
        size=u32(icon,at+8);start=u32(icon,at+12)
        raw=icon[start:start+size]
        if len(raw)!=size:raise ValueError('Truncated ICO image')
        if raw.startswith(b'\x89PNG'):
            choices.append((w*h,icon[at:at+8],raw))
    if not choices:raise ValueError('Expected ICO with PNG encoded image')
    _,info,raw=max(choices,key=lambda x:x[0])
    return info,raw

def resource_blob(base,ico):
    info,png=ico_largest_png(ico)
    # Resource tree: root -> type 3/14 -> name 1 -> language 1033 -> IMAGE_RESOURCE_DATA_ENTRY.
    out=bytearray(160)
    def directory(pos,count):struct.pack_into('<IIHHHH',out,pos,0,0,0,0,0,count)
    def entry(pos,name,offset,is_directory):
        struct.pack_into('<II',out,pos,name,offset|(0x80000000 if is_directory else 0))
    directory(0,2)
    entry(16,3,32,True);entry(24,14,80,True)
    directory(32,1);entry(48,1,56,True)
    directory(56,1);entry(72,1033,128,False)
    directory(80,1);entry(96,1,104,True)
    directory(104,1);entry(120,1033,144,False)
    icon_offset=align(len(out),4)
    out+=b'\0'*(icon_offset-len(out));out+=png
    group_offset=align(len(out),4)
    out+=b'\0'*(group_offset-len(out))
    group=(struct.pack('<HHH',0,1,1)+info+struct.pack('<IH',len(png),1))
    assert len(group)==20
    out+=group
    # RVA, size, code page 0, reserved 0.
    struct.pack_into('<IIII',out,128,base+icon_offset,len(png),0,0)
    struct.pack_into('<IIII',out,144,base+group_offset,len(group),0,0)
    return bytes(out)

def embed(executable,icon_file):
    b=bytearray(Path(executable).read_bytes())
    pe=u32(b,0x3c)
    if b[:2]!=b'MZ' or b[pe:pe+4]!=b'PE\x00\x00':raise ValueError('Not a Windows PE')
    fh=pe+4;opt=fh+20
    if u16(b,opt)!=0x20b:raise ValueError('Expected PE32+ executable')
    ns=u16(b,fh+2);start=opt+u16(b,fh+16)
    if start+(ns+1)*40>u32(b,opt+60):raise ValueError('No space for additional section header')
    resource_addr=opt+112+2*8
    if u32(b,resource_addr)!=0:raise ValueError('Executable already has resource data')
    section_alignment=u32(b,opt+32);file_alignment=u32(b,opt+36)
    last=start+(ns-1)*40
    virt_addr=align(u32(b,last+12)+max(u32(b,last+8),u32(b,last+16)),section_alignment)
    resource=resource_blob(virt_addr,Path(icon_file).read_bytes())
    virt_size=len(resource)
    raw_pointer=align(len(b),file_alignment)
    raw_size=align(virt_size,file_alignment)
    b+=b'\0'*(raw_pointer-len(b))
    b+=resource
    b+=b'\0'*(raw_size-len(resource))
    header=start+ns*40
    struct.pack_into('<8sIIIIIIHHI',b,header,b'.rsrc\x00\x00\x00',virt_size,virt_addr,raw_size,raw_pointer,0,0,0,0,0x40000040)
    set_u16(b,fh+2,ns+1)
    set_u32(b,opt+56,align(virt_addr+virt_size,section_alignment))
    set_u32(b,opt+8,u32(b,opt+8)+raw_size)
    set_u32(b,resource_addr,virt_addr)
    set_u32(b,resource_addr+4,virt_size)
    Path(executable).write_bytes(b)
    # Verify all headers still parse, no resource overflows, and the icon is a PNG.
    assert u16(b,fh+2)==ns+1 and u32(b,resource_addr)==virt_addr
    assert b[raw_pointer+160:raw_pointer+168]==b'\x89PNG\r\n\x1a\n'
    return virt_size,raw_size

if __name__=='__main__':
    resource_size,section_size=embed(sys.argv[1],sys.argv[2])
    print(f'Embedded Windows application icon: {resource_size} byte resource, {section_size} byte .rsrc section')
