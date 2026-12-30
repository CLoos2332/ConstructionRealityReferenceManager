"""Failure-injection and real HTTP tests for v0.4.0 recovery reliability."""
import hashlib
import io
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.request import Request, urlopen

from crrm.storage import Store
from crrm.media import MediaLibrary
from crrm.recovery import recover_library, scan_libraries
from crrm.server import serve
import crrm.recovery as recmod
import crrm.server as srvmod

VIDEO=b'\0\0\0\x18ftypisom'+b'POOL FOOTAGE SAMPLE '*1000


def http(base,path,method='GET',token=None,data=None):
    body=json.dumps(data or {}).encode() if method!='GET' else None
    headers={'Content-Type':'application/json'} if body is not None else {}
    if token:headers['X-CRRM-Token']=token
    req=Request(base+path,method=method,data=body,headers=headers)
    with urlopen(req,timeout=12) as response:return json.loads(response.read())


class StabilityAudit(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='crrm039_')
        self.root=Path(self.tmp.name)
        self.old=Store(self.root/'Downloads'/'ConstructionRealityReferenceManager_v0.3.7'/'Research Library')
        self.new=Store(self.root/'AppData'/'Local'/'ConstructionRealityReferenceManager'/'Research Library')
        self.ref=MediaLibrary(self.old).ingest(io.BytesIO(VIDEO),len(VIDEO),'excavation.mp4',category='local')['reference']
        self.old.insert('bookmark',{'reference_id':self.ref['id'],'time_ms':175000,'label':'Review excavation'})
        self.old_db_hash=hashlib.sha256(self.old.db_path.read_bytes()).hexdigest()
        self.old_video_hash=hashlib.sha256(self.old.safe_path(self.ref['path']).read_bytes()).hexdigest()
    def tearDown(self):self.tmp.cleanup()

    def verify_integrity(self):
        with self.new.connect() as db:
            self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0],'ok')
            self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(),[])

    def test_http_scanner_does_not_block_service_even_if_traversal_is_slow(self):
        gate=threading.Event()
        entered=threading.Event()
        def slow_scan(*args,**kwargs):
            entered.set()
            gate.wait(4)
            return scan_libraries(self.new.root,roots=[self.root/'Downloads'])
        with patch.object(srvmod,'scan_libraries',slow_scan):
            server=serve(self.new.root)
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            base=f'http://127.0.0.1:{server.server_port}'
            try:
                begin=time.monotonic()
                status=http(base,'/api/recovery/scan','POST',server.token)
                self.assertLess(time.monotonic()-begin,0.6)
                self.assertIn(status['scan']['state'],{'scanning','complete'})
                self.assertTrue(entered.wait(2))
                for endpoint in ('/api/health','/api/recovery/sources','/api/references','/api/jobs','/api/update/status'):
                    begin=time.monotonic()
                    result=http(base,endpoint)
                    self.assertLess(time.monotonic()-begin,0.8,endpoint)
                    self.assertIsNotNone(result)
                gate.set()
                for _ in range(100):
                    state=http(base,'/api/recovery/sources')
                    if state['scan']['state']=='complete':break
                    time.sleep(.03)
                self.assertEqual(len(state['sources']),1)
                self.assertEqual(state['scan']['state'],'complete')
            finally:
                gate.set();server.shutdown();server.server_close();thread.join(4)

    def test_recovery_and_other_jobs_have_separate_worker_queues(self):
        server=serve(self.new.root)
        old=scan_libraries(self.new.root,roots=[self.root/'Downloads'])[0]
        with server.scan_lock:server.scan_state={'state':'complete','message':'done','directories':1,'sources':[old]}
        gate=threading.Event()
        blocker=server.pool.submit(lambda:gate.wait(3))
        try:
            job=server.queue_recovery('all')
            for _ in range(100):
                j=server.store.one('job',job['id'])
                if j['state'] in ('complete','failed'):break
                time.sleep(.035)
            self.assertEqual(j['state'],'complete',j['message'])
            self.assertFalse(blocker.done(),'Recovery must not depend on media worker finishing')
        finally:
            gate.set();server.server_close()

    def test_large_file_copy_does_not_hold_sqlite_write_lock(self):
        started=threading.Event()
        release=threading.Event()
        original=recmod._copy_to_library
        def slow_copy(*args,**kwargs):
            started.set()
            release.wait(4)
            return original(*args,**kwargs)
        caught=[]
        with patch.object(recmod,'_copy_to_library',slow_copy):
            t=threading.Thread(target=lambda: caught.append(recover_library(self.new,self.old.root)),daemon=True)
            t.start();self.assertTrue(started.wait(2))
            start=time.monotonic()
            item=self.new.insert('job',{'kind':'health-check','state':'queued','message':'Can still write'})
            self.assertLess(time.monotonic()-start,1.0,'long video copy must not block writes')
            self.assertEqual(item['message'],'Can still write')
            release.set();t.join(8)
        self.assertFalse(t.is_alive())
        self.assertEqual(caught[0]['videos_added'],1)
        self.verify_integrity()

    def test_copy_failure_rolls_back_records_and_cleans_new_media(self):
        original=recmod._copy_to_library
        def failed_copy(*args,**kw):
            original(*args,**kw)
            raise OSError('simulated disk write failure')
        with patch.object(recmod,'_copy_to_library',failed_copy):
            with self.assertRaisesRegex(OSError,'disk write'):recover_library(self.new,self.old.root)
        self.assertEqual(len(self.new.references()),0)
        self.assertEqual(list((self.new.root/'media').rglob('*.mp4')),[])
        self.assertEqual(hashlib.sha256(self.old.db_path.read_bytes()).hexdigest(),self.old_db_hash)
        self.verify_integrity()

    def test_post_commit_progress_error_does_not_delete_media(self):
        def on_progress(percentage,message):
            if percentage==98:raise RuntimeError('UI disconnected after SQL commit')
        restored=recover_library(self.new,self.old.root,progress=on_progress)
        self.assertEqual(restored['videos_added'],1)
        ref=self.new.references()[0]
        self.assertTrue(self.new.media_exists(ref))
        self.verify_integrity()

    def test_recovery_repairs_zero_byte_target_without_overwriting_old(self):
        recover_library(self.new,self.old.root)
        before=self.new.references()[0]
        original_path=self.new.safe_path(before['path'])
        original_path.write_bytes(b'')
        after=recover_library(self.new,self.old.root)
        self.assertEqual(after['video_files_restored'],1)
        self.assertEqual(original_path.read_bytes(),b'','old file remains untouched')
        new_path=self.new.safe_path(self.new.references()[0]['path'])
        self.assertNotEqual(new_path,original_path)
        self.assertEqual(hashlib.sha256(new_path.read_bytes()).hexdigest(),self.old_video_hash)
        self.verify_integrity()

    def test_offline_recovery_subprocess_works_without_any_http_server(self):
        env=dict(os.environ)
        env['CRRM_DATA_DIR']=str(self.new.root)
        cmd=[sys.executable,'-m','crrm.offline_recovery','--yes','--root',str(self.root/'Downloads')]
        run=subprocess.run(cmd,env=env,cwd=Path(__file__).resolve().parents[1],text=True,capture_output=True,timeout=30)
        self.assertEqual(run.returncode,0,run.stdout+'\n'+run.stderr)
        self.assertIn('Recovery complete',run.stdout)
        self.assertEqual(len(self.new.references()),1)
        again=subprocess.run(cmd,env=env,cwd=Path(__file__).resolve().parents[1],text=True,capture_output=True,timeout=30)
        self.assertEqual(again.returncode,0,again.stderr)
        self.assertEqual(len(self.new.references()),1)
        self.assertEqual(len(self.new.all('bookmark')),1)
        self.verify_integrity()

    def test_shutdown_during_copy_rolls_back_cleanly(self):
        started=threading.Event();release=threading.Event();cancel=threading.Event()
        failures=[]
        original=recmod._copy_to_library
        def delayed(*a,**kw):
            started.set();release.wait(4)
            return original(*a,**kw)
        def work():
            try: recover_library(self.new,self.old.root,should_cancel=cancel.is_set)
            except Exception as error:failures.append(error)
        with patch.object(recmod,'_copy_to_library',delayed):
            thread=threading.Thread(target=work,daemon=True)
            thread.start();self.assertTrue(started.wait(2))
            cancel.set();release.set();thread.join(8)
        self.assertFalse(thread.is_alive())
        self.assertEqual(len(failures),1)
        self.assertIsInstance(failures[0],InterruptedError)
        self.assertEqual(len(self.new.references()),0)
        self.assertEqual(list((self.new.root/'media').rglob('*.mp4')),[])
        self.assertEqual(hashlib.sha256(self.old.db_path.read_bytes()).hexdigest(),self.old_db_hash)
        self.verify_integrity()

    def test_offline_diagnostics_exclude_private_notes_and_media(self):
        from crrm.diagnostics import summarize
        self.new.insert('job',{'kind':'test','state':'queued','message':'Safe status'})
        data=summarize(self.new.root)
        self.assertEqual(data['checks']['integrity'],'ok')
        self.assertEqual(data['tables']['reference'],0)
        self.assertNotIn('POOL FOOTAGE',json.dumps(data))
        self.assertNotIn('Review excavation',json.dumps(data))

    def test_source_library_remains_byte_identical_after_restore(self):
        recover_library(self.new,self.old.root)
        self.assertEqual(hashlib.sha256(self.old.db_path.read_bytes()).hexdigest(),self.old_db_hash)
        self.assertEqual(hashlib.sha256(self.old.safe_path(self.ref['path']).read_bytes()).hexdigest(),self.old_video_hash)

if __name__=='__main__':unittest.main()
