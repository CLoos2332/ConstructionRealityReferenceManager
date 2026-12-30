"""Non-destructive recovery of older, independent CRRM video libraries.

Older desktop releases preferred a Research Library beside their EXE; release
updates could therefore accidentally switch libraries. This module discovers
only plausible user-local CRRM libraries and merges their research into the
stable per-user destination. It NEVER moves, deletes, or edits source libraries.
"""
from __future__ import annotations
from pathlib import Path
from contextlib import closing
import hashlib
import os
import shutil
import sqlite3
import uuid
import time

from .storage import now

SKIP_DIRS = frozenset({'.git', '.venv', 'node_modules', 'media', 'thumbs', 'frames', 'transcripts',
                       'tools', 'backups', 'exports', 'incoming', 'updates', 'AppData', 'Windows',
                       '$Recycle.Bin', 'Program Files', 'Program Files (x86)'})
USER_TABLES = ('reference', 'bookmark', 'insight', 'game_task', 'activity', 'frame')


def is_game_path(path: Path) -> bool:
    value = str(path.resolve()).replace('/', '\\').rstrip('\\').casefold()
    forbidden = r'c:\unrealprojects\poolconstructionsimulator'
    return value == forbidden or value.startswith(forbidden + '\\')


def library_id(folder: Path) -> str:
    return hashlib.sha256(str(folder.resolve()).casefold().encode('utf-8')).hexdigest()[:24]


def library_summary(folder: Path):
    db = folder / 'research.sqlite3'
    if not folder.is_dir() or not db.is_file() or db.is_symlink() or is_game_path(folder):
        return None
    try:
        uri = db.resolve().as_uri() + '?mode=ro'
        with closing(sqlite3.connect(uri, uri=True, timeout=3)) as con:
            count = con.execute("SELECT COUNT(*) FROM reference WHERE media_type='video'").fetchone()[0]
            local = con.execute("SELECT COUNT(*) FROM reference WHERE media_type='video' AND path IS NOT NULL AND path!=''").fetchone()[0]
            notes = con.execute('SELECT COUNT(*) FROM insight').fetchone()[0]
        return {'id': library_id(folder), 'path': str(folder.resolve()),
                'videos': count, 'with_file_record': local, 'observations': notes}
    except (OSError, sqlite3.DatabaseError):
        return None


def scan_libraries(current: Path, *, home=None, app_dir=None, roots=None, max_depth=7, max_dirs=9000, max_seconds=35, progress=None, should_cancel=None):
    """Scan narrow, familiar user folders; never follow symlinks or scan game project."""
    current = Path(current).resolve()
    started = time.monotonic()
    user_home = Path(home or os.getenv('USERPROFILE') or Path.home()).resolve()
    local = os.getenv('LOCALAPPDATA')
    candidates = list(roots) if roots is not None else [user_home / x for x in ('Downloads', 'Documents', 'Desktop')]
    if app_dir:
        app = Path(app_dir).resolve()
        candidates.extend((app, app.parent))
    if local:
        candidates.append(Path(local) / 'ConstructionRealityReferenceManager')
    # Include a canonical library discovered in an earlier release's custom location.
    discovered = {}
    visited = set()
    directories = 0
    for candidate in candidates:
        stack = [(Path(candidate), 0)]
        while stack and directories < max_dirs:
            if should_cancel and should_cancel():break
            if time.monotonic() - started >= max_seconds:
                break
            path, depth = stack.pop()
            try:
                if path.is_symlink() or not path.is_dir() or is_game_path(path):
                    continue
                resolved = path.resolve()
                if resolved in visited:
                    continue
                visited.add(resolved)
                directories += 1
                if progress and (directories == 1 or directories % 100 == 0):
                    try: progress(directories, len(discovered))
                    except Exception: pass
                if resolved.name.casefold() == 'research library' and resolved != current:
                    info = library_summary(resolved)
                    if info and (info['videos'] or info['observations']):
                        discovered[info['id']] = info
                    continue
                if depth >= max_depth:
                    continue
                with os.scandir(path) as entries:
                    dirs = [Path(e.path) for e in entries
                            if e.is_dir(follow_symlinks=False) and
                            (e.name not in SKIP_DIRS or (e.name == 'AppData' and depth == 0))]
                for child in reversed(sorted(dirs, key=lambda x: x.name.lower())):
                    stack.append((child, depth + 1))
            except (OSError, PermissionError):
                continue
    if progress:
        try: progress(directories, len(discovered))
        except Exception: pass
    return sorted(discovered.values(), key=lambda x: (x['videos'], x['with_file_record']), reverse=True)


def _columns(con, table):
    return {r[1] for r in con.execute('PRAGMA table_info(' + table + ')')}


def _records(con, table):
    if table not in USER_TABLES:
        raise ValueError('Unrecognized recovery table')
    if table not in {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}:
        return []
    return [dict(r) for r in con.execute('SELECT * FROM ' + table)]


def _file_sha(path):
    h = hashlib.sha256()
    with path.open('rb') as src:
        for chunk in iter(lambda: src.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def _file_for_recovery(source: Path, rel):
    if not rel or not isinstance(rel, str):
        return None
    candidate = source / rel
    try:
        valid = candidate.resolve().is_relative_to(source.resolve()) and candidate.is_file() and not candidate.is_symlink()
    except (OSError, RuntimeError, ValueError):
        valid = False
    return candidate if valid else None


def _usable_media(folder: Path, rel):
    """A zero-byte or absent file is not a successful recovered video."""
    file=_file_for_recovery(folder,rel)
    if not file:return None
    try:return file if file.stat().st_size>0 else None
    except OSError:return None


def _copy_to_library(source_file, dest_root, subfolder, origin_id, *, created_files):
    if source_file is None:
        return None
    suffix = source_file.suffix.lower()
    if suffix not in {'.mp4', '.mov', '.webm', '.mkv', '.avi', '.m4v', '.wmv', '.jpg', '.jpeg', '.png', '.webp', '.vtt', '.srt', '.txt'}:
        return None
    # UUID leaf avoids conflict with existing records even when old IDs collide.
    rel = f'{subfolder}/recovered/{origin_id}/{uuid.uuid4().hex}{suffix}'
    dest = dest_root / rel
    dest.parent.mkdir(parents=True, exist_ok=True)
    temp = dest.with_suffix(dest.suffix + '.partial')
    try:
        with source_file.open('rb') as src, temp.open('xb') as dst:
            shutil.copyfileobj(src, dst, length=1024 * 1024)
        if _file_sha(temp) != _file_sha(source_file):
            raise IOError('Copied video checksum mismatch')
        temp.replace(dest)
        created_files.append(dest)
        return rel
    finally:
        temp.unlink(missing_ok=True)


def _insert_row(con, table, data):
    columns = list(data)
    sql = f'INSERT INTO {table} (' + ','.join(columns) + ') VALUES (' + ','.join('?' for _ in columns) + ')'
    con.execute(sql, [data[c] for c in columns])


def recover_library(store, source, progress=lambda value, message: None, should_cancel=None):
    """Copy videos, metadata, bookmarks, observations, frames, tasks and custom activities.

    Existing destination records and media are never deleted or overwritten.
    Database changes are transactional; newly copied files are cleaned up
    on failure. Sources remain immutable. Re-running is idempotent via an
    origin-to-destination mapping table.
    """
    def check_cancelled():
        if should_cancel and should_cancel():raise InterruptedError('Recovery stopped safely before database commit')
    check_cancelled()
    source = Path(source).resolve()
    dest = store.root.resolve()
    if source == dest or is_game_path(source) or is_game_path(dest):
        raise ValueError('Source and destination must be separate, and outside the Unreal project')
    if library_summary(source) is None:
        raise ValueError('This folder does not contain a readable older research database')
    progress(2, 'Backing up the current database; originals will not be changed')
    backup = store.backup()
    created_files = []
    committed = False
    result = {'source': str(source), 'backup': str(backup), 'videos_added': 0,
              'video_files_restored': 0, 'videos_already_present': 0,
              'missing_video_files': 0, 'bookmarks_added': 0, 'observations_added': 0,
              'tasks_added': 0, 'frames_added': 0, 'activities_added': 0}
    snapshot = dest / 'incoming' / ('recovery-snapshot-' + uuid.uuid4().hex + '.sqlite3')
    try:
        progress(8, 'Reading old research metadata and preparing video copies')
        source_uri = (source / 'research.sqlite3').resolve().as_uri() + '?mode=ro'
        with closing(sqlite3.connect(source_uri, uri=True, timeout=20)) as original:
            with closing(sqlite3.connect(snapshot)) as snap:
                original.backup(snap)
        with closing(sqlite3.connect(snapshot)) as src:
            src.row_factory = sqlite3.Row
            src.execute('PRAGMA query_only=ON')
            refs = [r for r in _records(src, 'reference') if r.get('media_type') == 'video']
            bookmarks = _records(src, 'bookmark')
            insights = _records(src, 'insight')
            tasks = _records(src, 'game_task')
            activities = _records(src, 'activity')
            frames = _records(src, 'frame')
            origin = library_id(source)
            # Stage and SHA-256-verify large media OUTSIDE SQLite write locks.
            # Previous releases copied gigabytes inside BEGIN IMMEDIATE,
            # blocking health checks, download updates and recovery progress.
            prepared_media, prepared_thumbs, prepared_captions, prepared_frames = {}, {}, {}, {}
            valid_refs = {r['id'] for r in refs}
            with store.connect() as peek:
                map_exists = bool(peek.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='recovery_map'").fetchone())
                for ix, row in enumerate(refs):
                    check_cancelled()
                    old_id = row['id']
                    found = None
                    if map_exists:
                        mapped_id = peek.execute('SELECT new_id FROM recovery_map WHERE origin=? AND table_name=? AND old_id=?',
                                                 (origin,'reference',old_id)).fetchone()
                        if mapped_id:
                            found = peek.execute('SELECT * FROM reference WHERE id=?',(mapped_id[0],)).fetchone()
                    if found is None:
                        found = peek.execute('SELECT * FROM reference WHERE id=?',(old_id,)).fetchone()
                        if found is not None and found['source_url'] != row.get('source_url'):found = None
                    if found is None and row.get('sha256'):
                        found = peek.execute('SELECT * FROM reference WHERE sha256=?',(row['sha256'],)).fetchone()
                    if found is None and row.get('source_url') and row.get('category')=='youtube':
                        found = peek.execute('SELECT * FROM reference WHERE category=? AND source_url=?',
                                             ('youtube',row['source_url'])).fetchone()
                    oldfile = _file_for_recovery(source,row.get('path'))
                    if oldfile and not (found is not None and _usable_media(dest,found['path'])):
                        prepared_media[old_id] = _copy_to_library(oldfile,dest,'media',origin,created_files=created_files)
                    if old_id in valid_refs:
                        thumb = _file_for_recovery(source,'thumbs/'+old_id+'.jpg')
                        if thumb and not (found is not None and (dest/'thumbs'/(found['id']+'.jpg')).is_file()):
                            prepared_thumbs[old_id] = _copy_to_library(thumb,dest,'thumbs',origin,created_files=created_files)
                        caption = _file_for_recovery(source,row.get('transcript_path'))
                        if caption and not (found is not None and found['transcript_path']):
                            prepared_captions[old_id] = _copy_to_library(caption,dest,'transcripts',origin,created_files=created_files)
                    if ix % 5 == 0:
                        progress(10 + int(65*(ix+1)/max(1,len(refs))),
                                 f'Verified and prepared {ix+1}/{len(refs)} prior videos')
                for ix,row in enumerate(frames):
                    check_cancelled()
                    if row.get('reference_id') not in valid_refs:continue
                    if map_exists and peek.execute('SELECT 1 FROM recovery_map WHERE origin=? AND table_name=? AND old_id=?',
                                                   (origin,'frame',row['id'])).fetchone():continue
                    original = _file_for_recovery(source,row.get('path'))
                    if original:
                        prepared_frames[row['id']] = _copy_to_library(original,dest,'frames',origin,created_files=created_files)
                    if ix % 20 == 0:
                        progress(75 + int(12*(ix+1)/max(1,len(frames))),
                                 f'Prepared {ix+1}/{len(frames)} timeline frames')
            check_cancelled()
            progress(89,'Committing recovered research records')
            with store.connect(write=True) as dst:
                dst.execute('''CREATE TABLE IF NOT EXISTS recovery_map (
                    origin TEXT NOT NULL, table_name TEXT NOT NULL, old_id TEXT NOT NULL,
                    new_id TEXT NOT NULL, PRIMARY KEY(origin, table_name, old_id))''')
                target_cols = {table: _columns(dst, table) for table in USER_TABLES}
                mapping = {}
                def mapped(table, old_id):
                    if not old_id: return None
                    key = (table, old_id)
                    if key in mapping: return mapping[key]
                    old = dst.execute('SELECT new_id FROM recovery_map WHERE origin=? AND table_name=? AND old_id=?',
                                      (origin, table, old_id)).fetchone()
                    if old:
                        mapping[key] = old[0]
                        return old[0]
                    return None
                def save_map(table, old_id, new_id):
                    dst.execute('INSERT OR IGNORE INTO recovery_map (origin, table_name, old_id, new_id) VALUES (?,?,?,?)',
                                (origin, table, old_id, new_id))
                    mapping[(table, old_id)] = new_id
                for index, row in enumerate(refs):
                    old_id = row['id']
                    existing_id = mapped('reference', old_id)
                    if existing_id:
                        # A re-run should also be able to restore a previously missing file.
                        existing = dst.execute('SELECT * FROM reference WHERE id=?', (existing_id,)).fetchone()
                    else:
                        existing = dst.execute('SELECT * FROM reference WHERE id=?', (old_id,)).fetchone()
                        if existing and existing['source_url'] != row.get('source_url'):
                            existing = None
                        if not existing and row.get('sha256'):
                            existing = dst.execute('SELECT * FROM reference WHERE sha256=?', (row['sha256'],)).fetchone()
                        if not existing and row.get('source_url') and row.get('category') == 'youtube':
                            existing = dst.execute('SELECT * FROM reference WHERE source_url=? AND category=?',
                                                   (row['source_url'], 'youtube')).fetchone()
                        existing_id = existing['id'] if existing else (old_id if not dst.execute('SELECT 1 FROM reference WHERE id=?',(old_id,)).fetchone() else uuid.uuid4().hex)
                    if existing:
                        result['videos_already_present'] += 1
                    oldfile = _file_for_recovery(source, row.get('path'))
                    has_target_file = bool(existing and _usable_media(dest, existing['path']))
                    media_rel = existing['path'] if has_target_file else None
                    if oldfile and not has_target_file:
                        media_rel = prepared_media.get(old_id)
                        if media_rel: result['video_files_restored'] += 1
                    elif row.get('path') and not oldfile and not has_target_file:
                        result['missing_video_files'] += 1
                    if existing:
                        if media_rel and not has_target_file:
                            dst.execute('UPDATE reference SET path=?, bytes=?, status=?, sha256=COALESCE(sha256, ?) WHERE id=?',
                                        (media_rel, (dest / media_rel).stat().st_size, 'ready',
                                         row.get('sha256') if not dst.execute('SELECT 1 FROM reference WHERE sha256=? AND id!=?',(row.get('sha256'),existing_id)).fetchone() else None, existing_id))
                    else:
                        data = {k: v for k,v in row.items() if k in target_cols['reference']}
                        data['id'] = existing_id
                        data['path'] = media_rel
                        data['bytes'] = (dest / media_rel).stat().st_size if media_rel else 0
                        if not media_rel: data['status'] = 'link-only' if data.get('source_url') else 'missing-file'
                        if data.get('stage_key') and not dst.execute('SELECT 1 FROM stage WHERE key=?', (data['stage_key'],)).fetchone():
                            data['stage_key'] = None
                        if data.get('sha256') and dst.execute('SELECT 1 FROM reference WHERE sha256=?',(data['sha256'],)).fetchone():
                            data['sha256'] = None
                        _insert_row(dst, 'reference', data)
                        result['videos_added'] += 1
                    save_map('reference', old_id, existing_id)
                    if media_rel:
                        dst_thumb = dest / 'thumbs' / (existing_id + '.jpg')
                        tmp = prepared_thumbs.get(old_id)
                        if tmp and not dst_thumb.exists():
                            (dest / tmp).replace(dst_thumb)
                            created_files[created_files.index(dest / tmp)] = dst_thumb
                        caption = prepared_captions.get(old_id)
                        if caption and not dst.execute('SELECT transcript_path FROM reference WHERE id=?', (existing_id,)).fetchone()[0]:
                            dst.execute('UPDATE reference SET transcript_path=? WHERE id=?',(caption,existing_id))
                def import_related(table, items, ref_key='reference_id', result_key=None):
                    for row in items:
                        old_id = row['id']
                        if mapped(table, old_id): continue
                        ref_new = mapped('reference', row.get(ref_key)) if ref_key else None
                        if ref_key and row.get(ref_key) and not ref_new: continue
                        candidate = dst.execute(f'SELECT * FROM {table} WHERE id=?', (old_id,)).fetchone()
                        existing_id = old_id if candidate is None else uuid.uuid4().hex
                        data = {k: v for k,v in row.items() if k in target_cols[table]}
                        data['id'] = existing_id
                        if ref_key: data[ref_key] = ref_new
                        if table == 'insight' and data.get('category') is None: data['category'] = 'other'
                        if table == 'activity':
                            # Avoid duplicating default starter tasks from every installation.
                            if not row.get('source_ref_id') and dst.execute('SELECT 1 FROM activity WHERE title=? AND movement=? AND actions=?',
                                               (row.get('title'),row.get('movement'),row.get('actions'))).fetchone():
                                save_map(table, old_id, dst.execute('SELECT id FROM activity WHERE title=? AND movement=? AND actions=?',
                                                      (row.get('title'),row.get('movement'),row.get('actions'))).fetchone()[0])
                                continue
                            data['source_ref_id'] = mapped('reference', row.get('source_ref_id'))
                            if data.get('stage_key') and not dst.execute('SELECT 1 FROM stage WHERE key=?',(data['stage_key'],)).fetchone(): data['stage_key'] = ''
                        # Two older versions often contain the SAME original
                        # database copied into different installation folders.
                        # Preserve an existing matching ID instead of creating
                        # duplicate bookmarks/observations/frames/activities.
                        if candidate and all(candidate[key] == value for key, value in data.items() if key not in {'id','path'}):
                            save_map(table, old_id, candidate['id'])
                            continue
                        if table == 'frame':
                            data['path'] = prepared_frames.get(old_id)
                            if not data['path']:continue
                        _insert_row(dst, table, data)
                        save_map(table, old_id, existing_id)
                        if result_key:result[result_key] += 1
                import_related('bookmark', bookmarks, result_key='bookmarks_added')
                import_related('insight', insights, result_key='observations_added')
                import_related('frame', frames, result_key='frames_added')
                import_related('activity', activities, ref_key=None, result_key='activities_added')
                # Task insight/reference IDs must be translated after both tables.
                for row in tasks:
                    old_id = row['id']
                    if mapped('game_task', old_id): continue
                    ref_new = mapped('reference',row.get('reference_id'))
                    ins_new = mapped('insight',row.get('insight_id'))
                    if row.get('reference_id') and not ref_new:continue
                    if row.get('insight_id') and not ins_new:continue
                    candidate=dst.execute('SELECT * FROM game_task WHERE id=?',(old_id,)).fetchone()
                    new_id = old_id if candidate is None else uuid.uuid4().hex
                    data = {k:v for k,v in row.items() if k in target_cols['game_task']}
                    data.update(id=new_id, reference_id=ref_new, insight_id=ins_new)
                    if candidate and all(candidate[key] == value for key, value in data.items() if key != 'id'):
                        save_map('game_task',old_id,candidate['id'])
                        continue
                    _insert_row(dst, 'game_task', data)
                    save_map('game_task',old_id,new_id)
                    result['tasks_added'] += 1
            committed = True
        # A previously copied duplicate may no longer be needed after a
        # concurrent import or a mapped record. Remove only files created by
        # this recovery attempt, never an existing managed file.
        used = set()
        with store.connect() as check:
            used.update((dest / r[0]).resolve() for r in check.execute('SELECT path FROM reference WHERE path IS NOT NULL'))
            used.update((dest / r[0]).resolve() for r in check.execute('SELECT transcript_path FROM reference WHERE transcript_path IS NOT NULL'))
            used.update((dest / r[0]).resolve() for r in check.execute('SELECT path FROM frame WHERE path IS NOT NULL'))
            for r in check.execute('SELECT id FROM reference'):
                used.add((dest/'thumbs'/(r[0]+'.jpg')).resolve())
        for copied in created_files:
            if copied.resolve() not in used:
                try:copied.unlink(missing_ok=True)
                except OSError:pass
        try:progress(98, 'Recovery verified; database committed and media checksums matched')
        except Exception:pass  # callback errors must not undo committed research
        return result
    except Exception:
        # Never delete files referenced by a successfully committed database.
        if not committed:
            for file in reversed(created_files):
                try:file.unlink(missing_ok=True)
                except OSError:pass
        raise
    finally:
        snapshot.unlink(missing_ok=True)
