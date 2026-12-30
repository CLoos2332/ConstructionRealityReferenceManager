"""One-click, offline diagnostic summary; never includes videos or research notes."""
from pathlib import Path
import json, os, platform, sqlite3, sys
from datetime import datetime, timezone
from .offline_recovery import permanent_library
from .recovery import is_game_path

def summarize(root=None):
    root=Path(root or permanent_library())
    result={'application_version':__import__('crrm').VERSION,'python':sys.version.split()[0],
            'platform':platform.platform(),'data_folder':str(root),
            'db_exists':(root/'research.sqlite3').exists(),'tables':{},'checks':{},'log_files':[]}
    db=root/'research.sqlite3'
    if db.is_file():
        con=None
        try:
            con=sqlite3.connect(db.resolve().as_uri()+'?mode=ro',uri=True,timeout=3)
            result['checks']['integrity']=con.execute('PRAGMA integrity_check').fetchone()[0]
            result['checks']['foreign_key_issues']=len(con.execute('PRAGMA foreign_key_check').fetchall())
            for table in ('reference','bookmark','insight','game_task','frame','job'):
                if con.execute('SELECT 1 FROM sqlite_master WHERE type=? AND name=?',('table',table)).fetchone():
                    result['tables'][table]=con.execute('SELECT COUNT(*) FROM '+table).fetchone()[0]
        except (OSError,sqlite3.DatabaseError) as error:result['checks']['error']=type(error).__name__+': '+str(error)[:180]
        finally:
            if con:con.close()
    logs=root/'logs'
    if logs.is_dir():
        for file in logs.glob('*.log'):
            if file.is_file():result['log_files'].append({'name':file.name,'size_bytes':file.stat().st_size})
    return result

def main():
    report=summarize()
    root=permanent_library()
    if is_game_path(root):raise ValueError('Unreal project cannot be used for diagnostics')
    folder=root/'logs'
    folder.mkdir(parents=True,exist_ok=True)
    name=folder/('health-report-'+datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')+'.json')
    name.write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(report,indent=2))
    print('\nReport saved at:',name)
    print('Reports contain paths and record COUNTS but not video content or notes.')
    return 0

if __name__=='__main__':raise SystemExit(main())
