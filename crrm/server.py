"""Loopback-only HTTP API and static UI, with no third-party runtime dependencies.

API changes require X-CRRM-Token, chosen at process startup. Media is only
served from validated record IDs, never from arbitrary user-supplied paths.
"""
from __future__ import annotations
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse,parse_qs,unquote
import json, mimetypes, os, re, secrets, shutil, socket, sqlite3, subprocess, threading, traceback, webbrowser, zipfile, uuid, time
from . import VERSION
from .catalog import CATEGORIES, INSIGHT_CATEGORIES, GAME_SYSTEMS
from .export import build_exports, build_ai_review_pack
from .media import MediaLibrary, find_ffmpeg, find_ffprobe, safe_youtube_url, youtube_start_seconds
from .storage import Store
from .youtube import Cancelled
from .download_process import run_download_isolated, load_completed, clear_completed, migrate_legacy_partials
from .captions import parse_webvtt
from .recovery import scan_libraries, recover_library
from .updater import status as update_status, stage_archive, UpdateError, MAX_ARCHIVE, pending_path
from .auto_update import AutoUpdater
from .game_ui import CATEGORIES as GAME_RESEARCH_CATEGORIES, CLASSIFICATIONS as UI_CLASSIFICATIONS, REVIEW_STATES as UI_REVIEW_STATES, TARGET_SYSTEMS as UI_TARGET_SYSTEMS, TROPICO_TAXONOMY

STATIC=Path(__file__).parent/'static'
ID_RE=re.compile(r'^[0-9a-f]{32}$')

class RequestError(ValueError):pass

def must_string(data,key,*,required=False,maxlen=20000):
    val=data.get(key,'')
    if not isinstance(val,str):raise RequestError(f'{key} must be text')
    val=val.strip()
    if required and not val:raise RequestError(f'{key} is required')
    if len(val)>maxlen:raise RequestError(f'{key} exceeds {maxlen} characters')
    return val

def must_int(data,key,default=0,minimum=0,maximum=1000000000):
    try:val=int(data.get(key,default))
    except (TypeError,ValueError):raise RequestError(f'{key} must be a number')
    if not minimum<=val<=maximum:raise RequestError(f'{key} must be between {minimum} and {maximum}')
    return val

def must_id(value):
    if not ID_RE.fullmatch(str(value or '')):raise RequestError('Invalid record ID')
    return value

class ResearchServer(ThreadingHTTPServer):
    daemon_threads=True
    allow_reuse_address=True
    def __init__(self, address, store):
        self.store=store
        self.media=MediaLibrary(store)
        self.token=os.environ.get('CRRM_DESKTOP_UI_TOKEN') or secrets.token_urlsafe(32)
        self.desktop_shutdown_secret=os.environ.get('CRRM_DESKTOP_SHUTDOWN_SECRET','')
        self.pool=ThreadPoolExecutor(max_workers=1,thread_name_prefix='crrm-media')
        self.recovery_pool=ThreadPoolExecutor(max_workers=1,thread_name_prefix='crrm-recovery')
        self.scan_pool=ThreadPoolExecutor(max_workers=1,thread_name_prefix='crrm-discovery')
        self.closing=threading.Event()
        self.scan_lock=threading.Lock()
        self.scan_state={'state':'not-started','message':'Ready to find previous libraries','directories':0,'sources':[]}

        self.download_lock=threading.Lock()
        self.recovery_lock=threading.Lock()
        self.recovery_active=False
        self.ui_lease_lock=threading.Lock()
        self.ui_lease_count=0
        self.ui_lease_last=0.0
        self.ui_lease_closing=False
        self.update_install_requested=False
        self.auto_updater=AutoUpdater(store.root, VERSION, store.backup)
        self.download_cancel={}
        super().__init__(address, ResearchHandler)
        # Record an unclean previous shutdown before resuming old authorized
        # downloads. This is done once for the service, not every time a Store
        # object is opened by an independent tool.
        with self.store.connect(write=True) as db:
            db.execute("UPDATE job SET state='interrupted', progress=0, "
                       "message='Application restarted; video will resume automatically' "
                       "WHERE kind='youtube-download' AND state IN ('queued','processing')")
            db.execute("UPDATE job SET state='interrupted', "
                       "message='Interrupted by previous app shutdown' "
                       "WHERE kind!='youtube-download' AND state IN ('queued','processing')")
        self.resume_pending_downloads()

    def resume_pending_downloads(self):
        """Requeue previously accepted downloads; preserve existing references."""
        stale=self.store.all('job',where="kind='youtube-download' AND state='interrupted'",
                             order='created_at ASC',limit=60)
        for job in stale:
            ref=self.store.one('reference',job['ref_id']) if job.get('ref_id') else None
            if not ref or not ref.get('source_url'):
                self.store.update('job',job['id'],{'state':'failed',
                    'message':'Original YouTube link missing; cannot resume'})
                continue
            if ref.get('path') and self.store.media_exists(ref):
                self.store.update('job',job['id'],{'state':'complete','progress':100,
                    'message':'Downloaded video already exists in the library'})
                continue
            try:
                queued=self.queue_youtube({'source_url':ref['source_url']})
                self.store.update('job',job['id'],{'state':'resumed',
                    'message':'Resumed in download job '+queued['job']['id'][:12]})
            except Exception as exc:
                self.record_error('resume interrupted download',exc)
                self.store.update('job',job['id'],{'state':'interrupted',
                    'message':'Automatic resume unavailable; use Retry download'})

    def server_close(self):
        self.closing.set()
        super().server_close()
        for pool in (self.scan_pool,self.recovery_pool,self.pool):
            pool.shutdown(wait=False,cancel_futures=True)

    def recovery_sources(self):
        # Quick, lock-protected status read. Folder traversal never happens
        # in an HTTP handler; even a huge Downloads tree cannot block the UI.
        with self.scan_lock:
            return {'sources':[dict(x) for x in self.scan_state['sources']],
                    'scan':{k:v for k,v in self.scan_state.items() if k!='sources'},
                    'destination':str(self.store.root)}

    def start_recovery_scan(self):
        with self.scan_lock:
            if self.scan_state['state']=='scanning':
                return self.recovery_sources_unlocked()
            self.scan_state={'state':'scanning','message':'Searching Downloads, Documents and Desktop…',
                             'directories':0,'sources':[]}
        def work():
            def progress(n,found):
                with self.scan_lock:
                    self.scan_state['directories']=n
                    self.scan_state['message']=f'Searched {n:,} folders; found {found} older libraries…'
            try:
                found=scan_libraries(self.store.root, app_dir=Path(__file__).resolve().parents[1],
                                     progress=progress, max_dirs=9000,max_seconds=35,
                                     should_cancel=self.closing.is_set)
                with self.scan_lock:
                    self.scan_state['sources']=found
                    self.scan_state['state']='complete'
                    self.scan_state['message']=f'Found {len(found)} previous libraries.'
            except Exception as exc:
                self.record_error('old library discovery failed',exc)
                with self.scan_lock:
                    self.scan_state['state']='failed'
                    self.scan_state['message']='Library search failed; use the Offline Video Recovery tool.'
        self.scan_pool.submit(work)
        return self.recovery_sources()

    def recovery_sources_unlocked(self):
        return {'sources':[dict(x) for x in self.scan_state['sources']],
                'scan':{k:v for k,v in self.scan_state.items() if k!='sources'},
                'destination':str(self.store.root)}

    def record_error(self,operation,error):
        # Persist bounded diagnostics without recording request bodies, URLs,
        # video titles, auth tokens, or full user paths in the UI.
        try:
            log=self.store.root/'logs'/'service-errors.log'
            log.parent.mkdir(parents=True,exist_ok=True)
            if log.exists() and log.stat().st_size>1024*1024:
                log.replace(log.with_suffix('.previous.log'))
            with log.open('a',encoding='utf-8') as stream:
                stream.write(f'{datetime.now().isoformat()} {operation}: {type(error).__name__}: {str(error)[:300]}\n')
        except OSError:pass

    def queue_recovery(self, source_id):
        snapshot=self.recovery_sources()
        if snapshot['scan']['state']!='complete':
            raise RequestError('The old-library search has not completed. Reopen Recovery after scanning finishes.')
        options = {item['id']: item for item in snapshot['sources']}
        if source_id == 'all':
            choices = list(options.values())
        else:
            choices = [options[source_id]] if source_id in options else []
        if not choices:
            raise RequestError('No previous libraries found. Check the Recovery window for available folders.')
        with self.recovery_lock:
            if self.recovery_active:
                raise RequestError('A library recovery is already running. Check Recovery Activity.')
            self.recovery_active = True
        try:
            job = self.store.insert('job', {'kind':'library-recovery','state':'queued',
                'progress':0,'message':f'Queued {len(choices)} older research libraries for recovery'})
            def run():
                try:
                    totals = {'videos_added':0,'video_files_restored':0,'bookmarks_added':0,
                              'observations_added':0,'tasks_added':0,'missing_video_files':0}
                    problems=[]
                    for index, candidate in enumerate(choices):
                        def progress(value, msg):
                            overall = int((index + max(0,min(100,value))/100)/len(choices)*100)
                            self.store.update('job', job['id'], {'state':'processing',
                                'progress':min(99, overall),
                                'message':f'Library {index+1}/{len(choices)}: '+str(msg)[:400]})
                        try:
                            result = recover_library(self.store, candidate['path'], progress=progress, should_cancel=self.closing.is_set)
                            for key in totals: totals[key] += result[key]
                        except Exception as error:
                            self.record_error('older library import failed',error)
                            problems.append(f'{type(error).__name__}: {str(error)[:90]}')
                    message = (f"Recovered {totals['videos_added']} video records, "
                               f"{totals['video_files_restored']} video files, "
                               f"{totals['bookmarks_added']} bookmarks, "
                               f"{totals['observations_added']} observations and "
                               f"{totals['tasks_added']} tasks. "
                               f"Missing source files: {totals['missing_video_files']}.")
                    if problems:message += f' {len(problems)} source(s) need attention: '+problems[0]
                    self.store.update('job',job['id'],{'state':'failed' if problems else 'complete',
                        'progress':100,'message':message[:450]})
                except Exception as error:
                    self.record_error('video recovery job failed',error)
                    self.store.update('job',job['id'],{'state':'failed','progress':100,
                        'message':('Recovery did not finish: '+str(error))[:450]})
                finally:
                    with self.recovery_lock: self.recovery_active = False
            self.recovery_pool.submit(run)
            return job
        except Exception:
            with self.recovery_lock: self.recovery_active = False
            raise

    def queue_youtube(self, data):
        # A user-initiated request is enough to start a download. Show a brief
        # rights reminder in the UI, but never claim that the user has explicitly
        # confirmed rights when no such confirmation was provided.
        start_seconds = youtube_start_seconds(data.get('source_url', ''))
        result = self.media.youtube_link(data)
        ref = result['reference']
        # Keep the user's original timestamp even though duplicate detection
        # canonicalizes source URLs by video ID. Do not duplicate bookmarks.
        if start_seconds:
            existing = self.store.all('bookmark',where='reference_id=? AND time_ms=?',
                                      args=(ref['id'],start_seconds*1000),limit=1)
            if not existing:
                self.store.insert('bookmark',{'reference_id':ref['id'],
                    'time_ms':start_seconds*1000,'label':'Original YouTube link start',
                    'note':'Timestamp supplied with the original YouTube URL.'})
        if ref.get('path') and self.store.media_exists(ref):
            return {'reference':ref,'already_downloaded':True,'duplicate':True,'job':None}
        # Previous v0.3.x downloads staged .part files under a job ID rather
        # than a video ID. Move only existing, nonconflicting parts to the
        # resumable video staging folder before starting the new worker.
        prior_jobs=self.store.all('job',where="kind='youtube-download' AND ref_id=?",
                                  args=(ref['id'],),order='created_at DESC',limit=80)
        for prior in prior_jobs:
            try:migrate_legacy_partials(self.store,ref,prior['id'])
            except OSError as exc:self.record_error('migrate old video fragment',exc)
        with self.download_lock:
            # One URL is one research reference, regardless of short/watch URL form.
            for job_id, (ref_id, _) in self.download_cancel.items():
                if ref_id == ref['id']:
                    return {'reference':ref,'already_downloaded':False,'duplicate':True,
                            'job':self.store.one('job',job_id)}
            job=self.store.insert('job',{'ref_id':ref['id'],'kind':'youtube-download',
                                       'state':'queued','progress':0,'message':'Queued for permitted YouTube download'})
            cancelled=threading.Event()
            self.download_cancel[job['id']] = (ref['id'], cancelled)
        try:
            self.pool.submit(self._run_youtube,ref,job['id'],cancelled)
        except RuntimeError:
            with self.download_lock:self.download_cancel.pop(job['id'],None)
            self.store.update('job',job['id'],{'state':'interrupted',
                'message':'Download worker unavailable; retry after restarting app'})
            raise
        return {'reference':ref,'job':job,'duplicate':result['duplicate'],'already_downloaded':False}

    def _run_youtube(self, ref, job_id, cancelled):
        S=self.store
        def progress(percent,message):
            if cancelled.is_set():raise Cancelled()
            S.update('job',job_id,{'state':'processing','progress':min(99,max(0,int(percent))),
                                   'message':str(message)[:500]})
        try:
            if cancelled.is_set():raise Cancelled()
            fields=load_completed(S,ref)
            if fields:
                progress(95,'Recovered a fully downloaded video after service restart…')
            else:
                fields=run_download_isolated(S,ref,job_id,cancelled,progress)
            # Preserve source URL, notes, bookmarks and existing game references.
            # A content hash cannot belong to two DB rows; share the managed file
            # without second hash ownership when the same bytes were imported already.
            prior=S.reference_by_sha(fields['sha256'])
            if prior and prior['id'] != ref['id']:
                fields['sha256']=None
            ref=S.update('reference_download',ref['id'],fields)
            clear_completed(S,ref)
            # From this point forward the video has been safely downloaded,
            # hashed, moved, and committed in SQLite. Thumbnails and frame
            # sampling are optional: failure here must NEVER turn a successful
            # download into a misleading failed-download job.
            if cancelled.is_set():
                S.update('job',job_id,{'state':'complete','progress':100,
                    'message':'Video saved locally; additional frame processing skipped'})
                return
            progress(98,'Video saved; preparing optional research frames…')
            try:
                self.media.thumbnail(ref)
                self._sample_evidence_frames(ref,cancelled)
                msg='Video downloaded and prepared for timecoded research review'
            except Exception as processing_error:
                self.record_error('optional video preview processing failed',processing_error)
                msg='Video downloaded successfully; preview frames could not be generated (video is safe)'
            S.update('job',job_id,{'state':'complete','progress':100,'message':msg})
        except Cancelled:
            existing=S.one('reference',ref['id'])
            if existing and not existing.get('path'):
                S.update('reference_system',ref['id'],{'status':'link-only'})
            S.update('job',job_id,{'state':'cancelled','progress':100,'message':'Download stopped; partial files kept for Resume'})
        except Exception as exc:
            self.record_error('isolated YouTube worker failed',exc)
            # yt-dlp can wrap a cancellation raised by our download hook.
            # Report that as cancellation rather than a misleading network failure.
            if cancelled.is_set():
                existing=S.one('reference',ref['id'])
                if existing and not existing.get('path'):
                    S.update('reference_system',ref['id'],{'status':'link-only'})
                S.update('job',job_id,{'state':'cancelled','progress':100,
                        'message':'Download stopped; partial files kept for Resume'})
            else:
                existing=S.one('reference',ref['id'])
                if existing and not existing.get('path'):
                    S.update('reference_system',ref['id'],{'status':'download-failed'})
                S.update('job',job_id,{'state':'failed','progress':100,
                        'message':(('Download paused; retry will resume saved parts. ' + (str(exc) or type(exc).__name__))[:500])})
        finally:
            with self.download_lock:
                self.download_cancel.pop(job_id,None)

    def cancel_youtube(self, job_id):
        with self.download_lock:
            active=self.download_cancel.get(job_id)
            if not active:raise RequestError('Download is no longer active')
            active[1].set()
        return {'ok':True,'message':'Cancellation requested. Partial download files will be kept for resume.'}

    def _sample_evidence_frames(self, ref, cancelled):
        """Extract bounded evenly spaced JPEGs for manual review, not AI inference."""
        ffmpeg=find_ffmpeg()
        if not ffmpeg or not ref.get('duration_ms') or not ref.get('path'):
            return 0
        if self.store.all('frame',where='reference_id=?',args=(ref['id'],),limit=1):
            return 0
        seconds=min(6*3600,ref['duration_ms']/1000)
        if seconds < 2:return 0
        times=sorted(set(round(seconds * x,1) for x in (.10,.25,.40,.55,.70,.85)))
        count=0
        for stamp in times:
            if cancelled.is_set(): raise Cancelled()
            fid=uuid.uuid4().hex
            rel=f'frames/{ref["id"]}/{fid}.jpg'
            target=self.store.safe_path(rel)
            target.parent.mkdir(parents=True,exist_ok=True)
            try:
                cmd=[str(ffmpeg),'-hide_banner','-loglevel','error','-nostdin','-threads','1',
                     '-ss',str(stamp),'-i',str(self.store.safe_path(ref['path'])),
                     '-frames:v','1','-vf','scale=720:-2','-q:v','5','-y',str(target)]
                proc=subprocess.run(cmd,capture_output=True,timeout=25,check=False)
                if proc.returncode==0 and target.exists() and target.stat().st_size>0:
                    self.store.insert('frame',{'id':fid,'reference_id':ref['id'],
                        'time_ms':round(stamp*1000),'path':rel,
                        'note':'Automatic timeline sample — inspect manually; not AI interpreted.'})
                    count+=1
                else:target.unlink(missing_ok=True)
            except (OSError,subprocess.TimeoutExpired):target.unlink(missing_ok=True)
        return count

    def process_video(self, ref):
        job=self.store.insert('job',{'ref_id':ref['id'],'kind':'video-probe-and-poster','state':'queued',
                                     'progress':0,'message':'Waiting for bounded media scan'})
        def process():
            try:
                self.store.update('job',job['id'],{'state':'processing','progress':10,'message':'Reading metadata'})
                info=self.media.probe(ref)
                if info:self.store.update('reference_system',ref['id'],info)
                self.store.update('job',job['id'],{'state':'processing','progress':60,'message':'Creating poster thumbnail'})
                poster=self.media.thumbnail(ref)
                msg='Video metadata and preview ready' if poster else 'Imported. No FFmpeg poster available; browser playback still works.'
                self.store.update('job',job['id'],{'state':'complete','progress':100,'message':msg})
            except Exception as e:
                self.store.update('job',job['id'],{'state':'failed','progress':100,'message':str(e)[:260]})
        self.pool.submit(process)
        return job

    def process_photo(self, ref):
        """Queue one low-resource thumbnail job for a newly imported photograph."""
        job = self.store.insert('job', {'ref_id':ref['id'], 'kind':'photo-thumbnail',
                     'state':'queued', 'progress':0, 'message':'Waiting for preview generation'})
        def process():
            try:
                self.store.update('job', job['id'], {'state':'processing','progress':25,
                                                     'message':'Preparing a local photo preview'})
                ok = self.media.photo_thumbnail(ref)
                message = 'Photo preview created; original unchanged' if ok else 'Original saved. Preview not available from current FFmpeg build.'
                self.store.update('job', job['id'], {'state':'complete','progress':100,'message':message})
            except Exception as exc:
                self.store.update('job', job['id'], {'state':'failed','progress':100,'message':str(exc)[:240]})
        self.pool.submit(process)
        return job

class ResearchHandler(BaseHTTPRequestHandler):
    server_version='CRRM/'+VERSION
    protocol_version='HTTP/1.1'

    def log_message(self,fmt,*args):
        # Avoid printing tokens and imported filenames in logs.
        if os.environ.get('CRRM_VERBOSE')=='1':super().log_message(fmt,*args)

    def _answer(self, data, status=200, mime='application/json; charset=utf-8', headers=None):
        if isinstance(data,(dict,list)): data=json.dumps(data,ensure_ascii=False).encode('utf-8')
        elif isinstance(data,str):data=data.encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type',mime)
        self.send_header('Content-Length',str(len(data)))
        self.send_header('Cache-Control','no-store' if mime.startswith('application/json') else 'private, max-age=3600')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('X-Frame-Options','DENY')
        self.send_header('Referrer-Policy','no-referrer')
        if headers:
            for k,v in headers.items():self.send_header(k,str(v))
        self.end_headers()
        try:self.wfile.write(data)
        except (BrokenPipeError,ConnectionResetError):pass

    def _error(self,status,message):self._answer({'error':str(message)},status)

    def _check_host(self):
        host=self.headers.get('Host','')
        # Disallow DNS rebinding. Port is chosen locally by the app.
        allowed={f'127.0.0.1:{self.server.server_port}',f'localhost:{self.server.server_port}',
                 f'[::1]:{self.server.server_port}'}
        if host not in allowed:raise RequestError('Only a local application host is allowed')

    def _check_change(self):
        if self.headers.get('X-CRRM-Token','')!=self.server.token:
            raise RequestError('Invalid application session token; reopen the app')
        origin=self.headers.get('Origin')
        if origin:
            u=urlparse(origin)
            if u.scheme!='http' or u.netloc not in {f'127.0.0.1:{self.server.server_port}', f'localhost:{self.server.server_port}'}:
                raise RequestError('External origins cannot change the research library')

    def _json_body(self,max_bytes=2*1024*1024):
        size=self.headers.get('Content-Length','')
        if not size.isdigit() or int(size)>max_bytes:raise RequestError('Invalid or oversized JSON request')
        try:
            result=json.loads(self.rfile.read(int(size)).decode('utf-8'))
        except (ValueError,UnicodeError):raise RequestError('Invalid JSON')
        if not isinstance(result,dict):raise RequestError('Expected a JSON object')
        return result

    def _dispatch(self,kind):
        try:
            self._check_host()
            # Only the native Windows supervisor knows this one-process secret.
            # Kept out of the web page and independent from the UI's session token.
            if kind=='POST' and urlparse(self.path).path=='/_desktop/close':
                secret=self.server.desktop_shutdown_secret
                supplied=self.headers.get('X-CRRM-Desktop-Secret','')
                if not secret or not secrets.compare_digest(secret,supplied):
                    return self._error(403,'Desktop supervisor authentication required')
                if self.client_address[0] not in {'127.0.0.1','::1'}:
                    return self._error(403,'Desktop supervisor is loopback-only')
                self.server.closing.set()
                with self.server.download_lock:
                    for _, cancelled in self.server.download_cancel.values():
                        cancelled.set()
                self._answer({'ok':True,'message':'Local desktop backend is closing'})
                threading.Thread(target=self.server.shutdown,daemon=True).start()
                return

            if kind!='GET':self._check_change()
            if kind=='GET':self.get_request()
            elif kind=='POST':self.post_request()
            elif kind=='PATCH':self.patch_request()
            else:raise RequestError('Unsupported request method')
        except (RequestError,ValueError,sqlite3.IntegrityError,UpdateError) as e:self._error(400,e)
        except FileNotFoundError:self._error(404,'File is missing from the managed library')
        except PermissionError:self._error(403,'The application cannot access that file')
        except Exception as e:
            self.server.record_error('HTTP '+kind+' '+urlparse(self.path).path,e)
            if os.environ.get('CRRM_VERBOSE')=='1':traceback.print_exc()
            self._error(500,'Operation failed: '+str(e)[:240])

    def do_GET(self):self._dispatch('GET')
    def do_POST(self):self._dispatch('POST')
    def do_PATCH(self):self._dispatch('PATCH')

    def get_request(self):
        u=urlparse(self.path);path=u.path;q=parse_qs(u.query)
        S=self.server.store
        if path=='/':
            html=(STATIC/'index.html').read_text(encoding='utf-8').replace('__APP_SESSION_TOKEN__',self.server.token).replace('__APP_VERSION__',VERSION)
            return self._answer(html,mime='text/html; charset=utf-8',headers={
                'Content-Security-Policy':"default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; media-src 'self' blob:; frame-src https://www.youtube-nocookie.com; connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'"})
        if path in {'/app.css','/dark.css','/app.js'}:
            file=STATIC/path[1:]
            return self._answer(file.read_bytes(),mime='text/css; charset=utf-8' if path.endswith('css') else 'text/javascript; charset=utf-8')
        if path=='/favicon.svg':return self._answer((STATIC/'favicon.svg').read_bytes(),mime='image/svg+xml')
        if path=='/app-icon.png':return self._answer((STATIC/'app-icon.png').read_bytes(),mime='image/png')
        if path=='/api/update/status':
            result=update_status(S.root,VERSION,bool(self.server.desktop_shutdown_secret))
            result['automatic']=self.server.auto_updater.snapshot()
            report=S.root/'updates'/'latest-result.json'
            if report.is_file():
                try:result['last_result']=json.loads(report.read_text(encoding='utf-8'))
                except (ValueError,OSError):pass
            return self._answer(result)
        if path=='/api/desktop/lease':
            # Loopback-only lease metadata, never exposes the session token or
            # the browser profile. Used by the desktop supervisor to avoid
            # mistaking a detached Edge process for a closed user window.
            with self.server.ui_lease_lock:
                count=self.server.ui_lease_count
                last=self.server.ui_lease_last
                closing=self.server.ui_lease_closing
            active=S.all('job',limit=150,order='created_at DESC')
            downloads_active=any(j.get('kind')=='youtube-download' and j.get('state') in ('queued','processing') for j in active)
            return self._answer({'seen':count>0,'count':count,
                'idle_ms':int(max(0,time.monotonic()-last)*1000) if last else None,
                'closing':closing,'install_requested':self.server.update_install_requested,
                'downloads_active':downloads_active})
        if path=='/api/health':return self._answer({'ok':True,'video_only_ui':True,'downloader':'yt-dlp (installed on first permitted download)','version':VERSION,'data_dir':str(S.root),'ffmpeg':bool(find_ffmpeg()),'ffprobe':bool(find_ffprobe()),'api':'local','export_schema_version':'1.0.0'})
        if path=='/api/game-research/taxonomy':
            return self._answer({'categories':GAME_RESEARCH_CATEGORIES,'classifications':UI_CLASSIFICATIONS,
                                 'review_statuses':UI_REVIEW_STATES,'target_systems':UI_TARGET_SYSTEMS,
                                 'tropico_study_areas':TROPICO_TAXONOMY})
        if path=='/api/game-research/references':
            return self._answer(S.game_research.video_index(game=q.get('game',[''])[0][:120],
                category=q.get('category',[''])[0][:100],feature=q.get('feature',[''])[0][:180],
                status=q.get('status',[''])[0][:40],query=q.get('q',[''])[0][:160]))
        if path=='/api/game-research/observations':
            return self._answer(S.game_research.observations(q.get('reference_id',[None])[0]))
        if path=='/api/game-research/proposals':
            return self._answer(S.game_research.proposals(q.get('reference_id',[None])[0]))
        if path=='/api/game-research/frames':return self._answer(S.game_research.frames())
        if path=='/api/game-research/comparisons':return self._answer(S.game_research.comparisons())
        if path.startswith('/api/game-research/profile/'):
            return self._answer(S.game_research.profile(must_id(path.rsplit('/',1)[-1])))
        if path=='/api/dashboard':return self._answer(S.dashboard())
        if path=='/api/recovery/sources':return self._answer(self.server.recovery_sources())
        if path=='/api/stages':return self._answer(S.all('stage',order='sort_order ASC',limit=200))
        if path=='/api/references':
            return self._answer(S.references(category=q.get('category',[''])[0][:20],query=q.get('q',[''])[0][:160],
                stage=q.get('stage',[''])[0][:60],archived=q.get('archived',['0'])[0]=='1',limit=1000))
        if path=='/api/activities':return self._answer(S.all('activity',order='created_at DESC',limit=1000))
        if path=='/api/insights':return self._answer(S.all('insight',order='created_at DESC',limit=1000))
        if path=='/api/tasks':return self._answer(S.all('game_task',order='created_at DESC',limit=1000))
        if path=='/api/jobs':return self._answer(S.all('job',order='created_at DESC',limit=150))
        if path.startswith('/api/references/') and path.endswith('/transcript'):
            rid=must_id(path.split('/')[3]);ref=S.one('reference',rid)
            if not ref:return self._error(404,'Reference not found')
            rel=ref.get('transcript_path')
            if not rel:return self._answer({'segments':[],'available':False,'notice':'No English captions supplied by video source'})
            file=S.safe_path(rel)
            if not file.is_file():return self._error(404,'Caption file missing from library')
            if file.stat().st_size>4*1024**2:raise RequestError('Caption file exceeds size limit')
            return self._answer({'segments':parse_webvtt(file.read_text(encoding='utf-8-sig',errors='replace')),
                                 'available':True,'notice':'YouTube captions may be inaccurate; verify against footage'})
        if path.startswith('/api/references/'):
            rid=must_id(path.rsplit('/',1)[-1]);result=S.detail(rid)
            return self._answer(result) if result else self._error(404,'Reference not found')
        if path.startswith('/media/'):
            rid=must_id(path.rsplit('/',1)[-1]);ref=S.one('reference',rid)
            if not ref or not ref.get('path'):return self._error(404,'No local media for this reference')
            return self._stream(S.safe_path(ref['path']),self.server.media.mime(ref))
        if path.startswith('/thumbnail/'):
            rid=must_id(path.rsplit('/',1)[-1]);ref=S.one('reference',rid)
            if not ref:return self._error(404,'Unknown reference')
            thumb=S.root/'thumbs'/(rid+'.jpg')
            if thumb.is_file():return self._stream(thumb,'image/jpeg')
            if ref['media_type']=='photo' and S.media_exists(ref):return self._stream(S.safe_path(ref['path']),self.server.media.mime(ref))
            return self._answer((STATIC/'video-placeholder.svg').read_bytes(),mime='image/svg+xml')
        if path.startswith('/frame/'):
            fid=must_id(path.rsplit('/',1)[-1]);fr=S.one('frame',fid)
            if not fr:return self._error(404,'Snapshot not found')
            return self._stream(S.safe_path(fr['path']),'image/jpeg')
        if path=='/download':
            kind=q.get('kind',['export'])[0];name=q.get('name',[''])[0]
            if not re.fullmatch(r'[A-Za-z0-9_.-]{1,160}',name):raise RequestError('Invalid download file')
            if kind=='backup' and name.startswith('research-') and name.endswith('.sqlite3'):
                file=S.root/'backups'/name
            elif kind=='export' and name.startswith('research-export-') and name.endswith('.zip'):
                file=S.root/'exports'/name
            elif kind=='gameui' and name.startswith('game-ui-handoff-') and name.endswith('.zip'):
                file=S.root/'exports'/name
            elif kind=='reviewpack' and name.startswith('video-review-') and name.endswith('.zip'):
                file=S.root/'exports'/name
            else:raise RequestError('Invalid download selection')
            return self._stream(file,'application/zip' if kind in {'export','gameui','reviewpack'} else 'application/vnd.sqlite3',download_as=name)
        return self._error(404,'Endpoint not found')

    def _stream(self,path,mime,download_as=None):
        if not path.is_file():raise FileNotFoundError(path)
        size=path.stat().st_size
        start=0;end=size-1;status=200
        range_header=self.headers.get('Range','')
        if range_header:
            m=re.fullmatch(r'bytes=(\d+)-(\d*)',range_header)
            if not m:return self._answer(b'',416,'text/plain')
            start=int(m.group(1));end=min(size-1,int(m.group(2)) if m.group(2) else size-1)
            if start>=size or end<start:return self._answer(b'',416,'text/plain')
            status=206
        self.send_response(status)
        self.send_header('Content-Type',mime)
        self.send_header('Content-Length',str(end-start+1))
        self.send_header('Accept-Ranges','bytes')
        self.send_header('Cache-Control','private, max-age=3600')
        self.send_header('X-Content-Type-Options','nosniff')
        if status==206:self.send_header('Content-Range',f'bytes {start}-{end}/{size}')
        if download_as:self.send_header('Content-Disposition',f'attachment; filename="{download_as}"')
        self.end_headers()
        try:
            with path.open('rb') as f:
                f.seek(start);left=end-start+1
                while left:
                    b=f.read(min(1024*1024,left))
                    if not b:break
                    self.wfile.write(b);left-=len(b)
        except (ConnectionResetError,BrokenPipeError):pass

    def post_request(self):
        S=self.server.store;M=self.server.media
        u=urlparse(self.path);path=u.path
        if path in {'/api/desktop/heartbeat','/api/desktop/closing'}:
            # The existing X-CRRM-Token check applies to both commands.
            # No external process may spoof the UI lease. Heartbeats are
            # independent from download workers, page rendering, and yt-dlp.
            with self.server.ui_lease_lock:
                if path.endswith('/heartbeat'):
                    self.server.ui_lease_count+=1
                    self.server.ui_lease_last=time.monotonic()
                    self.server.ui_lease_closing=False
                else:
                    self.server.ui_lease_closing=True
            return self._answer({'ok':True})
        if path=='/api/update/start':
            if not self.server.desktop_shutdown_secret:
                raise RequestError('Automatic installation requires the Windows desktop EXE')
            return self._answer(self.server.auto_updater.start(),202)
        if path=='/api/update/install':
            if not self.server.desktop_shutdown_secret:
                raise RequestError('Automatic installation requires the Windows desktop EXE')
            if not pending_path(S.root).exists():
                raise RequestError('No verified update is ready to install')
            self.server.update_install_requested=True
            return self._answer({'ok':True,'message':'Installing automatically when active downloads finish',
                                 'waiting_for_downloads':True})
        if path=='/api/update/upload':
            if not self.server.desktop_shutdown_secret:
                raise RequestError('In-app installation requires the Windows desktop EXE, not the Python batch launcher')
            if self.headers.get('Content-Type','').split(';',1)[0] not in {'application/zip','application/octet-stream'}:
                raise RequestError('Select an official CRRM update ZIP file')
            length=self.headers.get('Content-Length','')
            if not length.isdigit() or not 0<int(length)<=MAX_ARCHIVE:
                raise RequestError('The update ZIP is empty or larger than 512 MB')
            # Back up SQLite first; the video media and notes remain in their original library.
            backup=S.backup()
            result=stage_archive(self.rfile,int(length),S.root,VERSION)
            result['sqlite_backup']=backup.name
            return self._answer(result,201)
        if path=='/api/update/cancel':
            pending_path(S.root).unlink(missing_ok=True)
            self.server.update_install_requested=False
            return self._answer({'ok':True,'message':'Scheduled update cancelled; existing research untouched'})
        if path=='/api/upload':
            header=self.headers.get('X-CRRM-Metadata','')
            if len(header)>12000:raise RequestError('Import metadata is too long')
            try:metadata=json.loads(unquote(header))
            except ValueError:raise RequestError('Invalid import metadata')
            if not isinstance(metadata,dict):raise RequestError('Invalid import metadata object')
            name=must_string(metadata,'name',required=True,maxlen=240)
            category=must_string(metadata,'category',required=True,maxlen=30)
            size=self.headers.get('Content-Length','')
            if not size.isdigit():raise RequestError('Upload requires a known file length')
            result=M.ingest(self.rfile,int(size),name,category=category,metadata=metadata)
            ref=result['reference']
            if ref['media_type']=='video' and not result['duplicate'] and (metadata.get('source_game') or metadata.get('research_categories')):
                S.game_research.save_profile(ref['id'],{'source_game':metadata.get('source_game',''),
                    'feature':metadata.get('feature',''), 'categories':metadata.get('research_categories',[]), 'status':'pending'})
            if not result['duplicate']:
                if ref['media_type']=='video':self.server.process_video(ref)
                elif find_ffmpeg():self.server.process_photo(ref)
            return self._answer(result,201 if not result['duplicate'] else 200)
        if path.startswith('/api/references/') and path.endswith('/snapshot'):
            rid=must_id(path.split('/')[3])
            ms=parse_qs(u.query).get('time_ms',['0'])[0]
            size=self.headers.get('Content-Length','')
            if not size.isdigit():raise RequestError('Invalid snapshot size')
            result=M.append_frame(rid,self.rfile,int(size),int(ms))
            return self._answer(result,201)
        data=self._json_body()
        if path.startswith('/api/game-research/profile/'):
            rid=must_id(path.rsplit('/',1)[-1]);return self._answer(S.game_research.save_profile(rid,data))
        if path=='/api/game-research/observations':
            return self._answer(S.game_research.save_observation(data),201)
        if path=='/api/game-research/proposals':
            return self._answer(S.game_research.save_proposal(data),201)
        if path=='/api/game-research/comparisons':
            return self._answer(S.game_research.save_comparison(data),201)
        if path=='/api/game-research/export':
            target=S.game_research.export_handoff(include_screenshots=data.get('include_screenshots') is True)
            return self._answer({'name':target.name,'bytes':target.stat().st_size,
                                 'download':'/download?kind=gameui&name='+target.name})
        if path.startswith('/api/game-research/proposals/') and path.endswith('/create-task'):
            pid=must_id(path.split('/')[4])
            return self._answer(S.game_research.approve_task(pid),201)
        if path=='/api/recovery/scan':
            return self._answer(self.server.start_recovery_scan(),202)
        if path=='/api/recovery/import':
            source_id=must_string(data,'source_id',required=True,maxlen=64)
            return self._answer({'job':self.server.queue_recovery(source_id)},202)
        if path=='/api/youtube':
            result=M.youtube_link(data)
            return self._answer(result,201 if not result['duplicate'] else 200)
        if path=='/api/youtube/download':
            must_string(data,'source_url',required=True,maxlen=2000)
            result=self.server.queue_youtube(data)
            return self._answer(result,202)
        if path.startswith('/api/jobs/') and path.endswith('/cancel'):
            job_id=must_id(path.split('/')[3])
            return self._answer(self.server.cancel_youtube(job_id))
        if path=='/api/bookmarks':
            rid=must_id(data.get('reference_id'))
            if not S.one('reference',rid):raise RequestError('Reference not found')
            payload={'reference_id':rid,'time_ms':must_int(data,'time_ms',0,0,864000000),
                     'label':must_string(data,'label',required=True,maxlen=160),'note':must_string(data,'note')}
            return self._answer(S.insert('bookmark',payload),201)
        if path=='/api/insights':
            rid=must_id(data.get('reference_id'))
            if not S.one('reference',rid):raise RequestError('Reference not found')
            cat=must_string(data,'category',required=True,maxlen=40)
            if cat not in INSIGHT_CATEGORIES:raise RequestError('Invalid observation category')
            confidence=data.get('confidence','observed')
            if confidence not in {'observed','inferred','uncertain'}:raise RequestError('Invalid evidence confidence')
            payload={'reference_id':rid,'category':cat,
                     'time_ms':must_int(data,'time_ms',0,0,864000000),
                     'observation':must_string(data,'observation',required=True),
                     'game_impact':must_string(data,'game_impact'),
                     'proposed_action':must_string(data,'proposed_action'),
                     'confidence':confidence,'status':'unreviewed'}
            return self._answer(S.insert('insight',payload),201)
        if path=='/api/tasks':
            ref=data.get('reference_id') or None; insight=data.get('insight_id') or None
            if ref:must_id(ref)
            if insight:must_id(insight)
            system=data.get('system','Construction')
            if system not in GAME_SYSTEMS:raise RequestError('Unknown game system')
            payload={'title':must_string(data,'title',required=True,maxlen=220),
                     'details':must_string(data,'details'),'system':system,
                     'status':'backlog','priority':must_int(data,'priority',3,1,5),
                     'acceptance':must_string(data,'acceptance'),
                     'reference_id':ref,'insight_id':insight}
            return self._answer(S.insert('game_task',payload),201)
        if path=='/api/activities':
            fields=['title','stage_key','worker_role','actions','tools','movement','teamwork','safety','animation_notes','audio']
            payload={k:must_string(data,k,maxlen=20000 if k not in {'title','stage_key'} else 250,required=k=='title') for k in fields}
            if payload['stage_key'] and not S.one('stage',payload['stage_key']):raise RequestError('Unknown stage')
            source_id=data.get('source_ref_id') or None
            if source_id:must_id(source_id)
            payload['source_ref_id']=source_id
            return self._answer(S.insert('activity',payload),201)
        if path.startswith('/api/references/') and path.endswith('/review-pack'):
            rid=must_id(path.split('/')[3]);out=build_ai_review_pack(S,rid)
            return self._answer({'name':out.name,'bytes':out.stat().st_size,
                                 'download':'/download?kind=reviewpack&name='+out.name})
        if path=='/api/backup':
            path=S.backup()
            return self._answer({'name':path.name,'bytes':path.stat().st_size,'download':'/download?kind=backup&name='+path.name})
        if path=='/api/export':
            directory=build_exports(S)
            target=S.root/'exports'/('research-export-'+datetime.now().strftime('%Y%m%d-%H%M%S-%f')+'.zip')
            with zipfile.ZipFile(target,'w',compression=zipfile.ZIP_DEFLATED) as z:
                for file in sorted(directory.iterdir()):z.write(file,file.name)
            return self._answer({'name':target.name,'bytes':target.stat().st_size,'download':'/download?kind=export&name='+target.name})
        if path.startswith('/api/references/') and path.endswith('/open'):
            rid=must_id(path.split('/')[3]);ref=S.one('reference',rid)
            if not ref or not S.media_exists(ref):raise RequestError('This reference has no local playable file')
            if os.name!='nt':raise RequestError('Open in local player is supported on Windows')
            os.startfile(str(S.safe_path(ref['path'])))  # Windows-only
            return self._answer({'ok':True})
        if path.startswith('/api/references/') and path.endswith('/rescan'):
            rid=must_id(path.split('/')[3]);ref=S.one('reference',rid)
            if not ref or ref['media_type']!='video' or not S.media_exists(ref):raise RequestError('Local video not found')
            return self._answer(self.server.process_video(ref),201)
        return self._error(404,'Endpoint not found')

    def patch_request(self):
        u=urlparse(self.path);path=u.path
        data=self._json_body()
        if path.startswith('/api/game-research/observations/'):
            return self._answer(self.server.store.game_research.save_observation(data,must_id(path.rsplit('/',1)[-1])))
        if path.startswith('/api/game-research/proposals/'):
            return self._answer(self.server.store.game_research.save_proposal(data,must_id(path.rsplit('/',1)[-1])))
        table=None
        for prefix,name in (('/api/references/','reference'),('/api/insights/','insight'),('/api/tasks/','game_task'),('/api/activities/','activity'),('/api/frames/','frame'),('/api/stages/','stage')):
            if path.startswith(prefix):
                table=name
                rid=path[len(prefix):]
                if name=='stage':
                    if not re.fullmatch(r'[a-z0-9_]{2,40}',rid):raise RequestError('Invalid stage key')
                else:rid=must_id(rid)
                break
        if not table:return self._error(404,'Endpoint not found')
        S=self.server.store
        if not S.one(table,rid):return self._error(404,'Record not found')
        allowed={
            'reference':{'title','notes','tags','priority','stage_key','source_url','attribution','rights','archived'},
            'insight':{'status','observation','game_impact','proposed_action','confidence'},
            'game_task':{'status','priority','title','details','acceptance','system'},
            'activity':{'title','stage_key','worker_role','actions','tools','movement','teamwork','safety','animation_notes','audio','source_ref_id'},
            'frame':{'note'},
            'stage':{'title','description','crew','equipment','materials','quality','safety','weather','audio','duration_note'}}
        clean={k:v for k,v in data.items() if k in allowed[table]}
        if table=='reference':
            if 'stage_key' in clean and clean['stage_key'] and not S.one('stage',clean['stage_key']):raise RequestError('Unknown stage')
            if clean.get('stage_key')=='':clean['stage_key']=None
            if 'tags' in clean and (not isinstance(clean['tags'],list) or len(clean['tags'])>30):raise RequestError('Tags must be a list of up to 30 labels')
            if 'priority' in clean:clean['priority']=must_int(clean,'priority',3,1,5)
            if 'archived' in clean:clean['archived']=int(bool(clean['archived']))
        if table=='insight':
            if clean.get('status') and clean['status'] not in {'unreviewed','reviewed','actioned'}:raise RequestError('Invalid review state')
            if clean.get('confidence') and clean['confidence'] not in {'observed','inferred','uncertain'}:raise RequestError('Invalid evidence confidence')
        if table=='game_task':
            if clean.get('status') and clean['status'] not in {'backlog','in-progress','blocked','done','archived'}:raise RequestError('Invalid task status')
            if clean.get('system') and clean['system'] not in GAME_SYSTEMS:raise RequestError('Invalid game system')
            if 'priority' in clean:clean['priority']=must_int(clean,'priority',3,1,5)
        if 'title' in clean and (not isinstance(clean['title'],str) or not clean['title'].strip()):raise RequestError('Title cannot be blank')
        for k,v in clean.items():
            if isinstance(v,str) and len(v)>20000:raise RequestError(f'{k} is too long')
        return self._answer(S.update(table,rid,clean,key='key' if table=='stage' else 'id'))


def serve(data_dir,host='127.0.0.1',port=0):
    if host not in {'127.0.0.1','localhost'}:raise ValueError('Remote network binding is disabled in this release')
    store=Store(data_dir)
    return ResearchServer((host,int(port)),store)
