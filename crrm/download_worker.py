"""Isolated yt-dlp worker: only file I/O, no web server and no SQLite writes.

The parent holds stdin open during the transfer. If the parent unexpectedly
exits, EOF ends this process so it cannot continue unattended. Temporary
video segments are kept by youtube.download_video for a later retry.
"""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import sys
import threading
from .youtube import download_video
from .download_process import record_completed

PREFIX = 'CRRM_EVENT '


class ManagedPaths:
    def __init__(self, root):
        self.root = Path(root).expanduser().resolve()

    def safe_path(self, relative):
        candidate=(self.root / relative).resolve()
        if not candidate.is_relative_to(self.root):
            raise ValueError('Media path escaped the research library')
        return candidate


def emit(kind, **fields):
    sys.stdout.write(PREFIX + json.dumps({'event':kind,**fields},ensure_ascii=False) + '\n')
    sys.stdout.flush()


def run(root, job, ref, *, engine=None, output=emit):
    paths=ManagedPaths(root)
    def progress(percent,message):
        output('progress',percent=int(percent),message=str(message)[:500])
    try:
        result=download_video(paths,ref,job,threading.Event(),progress,engine=engine)
        record_completed(paths,ref,result)
        output('complete',fields=result)
        return 0
    except BaseException as exc:
        # The UI receives a bounded description; traceback stays in local log.
        output('error',error=(str(exc) or type(exc).__name__)[:800])
        return 1


def main(argv=None):
    parser=argparse.ArgumentParser()
    parser.add_argument('--root',required=True)
    parser.add_argument('--job',required=True)
    args=parser.parse_args(argv)
    try:
        line=sys.stdin.buffer.readline(128 * 1024)
        if len(line)>=128 * 1024:raise ValueError('Oversized worker payload')
        payload=json.loads(line.decode('utf-8'))
        ref=payload['reference']
        if not isinstance(ref,dict) or not ref.get('source_url'):
            raise ValueError('Download reference missing source URL')
    except Exception as exc:
        emit('error',error='Invalid worker input: '+str(exc)[:160]);return 2
    # A daemon only watches our private parent-to-worker pipe. It does not
    # change the network/download logic and cannot affect the web server.
    def parent_watchdog():
        try:
            while sys.stdin.buffer.read(1):
                pass
        except OSError:
            pass
        # Prevent orphan background downloading after a server crash.
        os._exit(104)
    threading.Thread(target=parent_watchdog,name='crrm-parent-watch',daemon=True).start()
    return run(args.root,args.job,ref)


if __name__ == '__main__':
    raise SystemExit(main())
