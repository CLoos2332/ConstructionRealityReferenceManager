"""SQLite persistence. A short-lived connection per operation keeps threads isolated."""
from __future__ import annotations
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
import json, re, shutil, sqlite3, uuid
from .catalog import STAGES, ACTIVITY_STARTERS, CATEGORIES, MEDIA_TYPES, INSIGHT_CATEGORIES, GAME_SYSTEMS


def now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')

def uid():
    return uuid.uuid4().hex

def serialize(row):
    if row is None: return None
    out = dict(row)
    for k in ('tags', 'dependencies'):
        if k in out:
            try: out[k] = json.loads(out[k] or '[]')
            except (ValueError, TypeError): out[k] = []
    return out

SCHEMA = '''
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS reference (
 id TEXT PRIMARY KEY, media_type TEXT NOT NULL CHECK (media_type IN ('video','photo')),
 category TEXT NOT NULL CHECK (category IN ('personal','internet','local','youtube')),
 title TEXT NOT NULL, original_name TEXT NOT NULL DEFAULT '', path TEXT,
 sha256 TEXT UNIQUE, source_url TEXT NOT NULL DEFAULT '', attribution TEXT NOT NULL DEFAULT '',
 rights TEXT NOT NULL DEFAULT 'Unknown / verify', provenance TEXT NOT NULL DEFAULT 'unverified',
 stage_key TEXT DEFAULT NULL, notes TEXT NOT NULL DEFAULT '', tags TEXT NOT NULL DEFAULT '[]',
 priority INTEGER NOT NULL DEFAULT 3 CHECK(priority BETWEEN 1 AND 5),
 bytes INTEGER NOT NULL DEFAULT 0, duration_ms INTEGER NOT NULL DEFAULT 0,
 width INTEGER NOT NULL DEFAULT 0, height INTEGER NOT NULL DEFAULT 0,
 status TEXT NOT NULL DEFAULT 'ready', archived INTEGER NOT NULL DEFAULT 0,
 created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
 FOREIGN KEY(stage_key) REFERENCES stage(key) ON DELETE SET DEFAULT
);
CREATE INDEX IF NOT EXISTS ix_ref_cat ON reference(category, archived);
CREATE INDEX IF NOT EXISTS ix_ref_stage ON reference(stage_key);
CREATE TABLE IF NOT EXISTS stage (
 key TEXT PRIMARY KEY, title TEXT NOT NULL, phase TEXT NOT NULL, sort_order INTEGER NOT NULL,
 dependencies TEXT NOT NULL DEFAULT '[]', description TEXT NOT NULL DEFAULT '',
 crew TEXT NOT NULL DEFAULT '', equipment TEXT NOT NULL DEFAULT '', materials TEXT NOT NULL DEFAULT '',
 quality TEXT NOT NULL DEFAULT '', safety TEXT NOT NULL DEFAULT '', weather TEXT NOT NULL DEFAULT '',
 audio TEXT NOT NULL DEFAULT '', duration_note TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS bookmark (
 id TEXT PRIMARY KEY, reference_id TEXT NOT NULL REFERENCES reference(id) ON DELETE CASCADE,
 time_ms INTEGER NOT NULL DEFAULT 0, label TEXT NOT NULL, note TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_bookmark_ref ON bookmark(reference_id, time_ms);
CREATE TABLE IF NOT EXISTS insight (
 id TEXT PRIMARY KEY, reference_id TEXT NOT NULL REFERENCES reference(id) ON DELETE CASCADE,
 category TEXT NOT NULL, time_ms INTEGER NOT NULL DEFAULT 0, observation TEXT NOT NULL,
 game_impact TEXT NOT NULL DEFAULT '', proposed_action TEXT NOT NULL DEFAULT '',
 confidence TEXT NOT NULL DEFAULT 'observed', status TEXT NOT NULL DEFAULT 'unreviewed',
 created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_insight_ref ON insight(reference_id);
CREATE TABLE IF NOT EXISTS game_task (
 id TEXT PRIMARY KEY, reference_id TEXT REFERENCES reference(id) ON DELETE SET NULL,
 insight_id TEXT REFERENCES insight(id) ON DELETE SET NULL, title TEXT NOT NULL,
 details TEXT NOT NULL DEFAULT '', system TEXT NOT NULL DEFAULT 'Construction',
 status TEXT NOT NULL DEFAULT 'backlog', priority INTEGER NOT NULL DEFAULT 3,
 acceptance TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_game_task_status ON game_task(status);
CREATE TABLE IF NOT EXISTS activity (
 id TEXT PRIMARY KEY, title TEXT NOT NULL, stage_key TEXT NOT NULL DEFAULT '',
 worker_role TEXT NOT NULL DEFAULT '', actions TEXT NOT NULL DEFAULT '',
 tools TEXT NOT NULL DEFAULT '', movement TEXT NOT NULL DEFAULT '',
 teamwork TEXT NOT NULL DEFAULT '', safety TEXT NOT NULL DEFAULT '',
 animation_notes TEXT NOT NULL DEFAULT '', audio TEXT NOT NULL DEFAULT '',
 source_ref_id TEXT REFERENCES reference(id) ON DELETE SET NULL,
 created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS frame (
 id TEXT PRIMARY KEY, reference_id TEXT NOT NULL REFERENCES reference(id) ON DELETE CASCADE,
 time_ms INTEGER NOT NULL, path TEXT NOT NULL, note TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_frame_ref ON frame(reference_id,time_ms);
CREATE TABLE IF NOT EXISTS job (
 id TEXT PRIMARY KEY, ref_id TEXT REFERENCES reference(id) ON DELETE SET NULL,
 kind TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'queued', progress INTEGER NOT NULL DEFAULT 0,
 message TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
'''

class Store:
    def __init__(self, data_dir):
        self.root = Path(data_dir).expanduser().resolve()
        for dirname in ('media', 'thumbs', 'frames', 'transcripts', 'tools', 'exports', 'backups', 'incoming'):
            (self.root / dirname).mkdir(parents=True, exist_ok=True)
        self.db_path = self.root / 'research.sqlite3'
        self.config_path = self.root / 'app-config.json'
        if not self.config_path.exists():
            self.config_path.write_text(json.dumps({
                'app': 'Construction Reality Reference Manager',
                'project_separation': 'standalone-offline',
                'game_export_schema': '1.0.0',
                'data_scope': 'managed-library-only',
                'sync_to_unreal': False,
                'notes': 'The application has no dependency on, or automatic access to, any Unreal Engine project.'
            }, indent=2), encoding='utf-8')
        self.init()
        # Additive game UI research tables; backed up before first migration.
        from .game_ui import GameResearch
        self.game_research = GameResearch(self)

    @contextmanager
    def connect(self, write=False):
        con = sqlite3.connect(str(self.db_path), timeout=12)
        con.row_factory = sqlite3.Row
        con.execute('PRAGMA foreign_keys=ON')
        con.execute('PRAGMA busy_timeout=12000')
        try:
            if write: con.execute('BEGIN IMMEDIATE')
            yield con
            if write: con.commit()
        except Exception:
            if write: con.rollback()
            raise
        finally:
            con.close()

    def init(self):
        with self.connect(write=True) as con:
            con.executescript(SCHEMA)
            # Additive migration: retain legacy photo records and every research note.
            columns={r[1] for r in con.execute('PRAGMA table_info(reference)')}
            if 'transcript_path' not in columns:
                con.execute('ALTER TABLE reference ADD COLUMN transcript_path TEXT DEFAULT NULL')
            if con.execute('PRAGMA user_version').fetchone()[0] < 2:
                con.execute('PRAGMA user_version=2')
            for row in STAGES:
                (key,title,phase,sort_order,deps,desc,crew,equipment,materials,quality,safety,weather,audio,duration)=row
                con.execute('INSERT OR IGNORE INTO stage VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                    (key,title,phase,sort_order,json.dumps(deps),desc,crew,equipment,materials,quality,safety,weather,audio,duration))
            # Seed only a truly empty activity catalog. Edited starter titles should
            # not cause new duplicates to appear every time the application starts.
            if con.execute('SELECT COUNT(*) FROM activity').fetchone()[0] == 0:
                for row in ACTIVITY_STARTERS:
                    title, stage, role, actions, tools, movement, teamwork, safety, anim, audio = row
                    con.execute('INSERT INTO activity VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                        (uid(),title,stage,role,actions,tools,movement,teamwork,safety,anim,audio,None,now(),now()))

    def all(self, table, *, where='', args=(), order='', limit=500):
        valid = {'reference','stage','bookmark','insight','game_task','activity','frame','job'}
        if table not in valid: raise ValueError('Invalid table')
        with self.connect() as con:
            sql='SELECT * FROM '+table+((' WHERE '+where) if where else '')+(' ORDER BY '+order if order else '')+' LIMIT ?'
            return [serialize(r) for r in con.execute(sql, (*args, max(1, min(int(limit),2000)))).fetchall()]

    def one(self, table, row_id):
        col = 'key' if table=='stage' else 'id'
        items=self.all(table,where=f'{col}=?',args=(row_id,),limit=1)
        return items[0] if items else None

    def insert(self, table, payload):
        allowed={'reference','bookmark','insight','game_task','activity','frame','job'}
        if table not in allowed: raise ValueError('Invalid insert table')
        row=dict(payload)
        row.setdefault('id',uid())
        row.setdefault('created_at',now())
        if table in {'reference','insight','game_task','activity','job'}: row.setdefault('updated_at',now())
        for k in ('tags','dependencies'):
            if k in row: row[k]=json.dumps(row[k],ensure_ascii=False)
        with self.connect(write=True) as con:
            keys=list(row)
            con.execute(f"INSERT INTO {table} ({','.join(keys)}) VALUES ({','.join('?' for _ in keys)})",tuple(row.values()))
        return self.one(table,row['id'])

    def update(self, table, row_id, data, *, key='id'):
        allowed={'reference':{'title','notes','tags','priority','stage_key','category','source_url','attribution','rights','provenance','archived'},
                 'insight':{'observation','game_impact','proposed_action','confidence','status','category','time_ms'},
                 'game_task':{'title','details','system','status','priority','acceptance'},
                 'activity':{'title','stage_key','worker_role','actions','tools','movement','teamwork','safety','animation_notes','audio','source_ref_id'},
                 'frame':{'note'},
                 'job':{'state','progress','message'},
                 'reference_system':{'duration_ms','width','height','status'},
                 'reference_download':{'path','sha256','original_name','bytes','duration_ms','width','height','status','provenance','title','attribution','transcript_path'},
                 'stage':{'title','description','crew','equipment','materials','quality','safety','weather','audio','duration_note'}}
        if table not in allowed: raise ValueError('Invalid update table')
        actual_table = 'reference' if table in {'reference_system','reference_download'} else table
        values={k:v for k,v in data.items() if k in allowed[table]}
        if not values: return self.one(actual_table,row_id)
        if 'tags' in values: values['tags']=json.dumps(values['tags'],ensure_ascii=False)
        if table in {'reference','insight','game_task','activity','job'} or table in {'reference_system','reference_download'}: values['updated_at']=now()
        with self.connect(write=True) as con:
            con.execute('UPDATE '+actual_table+' SET '+','.join(f'{k}=?' for k in values)+f' WHERE {key}=?',tuple(values.values())+(row_id,))
        return self.one(actual_table,row_id)

    def reference_by_sha(self, sha):
        values=self.all('reference',where='sha256=?',args=(sha,),limit=1)
        return values[0] if values else None

    def references(self, category='',query='',stage='',archived=False,limit=500):
        clauses=['archived=?']; params=[int(bool(archived))]
        if category and category!='all': clauses.append('category=?');params.append(category)
        if stage: clauses.append('stage_key=?');params.append(stage)
        if query:
            clauses.append('(title LIKE ? OR notes LIKE ? OR tags LIKE ? OR attribution LIKE ? OR original_name LIKE ?)')
            params.extend(['%'+query+'%']*5)
        # Highlight personal primary sources within the same relevancy/date grouping.
        return self.all('reference',where=' AND '.join(clauses),args=params,
                        order="CASE WHEN category='personal' THEN 0 ELSE 1 END, priority DESC, created_at DESC",limit=limit)

    def detail(self, id):
        ref=self.one('reference',id)
        if not ref: return None
        ref['bookmarks']=self.all('bookmark',where='reference_id=?',args=(id,),order='time_ms ASC')
        ref['insights']=self.all('insight',where='reference_id=?',args=(id,),order='created_at DESC')
        ref['frames']=self.all('frame',where='reference_id=?',args=(id,),order='time_ms ASC')
        return ref

    def dashboard(self):
        with self.connect() as con:
            def scalar(sql,args=()): return con.execute(sql,args).fetchone()[0]
            cats={r['category']:r['n'] for r in con.execute('SELECT category,COUNT(*) n FROM reference WHERE archived=0 GROUP BY category')}
            data={'total':scalar('SELECT COUNT(*) FROM reference WHERE archived=0'),
                  'photos':scalar("SELECT COUNT(*) FROM reference WHERE media_type='photo' AND archived=0"),
                  'videos':scalar("SELECT COUNT(*) FROM reference WHERE media_type='video' AND archived=0"),
                  'personal':cats.get('personal',0),
                  'internet':cats.get('internet',0),
                  'linked':cats.get('youtube',0),
                  'insights':scalar('SELECT COUNT(*) FROM insight'),
                  'review_queue':scalar("SELECT COUNT(*) FROM insight WHERE status='unreviewed'"),
                  'tasks_open':scalar("SELECT COUNT(*) FROM game_task WHERE status NOT IN ('done','archived')"),
                  'activities':scalar('SELECT COUNT(*) FROM activity'),
                  'media_bytes':scalar('SELECT COALESCE(SUM(bytes),0) FROM reference WHERE archived=0'),
                  'jobs_active':scalar("SELECT COUNT(*) FROM job WHERE state IN ('queued','processing')")}
        data['recent']=self.all('reference',where='archived=0',order='created_at DESC',limit=8)
        data['jobs']=self.all('job',order='created_at DESC',limit=8)
        data['recent_insights']=self.all('insight',where="status='unreviewed'",order='created_at DESC',limit=6)
        return data

    def backup(self):
        """Verify the SQLite backup before an application update can proceed.

        Leave original videos, bookmarks, notes and database in the permanent Research Library.
        """
        target=self.root/'backups'/('research-'+datetime.now().strftime('%Y%m%d-%H%M%S-%f')+'.sqlite3')
        partial=target.with_suffix('.sqlite3.partial')
        try:
            with self.connect() as src:
                dst=sqlite3.connect(str(partial))
                try:
                    src.backup(dst)
                    check=dst.execute('PRAGMA quick_check').fetchone()
                    if check is None or check[0]!='ok':
                        raise sqlite3.DatabaseError('SQLite backup integrity verification failed')
                finally: dst.close()
            if not partial.is_file() or partial.stat().st_size==0:
                raise OSError('SQLite backup was not created')
            partial.replace(target)
            return target
        except Exception:
            partial.unlink(missing_ok=True)
            raise
        # Verified backups are never automatically pruned.

    def safe_path(self, relpath):
        if not relpath: return None
        p=(self.root/relpath).resolve()
        if not p.is_relative_to(self.root): raise ValueError('Unsafe managed path')
        return p

    def media_exists(self, ref):
        return bool(ref.get('path') and self.safe_path(ref['path']).is_file())
