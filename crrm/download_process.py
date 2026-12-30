"""Supervise network/downloader code outside the HTTP service process.

The child handles yt-dlp and writes only structured progress to stdout. A
crash, native extension problem, or network error becomes a failed job and
leaves HTTP/SQLite live. Downloads can resume from their preserved partials.
"""
from __future__ import annotations
import json
import hashlib
import os
import re
from pathlib import Path
import subprocess
import sys
import threading
import time

PREFIX = 'CRRM_EVENT '
from .youtube import Cancelled
from .media import video_id


def _command(store,job_id):
    if getattr(sys,'frozen',False):
        return [sys.executable,'--download-worker','--root',str(store.root),'--job',job_id]
    return [sys.executable,'-m','crrm.download_worker','--root',str(store.root),'--job',job_id]


def run_download_isolated(store, ref, job_id, cancelled, progress, *, command=None):
    """Run a single child and return only verified video fields.

    `command` is injectable for offline subprocess failure tests, never set
    by any HTTP request. No child process has the desktop shutdown secret.
    """
    logdir=store.root/'logs'
    logdir.mkdir(parents=True,exist_ok=True)
    logpath=logdir/('download-'+job_id+'.log')
    args=command or _command(store,job_id)
    flags=getattr(subprocess,'CREATE_NO_WINDOW',0) if os.name=='nt' else 0
    env=os.environ.copy()
    env.pop('CRRM_DESKTOP_SHUTDOWN_SECRET',None)
    env.pop('CRRM_DESKTOP_UI_TOKEN',None)
    env['PYTHONUNBUFFERED']='1'
    # Pipes must stay open for the lifetime of the job; closing stdin signals
    # the child to quit and would discard its ability to finish the transfer.
    with logpath.open('wb') as logfile:
        proc=subprocess.Popen(args,stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                              stderr=logfile,bufsize=0,env=env,
                              creationflags=flags)
        result={}
        stopped=threading.Event()
        def cancellation_watcher():
            while not stopped.wait(.2):
                if cancelled.is_set():
                    if proc.poll() is None:
                        proc.terminate()
                        try:proc.wait(timeout=3)
                        except subprocess.TimeoutExpired:proc.kill()
                    return
        watcher=threading.Thread(target=cancellation_watcher,daemon=True)
        watcher.start()
        try:
            try:
                proc.stdin.write((json.dumps({'reference':ref})+'\n').encode('utf-8'))
                proc.stdin.flush()
            except (BrokenPipeError,OSError) as exc:
                raise RuntimeError('Download process stopped before receiving video details') from exc
            for raw in proc.stdout:
                if not raw.startswith(PREFIX.encode()):continue
                try:event=json.loads(raw[len(PREFIX):].decode('utf-8'))
                except (ValueError,UnicodeError):continue
                kind=event.get('event')
                if kind=='progress':
                    progress(event.get('percent',0),event.get('message','Working…'))
                elif kind=='complete':
                    result=event.get('fields') or {}
                elif kind=='error':
                    result={'error':str(event.get('error') or 'Unknown download error')[:600]}
            returncode=proc.wait(timeout=8)
            if cancelled.is_set():raise Cancelled()
            if result.get('error'):
                raise RuntimeError(result['error'])
            if returncode!=0:
                raise RuntimeError(f'Download worker exited unexpectedly (code {returncode}); partial video kept for retry. See local download log.')
            if not result or not result.get('path') or not result.get('bytes'):
                raise RuntimeError('Download worker did not confirm a completed video; partial files kept for retry')
            # Verify the child is not claiming a file elsewhere or a zero-byte
            # success; the database is updated only after this independent check.
            media=store.safe_path(result['path'])
            if not media.is_file() or media.stat().st_size!=int(result['bytes']):
                raise RuntimeError('Download worker returned missing or inconsistent media')
            if not 0 < int(result['bytes']) <= 4*1024**3:
                raise RuntimeError('Download worker returned an invalid file size')
            digest=hashlib.sha256()
            with media.open('rb') as stream:
                while chunk:=stream.read(2*1024*1024):
                    if cancelled.is_set():raise Cancelled()
                    digest.update(chunk)
            if digest.hexdigest()!=result.get('sha256'):
                raise RuntimeError('Downloaded file checksum mismatch; file left intact for investigation')
            return result
        finally:
            stopped.set()
            if proc.poll() is None:
                proc.terminate()
                try:proc.wait(timeout=3)
                except subprocess.TimeoutExpired:proc.kill()
            if proc.stdin:
                try:proc.stdin.close()
                except OSError:pass
            if proc.stdout:proc.stdout.close()
            watcher.join(timeout=1)


def completed_marker(store, ref):
    vid=video_id(ref.get('source_url',''))
    if not vid:raise ValueError('Invalid YouTube reference for completion marker')
    return store.root/'incoming'/'completed'/f'{vid}.json'


def record_completed(store, ref, fields):
    """Crash journal: an already-downloaded file must survive a DB outage."""
    marker=completed_marker(store,ref)
    marker.parent.mkdir(parents=True,exist_ok=True)
    contents={'reference_id':ref['id'],'fields':fields}
    pending=marker.with_suffix('.pending')
    with pending.open('w',encoding='utf-8') as stream:
        json.dump(contents,stream,ensure_ascii=False)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(pending,marker)


def load_completed(store, ref):
    marker=completed_marker(store,ref)
    if not marker.is_file():return None
    try:
        if marker.stat().st_size>16*1024:raise ValueError('Oversized marker')
        data=json.loads(marker.read_text(encoding='utf-8'))
        if data.get('reference_id')!=ref['id']:return None
        fields=data['fields']
        filename=store.safe_path(fields['path'])
        if not filename.is_file() or filename.stat().st_size!=int(fields['bytes']):return None
        digest=hashlib.sha256()
        with filename.open('rb') as stream:
            while chunk:=stream.read(2*1024*1024):digest.update(chunk)
        if digest.hexdigest()!=fields.get('sha256'):return None
        return fields
    except (ValueError,TypeError,KeyError,OSError):
        return None


def clear_completed(store, ref):
    completed_marker(store,ref).unlink(missing_ok=True)


def migrate_legacy_partials(store, ref, previous_job_id):
    """Preserve v0.3.x job-scoped partial files for new resumable downloads.

    Never overwrite files and never delete any old folder with conflicting data.
    A prior release may already have deleted an interrupted .part file; files
    that no longer exist cannot be reconstructed by the updater.
    """
    if not re.fullmatch(r'[0-9a-f]{32}',str(previous_job_id)):
        return 0
    vid=video_id(ref.get('source_url',''))
    if not vid:return 0
    incoming=store.root/'incoming'
    legacy=incoming/('yt-'+previous_job_id)
    current=incoming/('yt-'+vid)
    if not legacy.is_dir() or legacy.is_symlink() or legacy==current:
        return 0
    count=0
    for old_file in legacy.iterdir():
        if not old_file.is_file() or old_file.is_symlink():continue
        if not old_file.name.startswith('video.') and not old_file.name.endswith('.vtt'):
            continue
        current.mkdir(parents=True,exist_ok=True)
        destination=current/old_file.name
        if destination.exists():continue
        # A rename within the same library is an atomic transfer; it avoids
        # copying large 4 GB fragments. Both paths are within incoming/.
        os.replace(old_file,destination)
        count+=1
    if count:
        try:legacy.rmdir()
        except OSError:pass
    return count
