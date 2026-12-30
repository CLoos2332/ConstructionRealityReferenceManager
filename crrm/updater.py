"""Validate separately distributed app upgrades; NEVER touch the research library or game.

This module stages user-selected release ZIPs. The native updater, invoked only
AFTER desktop shutdown, independently verifies and applies the same manifest.
SHA-256 authenticates bytes against the archive manifest, *not* the publisher.
Only install packages obtained from a trusted release source.
"""
from __future__ import annotations
import hashlib
import json
import os
from pathlib import Path
import re
import uuid
import zipfile

FORMAT = 'crrm-app-update-v1'
MAX_ARCHIVE = 512 * 1024 * 1024
MAX_UNPACKED = 1024 * 1024 * 1024
VERSION_RE = re.compile(r'^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$')
HEX_RE = re.compile(r'^[a-f0-9]{64}$')
ALLOWED_ROOTS = {
    'Construction Reality Reference Manager.exe', 'CRRM Update Helper.exe','CRRM Offline Repair.exe',
    'README.md', '.gitignore', 'run.py', 'START REFERENCE MANAGER.bat',
    'CREATE DESKTOP SHORTCUT.cmd', 'TEST APPLICATION.bat','RECOVER PREVIOUS VIDEOS.cmd','DIAGNOSE REFERENCE MANAGER.cmd',
    'crrm', 'assets', 'desktop', 'docs', 'releases', 'tests', '.github',
    'backend', 'runtime', 'tools',
}

class UpdateError(ValueError):
    pass

def version_tuple(value):
    if not isinstance(value, str) or not VERSION_RE.fullmatch(value):
        raise UpdateError('The update version must have X.Y.Z format')
    return tuple(int(v) for v in value.split('.'))

def safe_relative(value):
    if not isinstance(value, str) or not value or len(value)>240:
        raise UpdateError('Invalid update filename')
    if '\\' in value or ':' in value or '\x00' in value or value.startswith('/'):
        raise UpdateError('Update contains an unsafe path')
    parts=value.split('/')
    if any(p in ('', '.', '..') or p.rstrip(' .') != p for p in parts):
        raise UpdateError('Update contains a traversal or Windows-invalid path')
    if parts[0] not in ALLOWED_ROOTS:
        raise UpdateError('Update attempts to modify an unapproved application path')
    if len(parts)>1 and parts[0] in {
        'Construction Reality Reference Manager.exe', 'CRRM Update Helper.exe','CRRM Offline Repair.exe',
        'README.md','.gitignore','run.py','START REFERENCE MANAGER.bat',
        'CREATE DESKTOP SHORTCUT.cmd','TEST APPLICATION.bat','RECOVER PREVIOUS VIDEOS.cmd','DIAGNOSE REFERENCE MANAGER.cmd'
    }:
        raise UpdateError('Invalid update path underneath a file')
    if any(p.lower() in {'research library','research.sqlite3','updates','__pycache__'} for p in parts):
        raise UpdateError('User research data and runtime caches cannot be updated')
    for p in parts:
        if p.split('.')[0].upper() in {'CON','PRN','AUX','NUL','COM1','COM2','LPT1','LPT2'}:
            raise UpdateError('Invalid Windows device filename')
    return value

def validate_zip(archive, current_version):
    """Reject zip slips, duplicate entries, symlinks, missing or corrupt files."""
    archive=Path(archive)
    if not archive.is_file() or archive.stat().st_size>MAX_ARCHIVE:
        raise UpdateError('Missing or oversized update ZIP')
    try:
        z = zipfile.ZipFile(archive)
    except (zipfile.BadZipFile, OSError) as exc:
        raise UpdateError("The selected release is not a readable ZIP") from exc
    with z:
        entries=[i for i in z.infolist() if not i.is_dir()]
        if len(entries)>3000 or not entries:
            raise UpdateError('Unexpected update contents')
        names=[i.filename for i in entries]
        if len(set(x.lower() for x in names))!=len(names):
            raise UpdateError('Duplicate or case-colliding archive filenames')
        manifests=[n for n in names if n=='release-manifest.json' or n.endswith('/release-manifest.json')]
        if len(manifests)!=1:
            raise UpdateError('Release manifest is missing or duplicated')
        manifest_name=manifests[0]
        prefix=manifest_name[:-len('release-manifest.json')]
        if prefix and (prefix.count('/')!=1 or not re.fullmatch(r'ConstructionRealityReferenceManager_v[0-9.]+/',prefix)):
            raise UpdateError('Unexpected archive folder structure')
        if z.getinfo(manifest_name).file_size>1024*1024:
            raise UpdateError('Release manifest is too large')
        try:
            manifest=json.loads(z.read(manifest_name))
        except (ValueError,UnicodeError):
            raise UpdateError('Release manifest is invalid JSON')
        if not isinstance(manifest,dict) or manifest.get('format')!=FORMAT:
            raise UpdateError('This is not a compatible application update')
        version=manifest.get('version')
        if version_tuple(version)<=version_tuple(current_version):
            raise UpdateError(f'This release is not newer than {current_version}')
        files=manifest.get('files')
        if not isinstance(files,dict) or not files or len(files)>2999:
            raise UpdateError('Invalid release file manifest')
        if 'Construction Reality Reference Manager.exe' not in files or 'run.py' not in files:
            raise UpdateError('Release is missing essential desktop application files')
        declared=set()
        total=0
        for name,expected in files.items():
            safe_relative(name)
            if not isinstance(expected,str) or not HEX_RE.fullmatch(expected):
                raise UpdateError('Invalid file checksum in release manifest')
            archived=prefix+name
            if archived not in names:
                raise UpdateError(f'Missing application file: {name}')
            i=z.getinfo(archived)
            if i.is_dir() or (i.external_attr >> 16 & 0o170000)==0o120000:
                raise UpdateError('Symbolic links are not permitted')
            if i.file_size>MAX_UNPACKED:
                raise UpdateError('An update file exceeds the size limit')
            total+=i.file_size
            if total>MAX_UNPACKED:
                raise UpdateError('Update exceeds the uncompressed size limit')
            h=hashlib.sha256()
            with z.open(i) as source:
                while chunk:=source.read(1024*1024):h.update(chunk)
            if h.hexdigest()!=expected:
                raise UpdateError(f'Checksum mismatch: {name}')
            declared.add(archived)
        extras=set(names)-declared-{manifest_name}
        if extras:
            raise UpdateError('Update ZIP contains unlisted files')
        return {'version':version,'files_count':len(files),'total_bytes':total,
                'archive_sha256':file_hash(archive)}

def file_hash(path):
    h=hashlib.sha256()
    with open(path,'rb') as f:
        while block:=f.read(1024*1024):h.update(block)
    return h.hexdigest()

def pending_path(root):
    return Path(root)/'updates'/'pending.json'

def stage_archive(stream,length,library,current_version):
    length=int(length)
    if length<=0 or length>MAX_ARCHIVE:
        raise UpdateError('Update ZIP must be under 512 MB')
    updates=Path(library)/'updates'
    updates.mkdir(parents=True,exist_ok=True)
    temp=updates/f'upload-{uuid.uuid4().hex}.part'
    try:
        with temp.open('xb') as target:
            remaining=length
            while remaining:
                chunk=stream.read(min(1024*1024,remaining))
                if not chunk:raise UpdateError('Incomplete ZIP upload')
                target.write(chunk)
                remaining-=len(chunk)
        details=validate_zip(temp,current_version)
        destination=updates/('release-'+details['version']+'-'+uuid.uuid4().hex+'.zip')
        os.replace(temp,destination)
        # Atomic request file. Old staged ZIPs are left for manual recovery.
        payload={'format':FORMAT,'version':details['version'],'package':destination.name,
                 'sha256':details['archive_sha256'],'files_count':details['files_count']}
        flag=updates/('pending-'+uuid.uuid4().hex+'.tmp')
        flag.write_text(json.dumps(payload,indent=2),encoding='utf-8')
        os.replace(flag,pending_path(library))
        return {'ready':True,'version':details['version'],'files_count':details['files_count'],
                'bytes':destination.stat().st_size,'message':'Update verified and staged. Close the desktop window to install it.'}
    finally:
        temp.unlink(missing_ok=True)

def status(library,current_version,desktop):
    flag=pending_path(library)
    result={'current_version':current_version,'desktop_mode':bool(desktop),'update_available':False,
            'pending_version':None,'status':'ready','update_method':'manual_zip','online_check_available':False}
    if flag.exists():
        try:
            obj=json.loads(flag.read_text(encoding='utf-8'))
            name=obj['package']
            if not re.fullmatch(r'release-[0-9.]+-[0-9a-f]{32}\.zip',name):raise ValueError('bad name')
            result.update(update_available=True,pending_version=obj['version'],status='pending_restart')
        except (ValueError,KeyError,TypeError):
            result['status']='invalid_pending_update'
    return result
