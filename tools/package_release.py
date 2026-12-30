"""Produce reproducible per-file SHA-256 verified CRRM desktop update ZIPs.

Only explicit application directories and launch files may enter a release.
A research library, SQLite database, local media or Unreal project may NEVER
be packed. Version is read from crrm/__init__.py unless overridden in CI.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import re
import zipfile

SAFE_ROOTS = {'Construction Reality Reference Manager.exe','CRRM Update Helper.exe','CRRM Offline Repair.exe','README.md','.gitignore',
              'run.py','START REFERENCE MANAGER.bat','CREATE DESKTOP SHORTCUT.cmd',
              'TEST APPLICATION.bat','RECOVER PREVIOUS VIDEOS.cmd','DIAGNOSE REFERENCE MANAGER.cmd','crrm','assets','desktop','docs','releases','tests',
              '.github','backend','runtime','tools'}
# Never distribute user media, private signing material, SQLite files, or logs,
# even if someone accidentally saves them beneath an approved source directory.
PRIVATE_SUFFIXES = {'.sqlite3','.db','.db-wal','.db-shm','.mp4','.mov','.avi','.mkv','.webm',
                    '.pem','.pfx','.p12','.key','.log','.part'}
PRIVATE_NAMES = {'.env','.env.local','secrets.json','credentials.json','token.json'}
IGNORED = {'__pycache__','.pytest_cache','.git','.venv','node_modules','Research Library',
           'research.sqlite3','.DS_Store','Thumbs.db','release-manifest.json','payload'}

def make_release(root:Path,output:Path,version:str):
    assert re.fullmatch(r'\d+\.\d+\.\d+',version),'Version must be X.Y.Z'
    if output.is_relative_to(root):raise ValueError('Destination ZIP must not be inside release source folder')
    if not (root/'Construction Reality Reference Manager.exe').is_file():raise ValueError('Windows launcher EXE missing')
    if not (root/'CRRM Update Helper.exe').is_file() or not (root/'CRRM Offline Repair.exe').is_file():raise ValueError('Windows update helper EXE missing')
    files={}
    for file in sorted(root.rglob('*')):
        if not file.is_file() or file.is_symlink():continue
        rel=file.relative_to(root)
        if any(part in IGNORED for part in rel.parts) or file.suffix.lower() in {'.pyc','.pyo'}:continue
        if file.suffix.lower() in PRIVATE_SUFFIXES or file.name.lower() in PRIVATE_NAMES:continue
        if any(part.casefold() in {'research library','media','thumbs','transcripts','frames','backups','updates'} for part in rel.parts):continue
        if rel.parts[0] not in SAFE_ROOTS:continue
        name=rel.as_posix()
        # Do not include any file beneath the library or an update cache, anywhere.
        if any(p.lower() in {'research library','updates','research.sqlite3','__pycache__'} for p in rel.parts):continue
        files[name]=file
    if not files:raise ValueError('Empty release')
    digests={}
    for name,file in files.items():
        digest=hashlib.sha256()
        with file.open('rb') as stream:
            while chunk:=stream.read(1024*1024):digest.update(chunk)
        digests[name]=digest.hexdigest()
    manifest={'format':'crrm-app-update-v1','version':version,'files':digests}
    output.parent.mkdir(parents=True,exist_ok=True)
    prefix=f'ConstructionRealityReferenceManager_v{version}/'
    with zipfile.ZipFile(output,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=8) as z:
        for n,p in files.items():z.write(p,prefix+n)
        z.writestr(prefix+'release-manifest.json',json.dumps(manifest,indent=2,sort_keys=True))
    print(f'Created {output}: {len(files)} verified files; {output.stat().st_size:,} bytes')
    return output

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--root',type=Path,default=Path(__file__).resolve().parents[1])
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--version',default=None)
    args=parser.parse_args()
    v=args.version
    if not v:
        m=re.search(r"VERSION\s*=\s*['\"]([\d.]+)['\"]",(args.root/'crrm/__init__.py').read_text())
        if not m:parser.error('Could not identify version')
        v=m.group(1)
    make_release(args.root.resolve(),args.output.resolve(),v)
