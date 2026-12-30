"""Game-development exports with traceable reference IDs and source URLs."""
import csv, io, json, re
from datetime import datetime
from pathlib import Path
from .storage import now
from . import VERSION


def csv_safe(value):
    if value is None:return ''
    if isinstance(value,(list,dict)): value=json.dumps(value,ensure_ascii=False)
    v=str(value)
    # Prevent spreadsheet formula injection when opening CSV in Excel.
    if v.lstrip().startswith(('=','+','-','@','\t','\r')):return "'"+v
    return v

def write_csv(path, rows, columns):
    with Path(path).open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f);w.writerow(columns)
        for row in rows:w.writerow([csv_safe(row.get(c,'')) for c in columns])

EXPORT_FORMAT = 'com.poolconstructionsimulator.reference-manager'
EXPORT_SCHEMA_VERSION = '1.0.0'

def build_exports(store):
    dir=store.root/'exports'/datetime.now().strftime('export-%Y%m%d-%H%M%S-%f')
    dir.mkdir(parents=True,exist_ok=False)
    refs=[r for r in store.all('reference',order='created_at DESC',limit=2000) if r['media_type']=='video']
    video_ids={r['id'] for r in refs}
    stages=store.all('stage',order='sort_order ASC',limit=300)
    insights=[i for i in store.all('insight',order='created_at DESC',limit=2000) if i['reference_id'] in video_ids]
    insight_ids={i['id'] for i in insights}
    tasks=[t for t in store.all('game_task',order='created_at DESC',limit=2000)
           if (not t.get('reference_id') or t['reference_id'] in video_ids)
           and (not t.get('insight_id') or t['insight_id'] in insight_ids)]
    activities=[a for a in store.all('activity',order='created_at DESC',limit=2000)
                if not a.get('source_ref_id') or a['source_ref_id'] in video_ids]
    bookmarks=[b for b in store.all('bookmark',order='created_at DESC',limit=2000) if b['reference_id'] in video_ids]
    frames=[f for f in store.all('frame',order='created_at DESC',limit=2000) if f['reference_id'] in video_ids]
    snapshot={'app':'Construction Reality Reference Manager','version':VERSION,'exported_at':now(),
              'note':'Media stays in the original research library. Paths are local, and permissions are not transferred by this export.',
              'references':refs,'construction_stages':stages,'worker_activities':activities,
              'observations':insights,'game_tasks':tasks,'bookmarks':bookmarks,'frames':frames}
    (dir/'research_manifest.json').write_text(json.dumps(snapshot,indent=2,ensure_ascii=False),encoding='utf-8')
    # Versioned, append-only data contract for optional offline Unreal tooling.
    # The Reference Manager never writes to the game project or imports Unreal modules.
    game_export = {
        'format': EXPORT_FORMAT, 'schema_version': EXPORT_SCHEMA_VERSION,
        'generated_at': now(), 'producer_version': VERSION,
        'integration_mode': 'manual-offline-export',
        'media_policy': 'metadata-only; local relative media paths are not copied',
        'scope': 'standalone-research-library',
        'data': {
            'references': refs, 'stages': stages, 'worker_activities': activities,
            'observations': insights, 'implementation_tasks': tasks,
            'bookmarks': bookmarks, 'frame_snapshots': frames
        }
    }
    (dir/'game_reference_v1.json').write_text(json.dumps(game_export,indent=2,ensure_ascii=False),encoding='utf-8')
    write_csv(dir/'unreal_game_tasks.csv',tasks,['id','title','system','status','priority','details','acceptance','insight_id','reference_id'])
    write_csv(dir/'worker_activities.csv',activities,['id','title','stage_key','worker_role','actions','tools','movement','teamwork','safety','animation_notes','audio','source_ref_id'])
    write_csv(dir/'reference_index.csv',refs,['id','title','category','provenance','stage_key','priority','media_type','original_name','path','source_url','attribution','rights','notes'])
    write_csv(dir/'observations.csv',insights,['id','reference_id','category','time_ms','observation','game_impact','proposed_action','confidence','status'])
    write_csv(dir/'construction_stages.csv',stages,['key','title','phase','sort_order','dependencies','description','crew','equipment','materials','quality','safety','weather','audio','duration_note'])
    task_by_insight={x['insight_id']:x for x in tasks if x.get('insight_id')}
    ref_by_id={r['id']:r for r in refs}
    lines=['# Pool Construction Simulator — Reality Research Brief','',
           f'Exported: {now()}  |  App version: {VERSION}','',
           '> Observations are user-entered research. Starter construction stages are planning prompts, not verified production or regulatory specifications.','',
           '## Research coverage','',f'- {len(refs)} video references (legacy photos intentionally excluded)',
           f'- {len(insights)} observations; {len(tasks)} game implementation tasks','',
           '## Construction phase reference map','']
    for s in stages:
        related=[r for r in refs if r.get('stage_key')==s['key'] and not r.get('archived')]
        lines += [f'### {s["title"]}',f'Phase: {s["phase"]} | Reference count: {len(related)}',
                  f'Dependencies: {", ".join(s["dependencies"]) or "None"}','',s['description'],'',
                  f'Crew: {s["crew"]}  |  Machinery & tools: {s["equipment"]}',
                  f'Quality checkpoint: {s["quality"]}',f'Safety research: {s["safety"]}',
                  f'Weather: {s["weather"]}  |  Sound: {s["audio"]}','']
        for r in related:
            lines += [f'- **{r["title"]}** — `{r["id"]}`; {r["provenance"]}; {r["source_url"] or r["path"] or "link"}']
        lines.append('')
    lines += ['## Evidence to game design','']
    for x in insights:
        ref=ref_by_id.get(x['reference_id'],{})
        lines += [f'### {x["category"]}: {ref.get("title","Unknown reference")}',
                  f'Source: `{x["reference_id"]}` | Time: {x["time_ms"] / 1000:.1f}s | {x["confidence"]}',
                  f'Observation: {x["observation"]}',f'Game impact: {x["game_impact"]}',
                  f'Action: {x["proposed_action"]}',
                  f'Implementation task: {task_by_insight.get(x["id"],{}).get("title","Not assigned")}', '']
    lines += ['## Implementation tasks','']
    for t in tasks:
        lines += [f'- [{"x" if t["status"]=="done" else " "}] **{t["title"]}** ({t["system"]}, {t["status"]}, priority {t["priority"]}) — {t["details"]}']
    (dir/'game_research_brief.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    return dir


def build_ai_review_pack(store, reference_id):
    """Small portable evidence bundle for voluntary review in ChatGPT or Codex.

    Never includes the original (possibly huge) video file. Never performs
    inference. Nothing is transmitted to any cloud by this operation.
    """
    import zipfile
    ref=store.detail(reference_id)
    if not ref or ref['media_type']!='video' or not store.media_exists(ref):
        raise ValueError('Download or import this video before creating a review pack')
    target=store.root/'exports'/('video-review-'+ref['id'][:12]+'-'+datetime.now().strftime('%Y%m%d-%H%M%S-%f')+'.zip')
    frames=[]
    with zipfile.ZipFile(target,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        for fr in sorted(ref['frames'],key=lambda f:f['time_ms'])[:36]:
            file=store.safe_path(fr['path'])
            if file.is_file() and 0 < file.stat().st_size <= 8*1024**2:
                relative=f'frames/{fr["id"]}.jpg'
                z.write(file,relative)
                frames.append({'time_ms':fr['time_ms'],'file':relative,'note':fr['note']})
        if ref.get('transcript_path'):
            caption=store.safe_path(ref['transcript_path'])
            if caption.is_file() and caption.stat().st_size <= 4*1024**2:
                z.write(caption,'captions/source_en.vtt')
        bundle={'type':'crrm-video-ai-review-pack','schema_version':'1.0.0',
                'created_at':now(),'video_reference_id':ref['id'],'source_url':ref['source_url'],
                'title':ref['title'],'attribution':ref['attribution'],'rights':ref['rights'],
                'duration_ms':ref['duration_ms'],'stage_key':ref['stage_key'],
                'original_video_included':False,'frames':frames,
                'bookmarks':ref['bookmarks'],'existing_observations':ref['insights'],
                'limits':'Frames are sampled still images, not comprehensive video or audio. Captions may contain errors.'}
        z.writestr('video_review_manifest.json',json.dumps(bundle,indent=2,ensure_ascii=False))
        z.writestr('READ_ME_FOR_AI.md',
'''# Video research for Pool Construction Simulator

This archive includes frames sampled from a permitted construction video, precise video timestamps, optional captions, bookmarks and any existing notes. The full video is not included.

**Review request:** Study the available frames and caption evidence. Produce a timestamped, grounded reference breakdown for pool construction methods, job sequencing, workers and machinery, equipment-pad plumbing, materials, safety, audio cues supported by captions, staging/crew coordination, and potential Unreal gameplay, animations and game tasks. Clearly separate **directly observed** details from **inference** and **uncertain** items. Do not invent footage between samples; request additional frames or video clips for anything missing.

**Safety:** The reference is not a substitute for code compliance, engineering specifications or an actual construction plan. No automatic game changes are authorized.
''')
    return target
