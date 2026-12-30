"""Regression of user's concrete URL and link-only Error 153 recovery path.

No contact with YouTube: exercises the actual server, canonical identity, retries,
bookmarks, local MP4 bytes and response status. Live site availability requires
separate Windows/network verification.
"""
from __future__ import annotations
import json, os, subprocess, tempfile, threading, time, unittest
from pathlib import Path
from unittest.mock import patch
from urllib.request import Request, urlopen
from crrm.media import video_id, youtube_start_seconds
from crrm.server import serve
from crrm.storage import Store

REAL_URL = 'https://www.youtube.com/watch?v=eWRv_AfR8FQ&t=175s'

class UserLinkTests(unittest.TestCase):
    def test_link_acceptance_and_start_time_preservation(self):
        self.assertEqual(video_id(REAL_URL),'eWRv_AfR8FQ')
        self.assertEqual(youtube_start_seconds(REAL_URL),175)
        self.assertEqual(youtube_start_seconds('https://youtu.be/eWRv_AfR8FQ?t=2m55s'),175)
        self.assertEqual(youtube_start_seconds('https://youtu.be/eWRv_AfR8FQ?start=00:02:55'),175)
        self.assertEqual(youtube_start_seconds('https://notyoutube.com/watch?v=eWRv_AfR8FQ&t=175s'),0)

    def test_real_url_fixture_download_to_local_mp4_and_retry_without_duplication(self):
        with tempfile.TemporaryDirectory(prefix='crrm_real_url_regression_') as work:
            ffmpeg=subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-y','-f','lavfi','-i','color=c=blue:s=320x240:d=2',
                         '-f','lavfi','-i','sine=frequency=440:duration=2','-c:v','mpeg4','-c:a','aac',
                         '-movflags','+faststart',str(Path(work)/'sample.mp4')],capture_output=True,timeout=25)
            if ffmpeg.returncode != 0:self.skipTest('FFmpeg test fixture unavailable')
            original=Path(work)/'sample.mp4'
            server=serve(str(Path(work)/'library'))
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            base=f'http://127.0.0.1:{server.server_port}'
            def request(method,path,data=None,expected_json=True):
                headers={}
                if method!='GET':headers={'X-CRRM-Token':server.token,'Content-Type':'application/json'}
                raw=None if data is None else json.dumps(data).encode()
                with urlopen(Request(base+path,method=method,data=raw,headers=headers),timeout=12) as response:
                    value=response.read()
                    return response.status, json.loads(value) if expected_json else (value,dict(response.headers))
            fakecalls=[]
            def downloaded(store,ref,jobid,cancel,progress):
                fakecalls.append(ref['source_url'])
                progress(50,'Test local mp4 bytes')
                dst=store.root/'media'/'test_sample.mp4';dst.parent.mkdir(parents=True,exist_ok=True)
                dst.write_bytes(original.read_bytes())
                return {'path':'media/test_sample.mp4','original_name':'sample.mp4','sha256':None,
                    'bytes':dst.stat().st_size,'status':'ready','duration_ms':2000,
                    'provenance':'youtube-downloaded-user-authorized','title':'Test video — NOT YouTube content'}
            try:
                # First reproduce the user's link-only record: save metadata, no file.
                code,linked=request('POST','/api/youtube',{'source_url':REAL_URL,'rights_confirmed':True})
                self.assertEqual(code,201)
                refid=linked['reference']['id']
                self.assertEqual(linked['reference']['status'],'link-only')
                self.assertEqual(linked['reference']['bytes'],0)
                code,detail=request('GET','/api/references/'+refid)
                self.assertIsNone(detail['path'])
                # Retry the same URL through the real download queue.
                with patch('crrm.server.run_download_isolated',side_effect=downloaded):
                    code,jobcreated=request('POST','/api/youtube/download',{'source_url':REAL_URL,'rights_confirmed':True})
                    self.assertEqual(code,202)
                    self.assertEqual(refid,jobcreated['reference']['id'])
                    jobid=jobcreated['job']['id']
                    for _ in range(150):
                        job=server.store.one('job',jobid)
                        if job['state'] in ('complete','failed','cancelled'):break
                        time.sleep(.04)
                    self.assertEqual(job['state'],'complete',job)
                self.assertEqual(fakecalls,['https://www.youtube.com/watch?v=eWRv_AfR8FQ'])
                final=server.store.detail(refid)
                self.assertEqual(final['status'],'ready')
                self.assertGreater(final['bytes'],1000)
                self.assertEqual(final['bookmarks'][0]['time_ms'],175000)
                code,(bytes_and_headers,headers)=request('GET','/media/'+refid,expected_json=False)
                self.assertEqual(code,200)
                self.assertEqual(bytes_and_headers,original.read_bytes())
                self.assertIn('video/mp4',headers.get('Content-Type',''))
                # A repeat request recognizes downloaded video and won't duplicate it.
                code,again=request('POST','/api/youtube/download',{'source_url':REAL_URL,'rights_confirmed':True})
                self.assertTrue(again['already_downloaded'])
                self.assertIsNone(again['job'])
                self.assertEqual(len(server.store.detail(refid)['bookmarks']),1)
            finally:
                server.shutdown();server.server_close();server.pool.shutdown(wait=True,cancel_futures=True);thread.join(timeout=3)

if __name__=='__main__':unittest.main()
