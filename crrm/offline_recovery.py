"""Standalone recovery for cases where the browser UI cannot reach its service.

Uses only Python's standard library and the existing SQLite schema. It does
not start the web server, access Unreal, or modify older source libraries.
"""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import sys
from datetime import datetime, timezone
from .recovery import scan_libraries, recover_library, is_game_path
from .storage import Store


def permanent_library():
    if os.name == 'nt':
        base=Path(os.getenv('LOCALAPPDATA') or Path.home()/'AppData'/'Local')
    else:
        base=Path(os.getenv('XDG_DATA_HOME') or Path.home()/'.local'/'share')
    return Path(os.getenv('CRRM_DATA_DIR') or base/'ConstructionRealityReferenceManager'/'Research Library').expanduser().resolve()


def run_recovery(destination, roots=None, notify=print):
    destination=Path(destination).expanduser().resolve()
    if is_game_path(destination):
        raise ValueError('Cannot create a Research Library inside the Unreal Engine game project')
    store=Store(destination)
    notify(f'Permanent Research Library: {destination}')
    notify('Searching older Downloads, Documents, and Desktop libraries…')
    found=scan_libraries(destination,roots=roots, max_dirs=14000, max_seconds=90)
    if not found:
        notify('No previous Research Libraries found in these folders.')
        return {'sources_found':0,'sources_restored':0,'results':[]}
    notify(f'Found {len(found)} older libraries:')
    for src in found:
        notify(f"  {src['videos']} video records / {src['with_file_record']} with files — {src['path']}")
    results=[]
    for i,src in enumerate(found,1):
        notify(f'\nRecovering library {i}/{len(found)}. Originals remain unchanged.')
        try:
            result=recover_library(store,src['path'],progress=lambda n,s: notify(f'  {n}%  {s}') if n in {2,8,89,98} else None)
            notify(f"  Restored {result['videos_added']} new video records, {result['video_files_restored']} video files and {result['bookmarks_added']} bookmarks.")
            results.append({'source':src['path'],'ok':True,'result':result})
        except Exception as error:
            notify(f'  FAILED: {type(error).__name__}: {str(error)[:260]}')
            results.append({'source':src['path'],'ok':False,'error':str(error)[:300]})
    summary={'sources_found':len(found),'sources_restored':sum(bool(x['ok']) for x in results),'results':results}
    logs=destination/'logs'
    logs.mkdir(parents=True,exist_ok=True)
    report=logs/('recovery-summary-'+datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')+'.json')
    report.write_text(json.dumps(summary,indent=2),encoding='utf-8')
    notify(f'\nSaved recovery report: {report}')
    return summary


def main(argv=None):
    parser=argparse.ArgumentParser(description='Recover older CRRM videos without the local app service')
    parser.add_argument('--data-dir',type=Path,help='Override permanent Research Library path')
    parser.add_argument('--root',type=Path,action='append',help='Only search this legacy folder (repeatable)')
    parser.add_argument('--yes',action='store_true',help='Start recovery without confirmation')
    args=parser.parse_args(argv)
    print('CONSTRUCTION REALITY — OFFLINE VIDEO RECOVERY')
    print('Old videos and research notes are COPIED. Originals are never deleted.')
    print('Close all Reference Manager windows before continuing.\n')
    if not args.yes:
        answer=input('Are all Reference Manager windows closed? Type YES to continue: ').strip()
        if answer.upper()!='YES':
            print('Nothing changed.')
            return 2
    try:
        summary=run_recovery(args.data_dir or permanent_library(),roots=args.root)
    except Exception as error:
        print(f'RECOVERY STOPPED: {type(error).__name__}: {error}',file=sys.stderr)
        return 1
    if summary['sources_found']==0: return 3
    if summary['sources_restored'] != summary['sources_found']: return 1
    print('\nRecovery complete. Reopen the Reference Manager and check Video Library.')
    return 0

if __name__=='__main__':raise SystemExit(main())
