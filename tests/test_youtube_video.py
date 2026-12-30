"""Offline tests for YouTube queue, permission, video files and AI review packs."""
from __future__ import annotations
import io
import json
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from crrm.server import serve
from crrm.media import video_id, safe_youtube_url
from crrm.youtube import Cancelled, download_video
from crrm.captions import parse_webvtt
from crrm.storage import Store
from crrm.export import build_ai_review_pack

URL='https://www.youtube.com/watch?v=aqz-KE-bpKQ'

class FakeYDL:
    def __init__(self, opts):self.options=opts
    def __enter__(self):return self
    def __exit__(self, *_):return False
    def extract_info(self, url, download=True):
        self.options['progress_hooks'][0]({'status':'downloading','downloaded_bytes':3000,'total_bytes':6000})
        Path(self.options['outtmpl'].replace('%(ext)s','mp4')).write_bytes(b'\x00\x00\x00\x18ftypisom'+b'fake'*250)
        self.options['progress_hooks'][0]({'status':'finished'})
        return {'id':'aqz-KE-bpKQ','title':'Verified fake download', 'uploader':'Test pool builder',
                'duration':0, 'width':640,'height':360}

class DownloadTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='crrm_yt_unit_')
        self.store=Store(self.temp.name)
        self.ref={'id':'f'*32,'source_url':URL,'title':'YouTube • aqz-KE-bpKQ'}
    def tearDown(self):self.temp.cleanup()

    def test_validate_https_youtube_and_canonical_id(self):
        self.assertEqual(video_id('https://youtu.be/aqz-KE-bpKQ?t=8'), 'aqz-KE-bpKQ')
        self.assertTrue(safe_youtube_url(URL))
        for url in ['http://youtu.be/aqz-KE-bpKQ','https://youtu.be.evil.com/aqz-KE-bpKQ',
                    'file:///tmp/private.mp4','https://www.youtube.com/playlist?list=123']:
            self.assertFalse(safe_youtube_url(url))

    def test_fake_download_moves_into_managed_library_and_cleans_temp(self):
        updates=[]
        fields=download_video(self.store,self.ref,'a'*32,threading.Event(),
                              lambda pct,msg:updates.append((pct,msg)),engine=FakeYDL)
        self.assertEqual(fields['provenance'],'youtube-downloaded-user-requested')
        self.assertEqual(fields['attribution'],'Test pool builder')
        self.assertEqual(fields['status'],'ready')
        self.assertEqual(fields['title'],'Verified fake download')
        self.assertTrue(self.store.safe_path(fields['path']).is_file())
        self.assertFalse((self.store.root/'incoming'/('yt-'+'a'*32)).exists())
        self.assertNotIn('UnrealProjects',str(self.store.safe_path(fields['path'])))
        self.assertIn(90,[x[0] for x in updates])

    def test_download_cancel_has_no_permanent_file(self):
        e=threading.Event();e.set()
        with self.assertRaises(Cancelled):
            download_video(self.store,self.ref,'c'*32,e,lambda *args:None,engine=FakeYDL)
        self.assertEqual(list((self.store.root/'media').rglob('*.*')),[])

    def test_caption_parser_rejects_tags_and_stores_timecodes(self):
        data='''WEBVTT\n\n00:00:01.100 --> 00:00:03.300\n<c.color>dig out the shallow end</c>\n\n00:00:03.300 --> 00:00:06.000\nstart plumbing the main drain\n'''
        r=parse_webvtt(data)
        self.assertEqual(len(r),2)
        self.assertEqual(r[0]['time_ms'],1100)
        self.assertEqual(r[0]['text'],'dig out the shallow end')

    def test_migration_preserves_existing_photos_and_notes(self):
        from crrm.media import MediaLibrary
        gif=b'GIF89a'+b'valid legacy photo bytes'
        img=MediaLibrary(self.store).ingest(io.BytesIO(gif),len(gif),'original.gif',category='personal',metadata={'confirm_personal':True,'notes':'Original installer note'})['reference']
        self.store=Store(self.temp.name)
        found=self.store.one('reference',img['id'])
        self.assertEqual(found['notes'],'Original installer note')
        self.assertTrue(self.store.media_exists(found))
        self.assertIn('transcript_path',found)
        from crrm.export import build_exports
        export = build_exports(self.store)
        data=json.loads((export/'game_reference_v1.json').read_text(encoding='utf-8'))
        self.assertFalse(any(r['id']==img['id'] for r in data['data']['references']))


class YoutubeHttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory(prefix='crrm_yt_http_')
        cls.server=serve(cls.temp.name)
        cls.worker=threading.Thread(target=cls.server.serve_forever,daemon=True)
        cls.worker.start()
        cls.base=f'http://127.0.0.1:{cls.server.server_port}'
    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown();cls.server.server_close();cls.server.pool.shutdown(wait=True,cancel_futures=True)
        cls.worker.join(timeout=3);cls.temp.cleanup()

    def api(self,path,method='GET',data=None,token=True):
        payload=json.dumps(data).encode() if data is not None else None
        h={'Content-Type':'application/json'}
        if method!='GET' and token:h['X-CRRM-Token']=self.server.token
        req=Request(self.base+path,data=payload,headers=h,method=method)
        try:
            with urlopen(req,timeout=10) as response:
                raw=response.read();return response.status,json.loads(raw) if response.headers.get('Content-Type','').startswith('application/json') else raw
        except HTTPError as exc:return exc.code,json.loads(exc.read())

    def wait(self,jobid):
        for _ in range(90):
            job=self.server.store.one('job',jobid)
            if job['state'] in ('complete','failed','cancelled'):return job
            time.sleep(.1)
        self.fail('Timed out waiting for fake background download')

    def test_no_mandatory_checkbox_but_same_origin_and_url_checks_remain(self):
        meta={'source_url':URL}
        self.assertEqual(self.api('/api/youtube/download','POST',meta,token=False)[0],400)
        self.assertEqual(self.api('/api/youtube/download','POST',{**meta,'source_url':'https://evil.example/watch?v=abc'})[0],400)
        # The form no longer requires a separate boolean attestation.
        # Even a duplicate request with only a URL is valid and responds promptly.
        self.assertEqual(self.api('/api/youtube/download','POST',meta)[0],202)

    def test_fake_http_download_and_review_export(self):
        def fake(store,ref,jobid,cancel,progress):
            progress(45,'Fake video download at 45%')
            video=store.root/'media'/'aa'/'short.mp4'
            video.parent.mkdir(parents=True,exist_ok=True)
            video.write_bytes(b'\x00\x00\x00\x18ftypisom'+b'mock'*100)
            captions=store.root/'transcripts'/(ref['id']+'.vtt')
            captions.write_text('WEBVTT\n\n00:00:00.500 --> 00:00:02.000\nshovel and skid steer\n',encoding='utf-8')
            return {'path':'media/aa/short.mp4','original_name':'short.mp4','sha256':None,
                    'bytes':video.stat().st_size,'status':'ready','duration_ms':0,
                    'provenance':'youtube-downloaded-user-requested','title':'Pool excavation video',
                    'transcript_path':'transcripts/'+ref['id']+'.vtt'}
        meta={'source_url':'https://youtu.be/aqz-KE-bpKQ','rights_confirmed':True}
        with patch('crrm.server.run_download_isolated', side_effect=fake):
            code,result=self.api('/api/youtube/download','POST',meta)
            self.assertEqual(code,202,result)
            job=self.wait(result['job']['id'])
        self.assertEqual(job['state'],'complete',job)
        ref=self.server.store.one('reference',result['reference']['id'])
        self.assertEqual(ref['title'],'Pool excavation video')
        self.assertEqual(ref['status'],'ready')
        code,trans=self.api('/api/references/'+ref['id']+'/transcript')
        self.assertEqual(code,200)
        self.assertEqual(trans['segments'][0]['time_ms'],500)
        code,pack=self.api('/api/references/'+ref['id']+'/review-pack','POST',{})
        self.assertEqual(code,200,pack)
        with zipfile.ZipFile(self.server.store.root/'exports'/pack['name']) as z:
            self.assertIn('READ_ME_FOR_AI.md',z.namelist())
            self.assertIn('captions/source_en.vtt',z.namelist())
            info=json.loads(z.read('video_review_manifest.json'))
            self.assertEqual(info['original_video_included'],False)
            self.assertEqual(info['video_reference_id'],ref['id'])
        code,again=self.api('/api/youtube/download','POST',{**meta,'source_url':URL})
        self.assertTrue(again['already_downloaded'])
        self.assertIsNone(again['job'])

if __name__=='__main__':unittest.main()
