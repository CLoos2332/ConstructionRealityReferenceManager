"""User-initiated, permission-gated YouTube video acquisition.

No youtube access happens at application startup. yt-dlp and a portable ffmpeg
binary can be installed into the managed Research Library on first download.
The caller supplies a persistent job record and a cancellation event. Nothing
is downloaded into, or reads from, the game project.
"""
from __future__ import annotations

from pathlib import Path
import hashlib
import json
import io
import platform
import urllib.request
import zipfile
import importlib
import os
import shutil
import subprocess
import sys
import time

from .media import find_ffmpeg, video_id

MAX_DOWNLOAD_BYTES = 4 * 1024 ** 3
MIN_FREE_BYTES = 350 * 1024 ** 2


class Cancelled(Exception):
    """User cancelled processing."""


def _load_module(name, tools_folder):
    # The source distribution keeps optional packages beside the user's data.
    # Native bundles can instead include them at packaging time.
    package_folder = str(tools_folder)
    if package_folder not in sys.path:
        sys.path.insert(0, package_folder)
    importlib.invalidate_caches()
    return importlib.import_module(name)


def ensure_downloader(store, progress):
    tools = store.root / 'tools' / 'python'
    try:
        module=_load_module('yt_dlp', tools)
        _load_module('yt_dlp_ejs', tools)
        return module
    except ImportError:
        pass
    if getattr(sys, 'frozen', False):
        raise RuntimeError('The bundled downloader is missing from this EXE. Please use the source release or rebuild with yt-dlp.')
    progress(1, 'Installing download tools once into Research Library (internet required)…')
    tools.mkdir(parents=True, exist_ok=True)
    cmd = [sys.executable, '-m', 'pip', 'install', '--disable-pip-version-check',
           '--no-input', '--no-warn-script-location', '--target', str(tools),
           'yt-dlp[default]', 'imageio-ffmpeg']
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=240, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError('Could not install the download tools. Check internet access and Python pip. '+str(exc)) from exc
    if result.returncode:
        tail = (result.stderr or result.stdout or 'Unknown pip error')[-750:]
        raise RuntimeError('Download engine setup failed. Check internet/Python pip. '+tail)
    module=_load_module('yt_dlp', tools)
    _load_module('yt_dlp_ejs', tools)
    return module


def ensure_js_runtime(store, progress):
    """Prefer installed Deno/Node, otherwise provision verified official Deno on Windows.

    The official GitHub release API supplies a SHA-256 digest of the archive;
    fail closed if a checksum is not published. No system-wide installation.
    """
    existing=shutil.which('deno')
    if existing:return 'deno', existing
    bundled=store.root/'tools'/'deno'/'deno.exe'
    if os.name=='nt' and bundled.exists():return 'deno', str(bundled)
    existing=shutil.which('node')
    if existing:return 'node', existing
    if os.name!='nt':
        raise RuntimeError('Install Deno or Node.js before downloading YouTube videos. See https://docs.deno.com/runtime/getting_started/installation/')
    if platform.machine().lower() in {'arm64', 'aarch64'}:
        artifact='deno-aarch64-pc-windows-msvc.zip'
    else:
        artifact='deno-x86_64-pc-windows-msvc.zip'
    progress(2, 'Installing signed-source JavaScript runtime from official Deno GitHub release (one time)…')
    api='https://api.github.com/repos/denoland/deno/releases/latest'
    headers={'User-Agent':'ConstructionRealityReferenceManager/0.3.0',
             'Accept':'application/vnd.github+json'}
    try:
        with urllib.request.urlopen(urllib.request.Request(api,headers=headers),timeout=25) as response:
            release=json.load(io.TextIOWrapper(response,encoding='utf-8'))
        asset=next((a for a in release['assets'] if a['name']==artifact),None)
        if not asset:raise ValueError('Official Deno Windows download not found')
        digest=str(asset.get('digest') or '')
        if not digest.startswith('sha256:') or len(digest)!=71:
            raise ValueError('GitHub did not provide a verified SHA-256 archive checksum')
        url=str(asset.get('browser_download_url') or '')
        if not url.startswith('https://github.com/denoland/deno/releases/download/'):
            raise ValueError('Unexpected Deno download origin')
        size=int(asset.get('size') or 0)
        if size<1024 or size>130*1024**2:
            raise ValueError('Unexpected Deno archive size')
        req=urllib.request.Request(url,headers={'User-Agent':headers['User-Agent']})
        import tempfile
        with tempfile.TemporaryFile() as data:
            digest_actual=hashlib.sha256();received=0
            with urllib.request.urlopen(req,timeout=60) as remote:
                while chunk:=remote.read(2*1024*1024):
                    received+=len(chunk)
                    if received>130*1024**2:raise ValueError('Deno archive exceeded size limit')
                    digest_actual.update(chunk);data.write(chunk)
            if digest_actual.hexdigest()!=digest.split(':',1)[1]:
                raise ValueError('Deno archive checksum mismatch')
            data.seek(0)
            with zipfile.ZipFile(data) as z:
                member=next((info for info in z.infolist() if info.filename=='deno.exe'),None)
                if not member or member.file_size>180*1024**2:
                    raise ValueError('Official Deno archive missing executable')
                bundled.parent.mkdir(parents=True,exist_ok=True)
                pending=bundled.with_suffix('.pending.exe')
                try:
                    with z.open(member) as source,pending.open('wb') as out:
                        shutil.copyfileobj(source,out,1024*1024)
                    os.replace(pending,bundled)
                finally:pending.unlink(missing_ok=True)
        valid=subprocess.run([str(bundled),'--version'],capture_output=True,
                             timeout=15,check=False)
        if valid.returncode:raise RuntimeError('Downloaded Deno runtime failed validation')
        return 'deno',str(bundled)
    except Exception as exc:
        raise RuntimeError('Unable to install Deno automatically; install it manually from https://docs.deno.com/runtime/getting_started/installation/ and retry. Details: '+str(exc)[:270]) from exc


def ensure_video(meta):
    if not meta or not isinstance(meta, dict):
        raise RuntimeError('YouTube returned no video metadata')
    if meta.get('_type') in {'playlist', 'multi_video'} or meta.get('entries'):
        raise RuntimeError('Only individual YouTube videos are supported, not playlists')
    if meta.get('is_live') or meta.get('live_status') in {'is_live', 'is_upcoming'}:
        raise RuntimeError('Live streams and upcoming broadcasts are not supported')
    seconds = meta.get('duration')
    if seconds is not None and float(seconds) > 6 * 3600:
        raise RuntimeError('Video exceeds the 6-hour research limit')
    return meta


def download_video(store, ref, job_id, cancel, progress, *, engine=None):
    """Download a single authorized video; return managed-file reference fields.

    A failed download leaves the existing link and its notes intact. A temporary
    directory is always removed, and only validated completed files are promoted.
    The `engine` dependency allows entirely offline tests without contacting YouTube.
    """
    vid = video_id(ref.get('source_url', ''))
    if not vid:
        raise ValueError('Only validated YouTube video links are permitted')
    if cancel.is_set():
        raise Cancelled()
    if shutil.disk_usage(store.root).free < MIN_FREE_BYTES:
        raise RuntimeError('Insufficient free space. Keep at least 350 MB available for downloads.')
    module = None if engine is not None else ensure_downloader(store, progress)
    runtime = None if engine is not None else ensure_js_runtime(store, progress)
    if cancel.is_set():
        raise Cancelled()
    youtube_dl = engine or module.YoutubeDL
    # Reuse the same staging folder for every retry of this video. yt-dlp's
    # .part/.ytdl files can then resume rather than throwing away hours of data.
    # Jobs are serialized in the backend, so only one worker owns this folder.
    temp_dir = store.root / 'incoming' / ('yt-' + vid)
    temp_dir.mkdir(parents=True, exist_ok=True)
    last_report = [0.0]
    successful = False
    try:
        ffmpeg = find_ffmpeg()
        progress(5, 'Connecting to YouTube and reading video metadata…')

        def hook(data):
            if cancel.is_set():
                raise Cancelled()
            if data.get('status') == 'downloading':
                current = int(data.get('downloaded_bytes') or 0)
                if current > MAX_DOWNLOAD_BYTES:
                    raise RuntimeError('Video exceeded the 4 GiB per-video download limit')
                if shutil.disk_usage(store.root).free < 128*1024**2:
                    raise RuntimeError('Download stopped: under 128 MB free disk space remains')
                total = int(data.get('total_bytes') or data.get('total_bytes_estimate') or 0)
                now = time.monotonic()
                if now - last_report[0] >= .7:
                    pct = min(88, 8 + round(78 * current / total)) if total else 25
                    label = f'Downloading video: {current / 1048576:.1f} MB'
                    if total: label += f' of {total / 1048576:.1f} MB'
                    progress(pct, label)
                    last_report[0] = now
            elif data.get('status') == 'finished':
                progress(90, 'Download finished; finalizing media file…')

        options = {
            'format': 'bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/b' if ffmpeg else 'b[ext=mp4]/b',
            'outtmpl': str(temp_dir / 'video.%(ext)s'),
            'noplaylist': True,
            'nooverwrites': True,
            'restrictfilenames': True,
            'quiet': True,
            'no_warnings': True,
            'ignoreerrors': False,
            'max_filesize': MAX_DOWNLOAD_BYTES,
            'retries': 3,
            'fragment_retries': 3,
            'socket_timeout': 25,
            'progress_hooks': [hook],
            'merge_output_format': 'mp4',
            'writethumbnail': False,
            'writeinfojson': False,
            'writesubtitles': True,
            'writeautomaticsub': True,
            'subtitleslangs': ['en'],
            'subtitlesformat': 'vtt',
        }
        if ffmpeg: options['ffmpeg_location'] = str(ffmpeg)
        if runtime: options['js_runtimes'] = {runtime[0]: {'path':runtime[1]}}
        with youtube_dl(options) as dl:
            info = ensure_video(dl.extract_info(ref['source_url'], download=True))
        if cancel.is_set():
            raise Cancelled()
        expected_ext = {'.mp4', '.webm', '.mkv', '.mov', '.m4v'}
        candidates = [p for p in temp_dir.iterdir() if p.is_file() and p.suffix.lower() in expected_ext and '.part' not in p.name]
        if len(candidates) != 1:
            raise RuntimeError('No single completed playable video was produced by the downloader')
        source = candidates[0]
        size = source.stat().st_size
        if not 0 < size <= MAX_DOWNLOAD_BYTES:
            raise RuntimeError('Downloaded video is empty or exceeds the 4 GiB limit')
        progress(93, 'Verifying video checksum and moving into the research library…')
        digest = hashlib.sha256()
        with source.open('rb') as stream:
            while block := stream.read(2 * 1024 * 1024):
                if cancel.is_set(): raise Cancelled()
                digest.update(block)
        checksum = digest.hexdigest()
        suffix = source.suffix.lower()
        rel = f'media/{checksum[:2]}/{checksum}{suffix}'
        target = store.safe_path(rel)
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            os.replace(source, target)
        duration = max(0, int(1000 * (info.get('duration') or 0)))
        # Keep caption text as supplemental, unverified evidence, if available.
        # Do not interpret speech as confirmation of construction techniques.
        transcript_candidates=sorted(temp_dir.glob('*.vtt'))
        transcript_path=None
        if transcript_candidates:
            candidate=transcript_candidates[0]
            if 0 < candidate.stat().st_size <= 4*1024**2:
                transcript_target=store.root/'transcripts'/(ref['id']+'.vtt')
                transcript_target.parent.mkdir(parents=True,exist_ok=True)
                shutil.copyfile(candidate,transcript_target)
                transcript_path=f'transcripts/{ref["id"]}.vtt'
        fields = {
            'path': rel, 'sha256': checksum,
            'original_name': 'youtube-' + vid + suffix,
            'transcript_path': transcript_path,
            'bytes': size, 'status': 'ready',
            'provenance': 'youtube-downloaded-user-requested',
            'duration_ms': duration,
            'width': int(info.get('width') or 0),
            'height': int(info.get('height') or 0),
        }
        if ref.get('title', '').startswith('YouTube • '):
            fields['title'] = str(info.get('title') or ref['title'])[:220]
        if not ref.get('attribution'):
            fields['attribution'] = str(info.get('uploader') or info.get('channel') or '')[:500]
        successful = True
        progress(98, 'Video saved locally; preparing evidence frames…')
        return fields
    finally:
        # A failed, cancelled or interrupted download must NOT delete the user's
        # incomplete .part/.ytdl files. Keep them privately under incoming/ and
        # use yt-dlp's native resume on the next attempt. Only remove after a
        # validated media file was promoted to the permanent library.
        if successful:
            shutil.rmtree(temp_dir, ignore_errors=True)
