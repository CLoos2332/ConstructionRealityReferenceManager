"""Real child-process fault injection; durable partials; startup resume.

These tests use no YouTube access. They verify process isolation and recovery,
not successful playback of a particular online YouTube video.
"""
from __future__ import annotations
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from urllib.request import Request, urlopen

from crrm.download_process import run_download_isolated, record_completed, load_completed, completed_marker
from crrm.download_worker import ManagedPaths
from crrm.media import MediaLibrary
from crrm.server import serve
from crrm.storage import Store
from crrm.youtube import Cancelled, download_video

URL='https://www.youtube.com/watch?v=eWRv_AfR8FQ&t=175s'


def wait_job(store,jobid,timeout=8):
    deadline=time.monotonic()+timeout
    while time.monotonic()<deadline:
        item=store.one('job',jobid)
        if item['state'] in {'failed','complete','cancelled','interrupted','resumed'}:
            return item
        time.sleep(.03)
    raise AssertionError('Job never completed: '+repr(store.one('job',jobid)))


def write_script(where,body):
    file=Path(where)/'worker_fixture.py'
    file.write_text('import sys,json,os,time\n'+body,encoding='utf-8')
    return [sys.executable,str(file)]


class IsolatedWorkerTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='crrm-isolation-')
        self.addCleanup(self.temp.cleanup)
        self.store=Store(Path(self.temp.name)/'Research Library')
        self.ref={'id':'a'*32,'source_url':URL,'title':'Manual research video'}
        self.job='b'*32

    def test_child_hard_crash_does_not_kill_parent_and_keeps_partial(self):
        part=self.store.root/'incoming'/'yt-eWRv_AfR8FQ'
        part.mkdir(parents=True)
        (part/'video.f137.mp4.part').write_bytes(b'large interrupted video' * 100)
        command=write_script(self.temp.name,'sys.stdin.buffer.readline();os._exit(77)\n')
        with self.assertRaisesRegex(RuntimeError,'code 77'):
            run_download_isolated(self.store,self.ref,self.job,threading.Event(),lambda *_:None,command=command)
        self.assertTrue((part/'video.f137.mp4.part').is_file())
        self.assertEqual(Store(self.store.root).db_path,self.store.db_path)

    def test_worker_reports_complete_only_for_actual_nonempty_media(self):
        filename='media/ab/sample.mp4'
        target=self.store.safe_path(filename)
        target.parent.mkdir(parents=True,exist_ok=True)
        target.write_bytes(b'fake local fixture, not youtube')
        payload={'path':filename,'bytes':target.stat().st_size,'sha256':hashlib.sha256(target.read_bytes()).hexdigest()}
        cmd=write_script(self.temp.name,'sys.stdin.buffer.readline()\n'
            +f'print("CRRM_EVENT "+json.dumps({{"event":"progress","percent":60,"message":"downloading"}}),flush=True)\n'
            +f'print("CRRM_EVENT "+json.dumps({{"event":"complete","fields":{payload!r}}}),flush=True)\n')
        states=[]
        result=run_download_isolated(self.store,self.ref,self.job,threading.Event(),lambda p,m:states.append((p,m)),command=cmd)
        self.assertEqual(result['path'],filename)
        self.assertEqual(states,[(60,'downloading')])

    def test_worker_does_not_accept_false_completion(self):
        cmd=write_script(self.temp.name,'sys.stdin.buffer.readline()\n'
            'print("CRRM_EVENT "+json.dumps({"event":"complete","fields":{"path":"media/ghost.mp4","bytes":100}}),flush=True)\n')
        with self.assertRaisesRegex(RuntimeError,'missing or inconsistent'):
            run_download_isolated(self.store,self.ref,self.job,threading.Event(),lambda *_:None,command=cmd)

    def test_cancel_terminates_slow_process_and_leaves_old_partial(self):
        part=self.store.root/'incoming'/'yt-eWRv_AfR8FQ'
        part.mkdir(parents=True)
        (part/'video.mp4.part').write_bytes(b'partial')
        command=write_script(self.temp.name,'sys.stdin.buffer.readline();time.sleep(12)\n')
        cancel=threading.Event()
        timer=threading.Timer(.3,cancel.set)
        timer.start()
        try:
            t=time.monotonic()
            with self.assertRaises(Cancelled):
                run_download_isolated(self.store,self.ref,self.job,cancel,lambda *_:None,command=command)
            self.assertLess(time.monotonic()-t,4)
            self.assertEqual((part/'video.mp4.part').read_bytes(),b'partial')
        finally:timer.cancel()

    def test_ytdlp_retry_reuses_old_part_files_and_cleanup_only_on_success(self):
        history=[]
        class SimulatedYTDLP:
            def __init__(self,opts):self.opts=opts
            def __enter__(self):return self
            def __exit__(self,*a):pass
            def extract_info(self,url,download=True):
                folder=Path(self.opts['outtmpl']).parent
                part=folder/'video.mp4.part'
                history.append((folder,part.exists()))
                if len(history)==1:
                    part.write_bytes(b'first 20 megabytes')
                    raise RuntimeError('connection interrupted')
                self_obj=folder/'video.mp4'
                self_obj.write_bytes(part.read_bytes()+b'completed video')
                return {'title':'sample clip','duration':1,'ext':'mp4'}
        def progress(*a):pass
        with self.assertRaisesRegex(RuntimeError,'connection interrupted'):
            download_video(self.store,self.ref,self.job,threading.Event(),progress,engine=SimulatedYTDLP)
        partial=self.store.root/'incoming'/'yt-eWRv_AfR8FQ'/'video.mp4.part'
        self.assertTrue(partial.exists(),'An interrupted video must not be discarded')
        second=download_video(self.store,self.ref,'c'*32,threading.Event(),progress,engine=SimulatedYTDLP)
        self.assertTrue(self.store.safe_path(second['path']).exists())
        self.assertTrue(history[1][1],'Retry did not see the old partial file')
        self.assertEqual(history[0][0],history[1][0])
        self.assertFalse(partial.exists(),'Temp cleanup should occur after successful promotion')

    def test_completed_video_is_not_marked_failed_when_optional_preview_crashes(self):
        with patch('crrm.server.run_download_isolated') as fake:
            server=serve(self.store.root)
            def completed(store,ref,job_id,stop,progress):
                media=store.root/'media'/'fake.mp4';media.parent.mkdir(parents=True,exist_ok=True)
                media.write_bytes(b'completed video from test fixture')
                return {'path':'media/fake.mp4','bytes':media.stat().st_size,
                    'sha256':hashlib.sha256(media.read_bytes()).hexdigest(),'status':'ready',
                    'provenance':'youtube-downloaded-user-requested','duration_ms':0,
                    'width':0,'height':0,'original_name':'fake.mp4'}
            fake.side_effect=completed
            with patch.object(server.media,'thumbnail',side_effect=RuntimeError('FFmpeg crashed')):
                queued=server.queue_youtube({'source_url':URL})
                result=wait_job(server.store,queued['job']['id'])
            self.assertEqual(result['state'],'complete',result)
            self.assertIn('preview frames',result['message'])
            self.assertTrue(server.store.media_exists(server.store.one('reference',queued['reference']['id'])))
            server.server_close()

    def test_restart_automatically_resumes_old_authorized_download(self):
        media=MediaLibrary(self.store)
        ref=media.youtube_link({'source_url':URL})['reference']
        self.store.insert('bookmark',{'reference_id':ref['id'],'time_ms':175000,'label':'Original link timestamp'})
        old=self.store.insert('job',{'kind':'youtube-download','ref_id':ref['id'],
                                     'state':'processing','progress':32,'message':'Downloading…'})
        def fake(store,ref,jobid,stop,progress):
            file=store.root/'media'/'retry.mp4';file.write_bytes(b'valid resumed demo file')
            return {'path':'media/retry.mp4','bytes':file.stat().st_size,
                    'sha256':hashlib.sha256(file.read_bytes()).hexdigest(),'status':'ready',
                    'duration_ms':0,'width':0,'height':0,'original_name':'retry.mp4'}
        with patch('crrm.server.run_download_isolated',side_effect=fake):
            server=serve(self.store.root)
            resumed=server.store.one('job',old['id'])
            self.assertEqual(resumed['state'],'resumed')
            newer=server.store.all('job',where="kind='youtube-download' AND state != 'resumed'",limit=10)
            self.assertEqual(len(newer),1)
            end=wait_job(server.store,newer[0]['id'])
            self.assertEqual(end['state'],'complete')
            self.assertEqual(len(server.store.all('bookmark',where='reference_id=?',args=(ref['id'],))),1)
            server.server_close()

    def test_legacy_incomplete_video_from_prior_update_is_preserved_for_retry(self):
        ref=MediaLibrary(self.store).youtube_link({'source_url':URL})['reference']
        oldjob=self.store.insert('job',{'ref_id':ref['id'],'kind':'youtube-download',
                    'state':'failed','message':'Old service lost connection'})
        previous=self.store.root/'incoming'/('yt-'+oldjob['id'])
        previous.mkdir(parents=True)
        contents=b'important partial data from an older update'
        (previous/'video.mp4.part').write_bytes(contents)
        entered=threading.Event(); release=threading.Event()
        def stub(store,ref,jobid,stop,progress):
            self.assertEqual((store.root/'incoming'/'yt-eWRv_AfR8FQ'/'video.mp4.part').read_bytes(),contents)
            entered.set();release.wait(3)
            file=store.root/'media'/'legacy.mp4';file.write_bytes(b'finished test file')
            return {'path':'media/legacy.mp4','bytes':file.stat().st_size,
                'sha256':hashlib.sha256(file.read_bytes()).hexdigest(),'status':'ready',
                'duration_ms':0,'width':0,'height':0,'original_name':'legacy.mp4'}
        with patch('crrm.server.run_download_isolated',side_effect=stub):
            server=serve(self.store.root)
            try:
                queued=server.queue_youtube({'source_url':URL})
                self.assertTrue(entered.wait(2))
                self.assertFalse(previous.exists())
                release.set()
                self.assertEqual(wait_job(server.store,queued['job']['id'])['state'],'complete')
            finally:release.set();server.server_close()

    def test_saved_media_journal_is_committed_after_backend_restart(self):
        ref=MediaLibrary(self.store).youtube_link({'source_url':URL})['reference']
        file=self.store.root/'media'/'already-downloaded.mp4'
        file.write_bytes(b'video completed just before backend crashed')
        fields={'path':'media/already-downloaded.mp4','bytes':file.stat().st_size,
                'sha256':hashlib.sha256(file.read_bytes()).hexdigest(),
                'status':'ready','original_name':'already-downloaded.mp4'}
        record_completed(self.store,ref,fields)
        self.assertEqual(load_completed(self.store,ref),fields)
        self.store.insert('job',{'ref_id':ref['id'],'kind':'youtube-download',
                                 'state':'processing','message':'Interrupted before database commit'})
        with patch('crrm.server.run_download_isolated',side_effect=AssertionError('Video must NOT download again')):
            server=serve(self.store.root)
            all_jobs=server.store.all('job',where="kind='youtube-download'",order='created_at DESC')
            new=[j for j in all_jobs if j['state']!='resumed'][0]
            final=wait_job(server.store,new['id'])
            self.assertEqual(final['state'],'complete',final)
            self.assertFalse(completed_marker(self.store,ref).exists())
            saved=server.store.one('reference',ref['id'])
            self.assertTrue(server.store.media_exists(saved))
            self.assertEqual(saved['sha256'],fields['sha256'])
            server.server_close()

    def test_bad_journal_is_not_trusted_or_used_for_downloads(self):
        ref=MediaLibrary(self.store).youtube_link({'source_url':URL})['reference']
        file=self.store.root/'media'/'tampered.mp4'
        file.write_bytes(b'bad data')
        fields={'path':'media/tampered.mp4','bytes':file.stat().st_size,
                'sha256':'a'*64,'status':'ready'}
        record_completed(self.store,ref,fields)
        self.assertIsNone(load_completed(self.store,ref))
        self.assertEqual(file.read_bytes(),b'bad data')

    def test_two_videos_queue_sequentially_without_blocking_health(self):
        server=serve(self.store.root)
        entered=threading.Event();release=threading.Event()
        active=[]
        def stub(store,ref,jobid,stop,progress):
            active.append(ref['id'])
            if len(active)==1:entered.set();release.wait(5)
            file=store.root/'media'/f'{ref["id"]}.mp4'
            file.write_bytes(ref['id'].encode())
            return {'path':f'media/{ref["id"]}.mp4','bytes':file.stat().st_size,
                'sha256':hashlib.sha256(file.read_bytes()).hexdigest(),'status':'ready',
                'duration_ms':0,'width':0,'height':0,'original_name':'fixture.mp4'}
        from urllib.request import Request,urlopen
        thread=threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        base=f'http://127.0.0.1:{server.server_port}'
        with patch('crrm.server.run_download_isolated',side_effect=stub):
            try:
                a=server.queue_youtube({'source_url':URL})
                self.assertTrue(entered.wait(2))
                b=server.queue_youtube({'source_url':'https://www.youtube.com/watch?v=dQw4w9WgXcQ'})
                self.assertEqual(server.store.one('job',b['job']['id'])['state'],'queued')
                with urlopen(base+'/api/health',timeout=2) as response:
                    self.assertTrue(json.load(response)['ok'])
                release.set()
                self.assertEqual(wait_job(server.store,a['job']['id'])['state'],'complete')
                self.assertEqual(wait_job(server.store,b['job']['id'])['state'],'complete')
                with server.store.connect() as db:
                    self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0],'ok')
            finally:
                release.set();server.shutdown();server.server_close();thread.join(3)


if __name__=='__main__':unittest.main()
