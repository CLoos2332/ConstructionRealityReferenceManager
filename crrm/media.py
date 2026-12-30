"""Streaming imports and bounded optional FFmpeg metadata/thumbnail processing."""
from __future__ import annotations
from pathlib import Path
import hashlib, json, mimetypes, os, re, shutil, subprocess, tempfile, importlib, sys
from urllib.parse import urlsplit, parse_qs
from .storage import now

PHOTO_SUFFIXES={'.jpg','.jpeg','.png','.webp','.gif','.bmp','.tif','.tiff','.heic'}
VIDEO_SUFFIXES={'.mp4','.m4v','.mov','.webm','.mkv','.avi','.wmv'}
SUPPORTED=PHOTO_SUFFIXES | VIDEO_SUFFIXES
MAX_BYTES=8*1024**3

def clean_filename(name):
    # Never trust a client-supplied path as a destination or display name.
    return Path(str(name or 'untitled').replace('\\','/').split('/')[-1]).name[:180]

def classify(name):
    suffix=Path(clean_filename(name)).suffix.lower()
    if suffix in PHOTO_SUFFIXES:return 'photo'
    if suffix in VIDEO_SUFFIXES:return 'video'
    raise ValueError('Unsupported media extension. Supported: '+', '.join(sorted(SUPPORTED)))

def safe_youtube_url(url):
    try:
        u=urlsplit(str(url).strip())
        host=(u.hostname or '').lower().rstrip('.')
        if u.scheme!='https' or host not in {'youtube.com','www.youtube.com','m.youtube.com','youtu.be','www.youtu.be','youtube-nocookie.com','www.youtube-nocookie.com'}: return False
        if u.username or u.password or u.port not in (None,443): return False
        if host.endswith('youtu.be'):
            return bool(re.fullmatch(r'/[\w-]{11}/?',u.path))
        if u.path=='/watch': return bool(re.fullmatch(r'[\w-]{11}',parse_qs(u.query).get('v',[''])[0]))
        return bool(re.fullmatch(r'/(shorts|live|embed)/[\w-]{11}/?',u.path))
    except (ValueError,AttributeError): return False

def youtube_start_seconds(url):
    """Parse the viewing offset of an otherwise valid YouTube URL.

    This position is research metadata, not part of the canonical video identity.
    Accept 175, 175s, 2m55s and 00:02:55; cap at six hours.
    """
    if not safe_youtube_url(url): return 0
    q=parse_qs(urlsplit(str(url)).query)
    raw=str(q.get('t',q.get('start',['0']))[0]).strip().lower()
    if not raw:return 0
    try:
        if re.fullmatch(r'\d+(?:s)?',raw):seconds=int(raw.rstrip('s'))
        elif re.fullmatch(r'\d+h(?:\d+m)?(?:\d+s)?|\d+m(?:\d+s)?',raw):
            parts=re.findall(r'(\d+)([hms])',raw)
            seconds=sum(int(n)*{'h':3600,'m':60,'s':1}[unit] for n,unit in parts)
        elif re.fullmatch(r'\d{1,2}:\d{2}(?::\d{2})?',raw):
            seconds=0
            for piece in raw.split(':'):seconds=seconds*60+int(piece)
        else:return 0
        return min(6*3600,max(0,seconds))
    except (TypeError,ValueError):return 0

def video_id(url):
    if not safe_youtube_url(url):return ''
    u=urlsplit(url)
    return u.path.strip('/').split('/')[-1] if 'youtu.be' in (u.hostname or '') or u.path!='/watch' else parse_qs(u.query)['v'][0]

def find_ffmpeg():
    system=shutil.which('ffmpeg')
    if system:return system
    try:
        from imageio_ffmpeg import get_ffmpeg_exe
        found=get_ffmpeg_exe()
        if found and Path(found).is_file():return found
    except (ImportError, OSError, RuntimeError):pass
    return None

def find_ffprobe():
    return shutil.which('ffprobe')

class MediaLibrary:
    def __init__(self, store): self.store=store

    def ingest(self, stream, size, name, *, category, metadata=None):
        """Import raw HTTP body without buffering large uploads in memory.

        All moves are confined to the managed library. A file with the same
        hash returns its existing reference and never silently changes provenance.
        """
        metadata=metadata or {}
        media_type=classify(name)
        if category not in {'personal','internet','local'}: raise ValueError('Invalid import category')
        if size<=0 or size>MAX_BYTES: raise ValueError('File is empty or exceeds 8 GiB per-file limit')
        if category=='personal' and metadata.get('confirm_personal') is not True:
            raise ValueError('Personal provenance must be explicitly confirmed')
        if category=='internet' and not str(metadata.get('source_url','')).startswith(('http://','https://')):
            raise ValueError('Internet photos require a source URL')
        suffix=Path(clean_filename(name)).suffix.lower()
        temp_path=self.store.root/'incoming'/(os.urandom(12).hex()+'.part')
        sha=hashlib.sha256(); remaining=size
        try:
            with temp_path.open('xb') as out:
                while remaining:
                    block=stream.read(min(1024*1024,remaining))
                    if not block: raise ValueError('Incomplete upload: connection ended unexpectedly')
                    out.write(block);sha.update(block);remaining-=len(block)
            with temp_path.open('rb') as f: signature=f.read(20)
            if signature.startswith(b'MZ') or signature.startswith(b'\x7fELF'):
                raise ValueError('Executable content is not accepted as media')
            if media_type=='photo' and suffix in {'.jpg','.jpeg','.png','.webp','.gif','.bmp'}:
                valid=(signature.startswith(b'\xff\xd8\xff') or signature.startswith(b'\x89PNG\r\n\x1a\n') or
                        signature.startswith((b'GIF87a',b'GIF89a',b'BM')) or
                        (signature.startswith(b'RIFF') and signature[8:12]==b'WEBP'))
                if not valid:raise ValueError('Image content does not match a supported photo format')
            digest=sha.hexdigest()
            previous=self.store.reference_by_sha(digest)
            if previous:return {'reference':previous,'duplicate':True}
            relpath=f'media/{digest[:2]}/{digest}{suffix}'
            dest=self.store.safe_path(relpath)
            dest.parent.mkdir(parents=True,exist_ok=True)
            if not dest.exists():os.replace(temp_path,dest)
            provenance='user-confirmed-firsthand' if category=='personal' else ('source-attributed' if category=='internet' else 'unverified')
            tags=metadata.get('tags',[])
            if not isinstance(tags,list): tags=[]
            ref={
                'media_type':media_type,'category':category,
                'title':str(metadata.get('title') or Path(clean_filename(name)).stem)[:220],
                'original_name':clean_filename(name), 'path':relpath, 'sha256':digest,
                'source_url':str(metadata.get('source_url') or '')[:2000],
                'attribution':str(metadata.get('attribution') or '')[:500],
                'rights':str(metadata.get('rights') or ('Personal / user owns or controls' if category=='personal' else 'Unknown / verify'))[:240],
                'provenance':provenance, 'stage_key':metadata.get('stage_key') or None,
                'notes':str(metadata.get('notes') or '')[:20000],
                'tags':[str(t).strip()[:50] for t in tags[:30]],
                'priority':int(metadata.get('priority') or (5 if category=='personal' else 3)),
                'bytes':size,'status':'ready'
            }
            # UNIQUE constraint handles the (rare) simultaneous duplicate import.
            try: saved=self.store.insert('reference',ref)
            except Exception:
                old=self.store.reference_by_sha(digest)
                if old: return {'reference':old,'duplicate':True}
                raise
            return {'reference':saved,'duplicate':False}
        finally:
            temp_path.unlink(missing_ok=True)

    def youtube_link(self, metadata):
        url=str(metadata.get('source_url') or '').strip()
        if not safe_youtube_url(url):raise ValueError('Provide a valid HTTPS YouTube video link')
        url='https://www.youtube.com/watch?v='+video_id(url)
        title=str(metadata.get('title') or '').strip()
        if not title: title='YouTube • '+video_id(url)
        with self.store.connect() as con:
            existing=con.execute("SELECT id FROM reference WHERE category='youtube' AND source_url=?",(url,)).fetchone()
        if existing:return {'reference':self.store.one('reference',existing['id']),'duplicate':True}
        ref={
            'media_type':'video','category':'youtube','title':title[:220],
            'original_name':'YouTube link','path':None,'sha256':None,
            'source_url':url,'attribution':str(metadata.get('attribution') or '')[:500],
            'rights':str(metadata.get('rights') or 'Source link saved; confirm your right to download and use this material')[:240],
            'provenance':'externally-linked','stage_key':metadata.get('stage_key') or None,
            'notes':str(metadata.get('notes') or '')[:20000], 'tags':[],
            'priority':3,'bytes':0,'status':'link-only'
        }
        return {'reference':self.store.insert('reference',ref),'duplicate':False}

    def probe(self, ref):
        if not ref.get('path') or ref['media_type']!='video':return {}
        executable=find_ffprobe()
        if not executable: return {}
        path=self.store.safe_path(ref['path'])
        r=subprocess.run([executable,'-v','error','-show_entries',
                          'format=duration:stream=width,height','-of','json',str(path)],
                          capture_output=True,timeout=25,text=True)
        if r.returncode: return {}
        result=json.loads(r.stdout or '{}')
        stream=next((s for s in result.get('streams',[]) if s.get('width')), {})
        duration=float(result.get('format',{}).get('duration',0) or 0)
        return {'duration_ms':max(0,int(duration*1000)),'width':int(stream.get('width') or 0),'height':int(stream.get('height') or 0)}

    def thumbnail(self, ref, *, time_sec=1):
        if not ref.get('path') or ref['media_type']!='video' or not find_ffmpeg():return False
        source=self.store.safe_path(ref['path'])
        if not source or not source.is_file():return False
        outfile=self.store.root/'thumbs'/(ref['id']+'.jpg')
        tempfile_thumb=outfile.with_suffix('.pending.jpg')
        try:
            cmd=[find_ffmpeg(),'-hide_banner','-loglevel','error','-nostdin','-y','-threads','1',
                 '-ss',str(time_sec),'-i',str(source),'-frames:v','1','-vf',
                 'scale=640:360:force_original_aspect_ratio=decrease','-q:v','5',str(tempfile_thumb)]
            result=subprocess.run(cmd,capture_output=True,timeout=45)
            if result.returncode==0 and tempfile_thumb.exists() and tempfile_thumb.stat().st_size>0:
                os.replace(tempfile_thumb,outfile);return True
        except (OSError,subprocess.TimeoutExpired):pass
        finally:tempfile_thumb.unlink(missing_ok=True)
        return False

    def photo_thumbnail(self, ref):
        """Best-effort preview, preserving original image bytes and metadata.

        FFmpeg image support varies by build (especially HEIC). Failure merely
        leaves the original import intact; browsers can open supported formats.
        """
        if ref.get('media_type') != 'photo' or not ref.get('path') or not find_ffmpeg():
            return False
        source = self.store.safe_path(ref['path'])
        outfile = self.store.root/'thumbs'/(ref['id']+'.jpg')
        pending = outfile.with_suffix('.pending.jpg')
        try:
            command = [find_ffmpeg(), '-hide_banner', '-loglevel', 'error', '-nostdin',
                       '-y', '-threads', '1', '-i', str(source), '-frames:v', '1',
                       '-vf', 'scale=640:640:force_original_aspect_ratio=decrease',
                       '-q:v', '5', str(pending)]
            result = subprocess.run(command, capture_output=True, timeout=45)
            if result.returncode == 0 and pending.is_file() and pending.stat().st_size > 0:
                os.replace(pending, outfile)
                return True
        except (OSError, subprocess.TimeoutExpired):
            pass
        finally:
            pending.unlink(missing_ok=True)
        return False

    def append_frame(self, ref_id, stream, size, time_ms):
        ref=self.store.one('reference',ref_id)
        if not ref or ref['media_type']!='video' or not ref.get('path'):
            raise ValueError('Frames require an imported local video')
        if size<=0 or size>6*1024*1024:raise ValueError('Snapshot must be less than 6 MB')
        content=stream.read(size)
        if len(content)!=size or not content.startswith(b'\xff\xd8\xff'):
            raise ValueError('Invalid JPEG snapshot')
        time_ms=max(0,int(time_ms))
        file_id=os.urandom(12).hex()
        relpath=f'frames/{ref_id}/{file_id}.jpg'
        out=self.store.safe_path(relpath)
        out.parent.mkdir(parents=True,exist_ok=True)
        out.write_bytes(content)
        return self.store.insert('frame',{'reference_id':ref_id,'time_ms':time_ms,'path':relpath,'note':''})

    def mime(self, ref):
        return mimetypes.guess_type(ref.get('original_name') or ref.get('path') or '')[0] or 'application/octet-stream'
