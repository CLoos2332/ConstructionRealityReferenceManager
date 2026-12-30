"""Additive game-interface reference research. No Unreal dependency or media duplication."""
from __future__ import annotations
from datetime import datetime, timezone
from pathlib import Path
import json
import re
import sqlite3
import zipfile
from .storage import now, uid

CATEGORIES = (
    'Real Pool Construction', 'Game UI & HUD', 'Main Menus', 'In-Game Menus',
    'Building & Placement Systems', 'Camera Controls', 'Construction & Management Gameplay',
    'Tutorials & Onboarding', 'Animations & Transitions', 'Other Game References',
)
CLASSIFICATIONS = ('menu', 'toolbar', 'panel', 'popup', 'camera', 'transition', 'HUD', 'building-tool', 'tutorial', 'other')
REVIEW_STATES = ('pending', 'in-review', 'approved', 'rejected', 'needs-revision')
TARGET_SYSTEMS = ('Main menu', 'New Game and Save/Load', 'Pool blueprint designer',
                  'Construction toolbar', 'Employee/crew management', 'Equipment management',
                  'Customer/job management', 'Finances and project budgets',
                  'Notifications and task tracking', 'Camera and time controls')
TROPICO_TAXONOMY = [
    {'area':'Top status information','study':'Resources, finance, population, capacity and alert hierarchy'},
    {'area':'Task tracking','study':'Objectives, urgency, persistent and dismissible notifications'},
    {'area':'Construction actions','study':'Selection, placement validity, budget feedback and build queues'},
    {'area':'Information panels','study':'Contextual details, progressive disclosure and inspector behavior'},
    {'area':'Game speed controls','study':'Pause, acceleration, camera/time coupling and feedback'},
    {'area':'Contextual menus','study':'Selection feedback, tooltips and action discoverability'},
]
SCHEMA = (
    '''CREATE TABLE IF NOT EXISTS research_profile (
        reference_id TEXT PRIMARY KEY REFERENCES reference(id) ON DELETE CASCADE,
        source_game TEXT NOT NULL DEFAULT '', feature TEXT NOT NULL DEFAULT '',
        categories TEXT NOT NULL DEFAULT '[]', review_status TEXT NOT NULL DEFAULT 'pending',
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL)''',
    '''CREATE TABLE IF NOT EXISTS ui_observation (
        id TEXT PRIMARY KEY, reference_id TEXT NOT NULL REFERENCES reference(id) ON DELETE CASCADE,
        frame_id TEXT REFERENCES frame(id) ON DELETE SET NULL,
        time_ms INTEGER NOT NULL DEFAULT 0, classification TEXT NOT NULL,
        element_function TEXT NOT NULL, effectiveness TEXT NOT NULL DEFAULT '',
        adaptation TEXT NOT NULL DEFAULT '', original_direction TEXT NOT NULL DEFAULT '',
        priority INTEGER NOT NULL DEFAULT 3 CHECK(priority BETWEEN 1 AND 5),
        status TEXT NOT NULL DEFAULT 'pending', reviewer_notes TEXT NOT NULL DEFAULT '',
        tags TEXT NOT NULL DEFAULT '[]', annotation TEXT NOT NULL DEFAULT '{}',
        screenshot_permission INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL)''',
    'CREATE INDEX IF NOT EXISTS ix_ui_observation_ref ON ui_observation(reference_id,time_ms)',
    '''CREATE TABLE IF NOT EXISTS ui_proposal (
        id TEXT PRIMARY KEY, observation_id TEXT NOT NULL REFERENCES ui_observation(id) ON DELETE CASCADE,
        reference_id TEXT NOT NULL REFERENCES reference(id) ON DELETE CASCADE,
        target_system TEXT NOT NULL, requirement TEXT NOT NULL, original_design TEXT NOT NULL,
        priority INTEGER NOT NULL DEFAULT 3 CHECK(priority BETWEEN 1 AND 5),
        status TEXT NOT NULL DEFAULT 'pending', reviewer_notes TEXT NOT NULL DEFAULT '',
        game_task_id TEXT REFERENCES game_task(id) ON DELETE SET NULL,
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL)''',
    'CREATE INDEX IF NOT EXISTS ix_ui_proposal_ref ON ui_proposal(reference_id,status)',
    '''CREATE TABLE IF NOT EXISTS ui_comparison (
        id TEXT PRIMARY KEY, left_frame_id TEXT NOT NULL REFERENCES frame(id) ON DELETE CASCADE,
        right_frame_id TEXT NOT NULL REFERENCES frame(id) ON DELETE CASCADE,
        notes TEXT NOT NULL, created_at TEXT NOT NULL)''',
)

def _txt(d,k,limit=20000,required=False):
    value=d.get(k,'')
    if not isinstance(value,str):raise ValueError(k+' must be text')
    value=value.strip()
    if required and not value:raise ValueError(k+' is required')
    if len(value)>limit:raise ValueError(k+' is too long')
    return value

def _id(value):
    if not isinstance(value,str) or not re.fullmatch(r'[a-f0-9]{32}',value):
        raise ValueError('Invalid record ID')
    return value

def _priority(d):
    try:v=int(d.get('priority',3))
    except (ValueError, TypeError):raise ValueError('Priority must be between 1 and 5')
    if v<1 or v>5:raise ValueError('Priority must be between 1 and 5')
    return v

def _json_list(d,k,allowed=None,max_items=30):
    items=d.get(k,[])
    if not isinstance(items,list) or len(items)>max_items:raise ValueError(k+' must be a list')
    out=[]
    for v in items:
        if not isinstance(v,str) or not (0<len(v)<=80):raise ValueError('Invalid '+k+' value')
        if allowed and v not in allowed:raise ValueError('Unknown '+k+': '+v)
        if v not in out:out.append(v)
    return out

def _status(d):
    s=_txt(d,'status',30) or 'pending'
    if s not in REVIEW_STATES:raise ValueError('Invalid review status')
    return s

def _box(d):
    b=d.get('annotation') or {}
    if not isinstance(b,dict):raise ValueError('Annotation must be an object')
    if not b:return {}
    if set(b)!={'x','y','w','h'}:raise ValueError('Annotation needs x, y, w, h')
    try:b={k:round(float(b[k]),4) for k in ('x','y','w','h')}
    except (ValueError,TypeError):raise ValueError('Invalid annotation coordinates')
    if any(not (0 <= n <= 1) for n in b.values()) or b['x']+b['w']>1.0001 or b['y']+b['h']>1.0001 or b['w']<=0 or b['h']<=0:
        raise ValueError('Annotation must fit within the image')
    return b

def _decode(r):
    if r is None:return None
    d=dict(r)
    for key in ('categories','tags','annotation'):
        if key in d:
            try:d[key]=json.loads(d[key])
            except (ValueError,TypeError):d[key]={} if key=='annotation' else []
    return d

class GameResearch:
    def __init__(self,store, migrate=True):
        self.store=store
        if migrate:self.migrate()

    def migrate(self):
        # Backup *before* a schema change. Do not touch existing media or identifiers.
        with self.store.connect() as con:
            ver=con.execute('PRAGMA user_version').fetchone()[0]
            present=con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='research_profile'").fetchone() is not None
        if ver>=3 and present:return None
        backup=self.store.backup() if self.store.db_path.exists() and self.store.db_path.stat().st_size else None
        try:
            with self.store.connect(write=True) as con:
                for statement in SCHEMA:con.execute(statement)
                con.execute('PRAGMA user_version=3')
        except Exception:
            # The connection transaction rolls back; pre-migration backup stays available.
            raise
        return backup

    def _video(self,reference_id):
        reference_id=_id(reference_id)
        r=self.store.one('reference',reference_id)
        if not r or r['media_type']!='video':raise ValueError('Video reference not found')
        return r

    def profile(self,reference_id):
        self._video(reference_id)
        with self.store.connect() as con:
            row=con.execute('SELECT * FROM research_profile WHERE reference_id=?',(reference_id,)).fetchone()
        return _decode(row) if row else {'reference_id':reference_id,'source_game':'','feature':'','categories':['Real Pool Construction'],'review_status':'pending'}

    def save_profile(self,reference_id,data):
        self._video(reference_id)
        title=_txt(data,'source_game',120)
        feature=_txt(data,'feature',180)
        cats=_json_list(data,'categories',CATEGORIES,10)
        if not cats:cats=['Real Pool Construction']
        status=_status(data)
        with self.store.connect(write=True) as con:
            con.execute('''INSERT INTO research_profile (reference_id,source_game,feature,categories,review_status,created_at,updated_at)
            VALUES (?,?,?,?,?,?,?) ON CONFLICT(reference_id) DO UPDATE SET
            source_game=excluded.source_game,feature=excluded.feature,categories=excluded.categories,
            review_status=excluded.review_status,updated_at=excluded.updated_at''',
            (reference_id,title,feature,json.dumps(cats),status,now(),now()))
        return self.profile(reference_id)

    def video_index(self,game='',category='',feature='',status='',query=''):
        game=game.lower().strip();feature=feature.lower().strip();query=query.lower().strip()
        if category and category not in CATEGORIES:raise ValueError('Invalid category')
        if status and status not in REVIEW_STATES:raise ValueError('Invalid status')
        with self.store.connect() as con:
            rows=con.execute('''SELECT r.id,r.title,r.status AS media_status,r.source_url,r.path,r.original_name,r.attribution,r.rights,r.provenance,r.notes,r.tags,r.created_at,
                 p.source_game,p.feature,p.categories,p.review_status
                 FROM reference r LEFT JOIN research_profile p ON p.reference_id=r.id
                 WHERE r.media_type='video' AND r.archived=0 ORDER BY r.created_at DESC LIMIT 2000''').fetchall()
        out=[]
        for row in rows:
            r=_decode(row)
            r['categories']=r.get('categories') or ['Real Pool Construction']
            r['review_status']=r.get('review_status') or 'pending'
            if game and game not in (r['source_game'] or '').lower():continue
            if feature and feature not in (r['feature'] or '').lower():continue
            if category and category not in r['categories']:continue
            if status and r['review_status']!=status:continue
            if query and query not in (' '.join([r['title'],r.get('source_game') or '',r.get('feature') or '',r.get('notes') or '']+r['tags'])).lower():continue
            out.append(r)
        return out

    def frames(self):
        with self.store.connect() as con:
            rows=con.execute('''SELECT f.id,f.reference_id,f.time_ms,r.title,r.rights,r.source_url,
              COALESCE(p.source_game,'') source_game FROM frame f JOIN reference r ON r.id=f.reference_id
              LEFT JOIN research_profile p ON p.reference_id=r.id
              WHERE r.media_type='video' AND r.archived=0 ORDER BY f.created_at DESC LIMIT 1000''').fetchall()
        return [_decode(x) for x in rows]

    def observations(self,reference_id=None):
        if reference_id:self._video(reference_id)
        with self.store.connect() as con:
            rows=con.execute('SELECT * FROM ui_observation '+('WHERE reference_id=? ' if reference_id else '')+'ORDER BY created_at DESC LIMIT 2000',
                             (reference_id,) if reference_id else ()).fetchall()
        return [_decode(r) for r in rows]

    def observation(self,observation_id):
        with self.store.connect() as con:
            row=con.execute('SELECT * FROM ui_observation WHERE id=?',(_id(observation_id),)).fetchone()
        if not row:raise ValueError('UI observation not found')
        return _decode(row)

    def save_observation(self,data, observation_id=None):
        if observation_id:
            old=self.observation(observation_id)
            reference_id=old['reference_id']
        else:
            reference_id=_id(data.get('reference_id'));self._video(reference_id)
        frame_id=data.get('frame_id') or None
        if frame_id:
            frame=self.store.one('frame',_id(frame_id))
            if not frame or frame['reference_id']!=reference_id:raise ValueError('Frame must belong to this video')
        classification=_txt(data,'classification',40,required=True)
        if classification not in CLASSIFICATIONS:raise ValueError('Invalid UI classification')
        time_ms=data.get('time_ms',0)
        try:time_ms=int(time_ms)
        except (ValueError,TypeError):raise ValueError('Invalid timestamp')
        if time_ms<0 or time_ms>864000000:raise ValueError('Invalid timestamp')
        raw={
            'frame_id':frame_id,'time_ms':time_ms,'classification':classification,
            'element_function':_txt(data,'element_function',3000,required=True),
            'effectiveness':_txt(data,'effectiveness',3000),
            'adaptation':_txt(data,'adaptation',3000),
            'original_direction':_txt(data,'original_direction',3000),
            'priority':_priority(data),'status':_status(data),
            'reviewer_notes':_txt(data,'reviewer_notes',3000),
            'tags':json.dumps(_json_list(data,'tags')),
            'annotation':json.dumps(_box(data)),
            'screenshot_permission':int(data.get('screenshot_permission') is True),
            'updated_at':now()
        }
        with self.store.connect(write=True) as con:
            if observation_id:
                con.execute('UPDATE ui_observation SET '+','.join(f'{k}=?' for k in raw)+' WHERE id=?',(*raw.values(),observation_id))
                oid=observation_id
            else:
                oid=uid()
                con.execute('INSERT INTO ui_observation ('+','.join(['id','reference_id','created_at']+list(raw))+') VALUES ('+','.join('?' for _ in range(len(raw)+3))+')',(oid,reference_id,now(),*raw.values()))
        return self.observation(oid)

    def proposals(self,reference_id=None):
        if reference_id:self._video(reference_id)
        with self.store.connect() as con:
            rows=con.execute('SELECT * FROM ui_proposal '+('WHERE reference_id=? ' if reference_id else '')+'ORDER BY created_at DESC LIMIT 2000',
                             (reference_id,) if reference_id else ()).fetchall()
        return [_decode(r) for r in rows]

    def proposal(self,proposal_id):
        with self.store.connect() as con:
            r=con.execute('SELECT * FROM ui_proposal WHERE id=?',(_id(proposal_id),)).fetchone()
        if not r:raise ValueError('Proposal not found')
        return _decode(r)

    def save_proposal(self,data,proposal_id=None):
        old=self.proposal(proposal_id) if proposal_id else None
        obs=self.observation(old['observation_id'] if old else _id(data.get('observation_id')))
        system=_txt(data,'target_system',100,required=True)
        if system not in TARGET_SYSTEMS:raise ValueError('Invalid target system')
        values={'target_system':system,'requirement':_txt(data,'requirement',6000,required=True),
                'original_design':_txt(data,'original_design',6000,required=True),
                'priority':_priority(data),'status':_status(data),
                'reviewer_notes':_txt(data,'reviewer_notes',5000),'updated_at':now()}
        with self.store.connect(write=True) as con:
            if old:
                con.execute('UPDATE ui_proposal SET '+','.join(k+'=?' for k in values)+' WHERE id=?',(*values.values(),proposal_id))
                pid=proposal_id
            else:
                pid=uid();con.execute('INSERT INTO ui_proposal ('+','.join(['id','observation_id','reference_id','created_at']+list(values))+') VALUES ('+','.join('?' for _ in range(len(values)+4))+')',
                                      (pid,obs['id'],obs['reference_id'],now(),*values.values()))
        return self.proposal(pid)

    def approve_task(self,proposal_id):
        """One atomic explicit handoff; concurrent clicks never create duplicate tasks."""
        proposal_id=_id(proposal_id)
        with self.store.connect(write=True) as con:
            p=con.execute('SELECT * FROM ui_proposal WHERE id=?',(proposal_id,)).fetchone()
            if not p:raise ValueError('Proposal not found')
            if p['status']!='approved':raise ValueError('Approve the proposal before making a game task')
            if p['game_task_id']:
                tid=p['game_task_id']
            else:
                tid=uid();timestamp=now()
                con.execute('INSERT INTO game_task '
                            '(id,reference_id,insight_id,title,details,system,status,priority,acceptance,created_at,updated_at) '
                            'VALUES (?,?,?,?,?,?,?,?,?,?,?)',
                (tid,p['reference_id'],None,p['target_system']+': '+p['requirement'][:140],
                 p['requirement']+'\nOriginal design direction: '+p['original_design'],
                 'UI / UX','backlog',p['priority'],
                 'Review the original proposal '+p['id']+' and implement a distinct design, not copied assets.',
                 timestamp,timestamp))
                con.execute('UPDATE ui_proposal SET game_task_id=?,updated_at=? WHERE id=?',
                            (tid,timestamp,p['id']))
        return self.store.one('game_task',tid)

    def comparisons(self):
        with self.store.connect() as con:
            rows=con.execute('SELECT * FROM ui_comparison ORDER BY created_at DESC LIMIT 300').fetchall()
        return [_decode(r) for r in rows]

    def save_comparison(self,data):
        a=_id(data.get('left_frame_id'));b=_id(data.get('right_frame_id'))
        if a==b:raise ValueError('Select two different frames')
        left=self.store.one('frame',a);right=self.store.one('frame',b)
        if not left or not right:raise ValueError('Frame no longer exists')
        for frame in (left,right):self._video(frame['reference_id'])
        notes=_txt(data,'notes',6000,required=True)
        cid=uid()
        with self.store.connect(write=True) as con:
            con.execute('INSERT INTO ui_comparison VALUES (?,?,?,?,?)',(cid,a,b,notes,now()))
        return {'id':cid,'left_frame_id':a,'right_frame_id':b,'notes':notes,'created_at':now()}

    def export_handoff(self,include_screenshots=False):
        """Produce a manual-only portable bundle. Copy only frames explicitly approved for inclusion."""
        stamp=datetime.now().strftime('%Y%m%d-%H%M%S-%f')
        target=self.store.root/'exports'/('game-ui-handoff-'+stamp+'.zip')
        profiles=self.video_index();observations=self.observations();proposals=self.proposals();comparisons=self.comparisons()
        frames={fr['id']:fr for fr in self.frames()}
        approved={p['observation_id'] for p in proposals if p['status']=='approved'}
        exported_frames={}
        with zipfile.ZipFile(target,'w',compression=zipfile.ZIP_DEFLATED) as z:
            if include_screenshots:
                for obs in observations:
                    fid=obs.get('frame_id')
                    if not fid or fid not in frames or not obs['screenshot_permission'] or obs['id'] not in approved:continue
                    fr=self.store.one('frame',fid)
                    try:file=self.store.safe_path(fr['path'])
                    except (ValueError,TypeError):continue
                    if file.is_file() and 0<file.stat().st_size<=6*1024**2:
                        arc='approved_screenshots/'+fid+'.jpg'
                        z.write(file,arc);exported_frames[fid]=arc
            manifest={
                'format':'com.poolconstructionsimulator.reference-manager.game-ui',
                'schema_version':'1.0.0','generated_at':now(),'integration':'manual/offline',
                'purpose':'Reference research and original design proposals, not permission to clone any game UI',
                'approved_design_count':sum(p['status']=='approved' for p in proposals),
                'references':profiles,'observations':observations,'proposals':proposals,
                'comparisons':comparisons,'frames':frames,'included_screenshots':exported_frames,
                'rights_policy':'Frames are exported only when a reviewer explicitly permits screenshot export and its linked proposal is approved; permission must still be independently verified.'
            }
            z.writestr('game_ui_handoff_v1.json',json.dumps(manifest,indent=2,ensure_ascii=False))
            z.writestr('README.md', '# Game UI reference handoff\n\nManual review only. Do not copy protected game artwork, branding, exact layouts, or icons.\n\nThe exporter does not modify Unreal. Review source permission and distinguish inspiration from final original designs.\n')
        return target
