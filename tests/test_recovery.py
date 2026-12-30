"""End-to-end protection of older video libraries on future upgrades."""
import hashlib
import io
import json
import sqlite3
import tempfile
import threading
import time
import unittest
from pathlib import Path
from urllib.request import Request, urlopen

from crrm.media import MediaLibrary
from crrm.recovery import scan_libraries, recover_library
from crrm.server import serve
from crrm.storage import Store

MP4 = b'\0\0\0\x18ftypisom' + b'POOL_FOOTAGE_REFERENCE' * 40

class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.old = self.root / 'Downloads' / 'ConstructionRealityReferenceManager_v0.3.4_Windows_Desktop' / 'ConstructionRealityReferenceManager_v0.3.4' / 'Research Library'
        self.new = self.root / 'AppData' / 'Local' / 'ConstructionRealityReferenceManager' / 'Research Library'
        self.source = Store(self.old)
        self.dest = Store(self.new)
        self.ref = MediaLibrary(self.source).ingest(io.BytesIO(MP4), len(MP4), 'pool.mp4', category='local')['reference']
        self.bookmark = self.source.insert('bookmark', {'reference_id':self.ref['id'],'time_ms':175000,'label':'Start at 2:55'})
        self.observation = self.source.insert('insight', {'reference_id':self.ref['id'],'category':'machinery',
            'time_ms':176000,'observation':'Spotter watches the excavator', 'game_impact':'Worker coordination'})
        self.task = self.source.insert('game_task', {'title':'Model spotter coordination','reference_id':self.ref['id'],
                                                     'insight_id':self.observation['id']})
        self.original_bytes = self.source.safe_path(self.ref['path']).read_bytes()
        self.source_sha = hashlib.sha256(self.source.db_path.read_bytes()).hexdigest()
    def tearDown(self): self.tmp.cleanup()

    def test_scan_finds_older_download_library_not_current(self):
        matches = scan_libraries(self.new, roots=[self.root/'Downloads'], max_depth=6)
        self.assertEqual(len(matches),1)
        self.assertEqual(matches[0]['videos'],1)
        self.assertEqual(matches[0]['with_file_record'],1)
        self.assertEqual(matches[0]['path'], str(self.old.resolve()))
        self.assertNotIn(str(self.new),[r['path'] for r in matches])

    def test_recover_data_media_related_records_and_idempotence(self):
        results=recover_library(self.dest,self.old)
        self.assertEqual(results['videos_added'],1)
        self.assertEqual(results['video_files_restored'],1)
        self.assertEqual(results['bookmarks_added'],1)
        self.assertEqual(results['observations_added'],1)
        self.assertEqual(results['tasks_added'],1)
        refs=self.dest.references()
        self.assertEqual(len(refs),1)
        ref=refs[0]
        self.assertEqual(self.dest.safe_path(ref['path']).read_bytes(),self.original_bytes)
        self.assertEqual(self.dest.all('bookmark',where='reference_id=?',args=(ref['id'],))[0]['time_ms'],175000)
        self.assertEqual(self.dest.all('insight')[0]['observation'],'Spotter watches the excavator')
        self.assertEqual(self.dest.all('game_task')[0]['reference_id'],ref['id'])
        self.assertEqual(self.dest.all('game_task')[0]['insight_id'],self.dest.all('insight')[0]['id'])
        self.assertEqual(hashlib.sha256(self.source.db_path.read_bytes()).hexdigest(),self.source_sha)
        self.assertEqual(self.source.safe_path(self.ref['path']).read_bytes(),self.original_bytes)
        before=(self.dest.db_path.stat().st_size, len(list((self.new/'media').rglob('*.mp4'))))
        again=recover_library(self.dest,self.old)
        self.assertEqual(again['videos_added'],0)
        self.assertEqual(again['video_files_restored'],0)
        self.assertEqual(again['bookmarks_added'],0)
        self.assertEqual(again['tasks_added'],0)
        self.assertEqual(len(self.dest.references()),1)
        self.assertEqual(len(self.dest.all('bookmark')),1)
        self.assertEqual(len(self.dest.all('insight')),1)
        self.assertEqual(len(list((self.new/'media').rglob('*.mp4'))),before[1])

    def test_existing_target_research_and_video_never_overwritten(self):
        current=MediaLibrary(self.dest).ingest(io.BytesIO(b'\0\0\0\x18ftypisom'+b'CURRENT'*80),
                12+7*80,'new.mp4',category='local')['reference']
        self.dest.update('reference',current['id'],{'notes':'My current app research'})
        old_result=recover_library(self.dest,self.old)
        self.assertEqual(len(self.dest.references()),2)
        self.assertEqual(self.dest.one('reference',current['id'])['notes'],'My current app research')
        self.assertTrue(self.dest.media_exists(self.dest.one('reference',current['id'])))
        self.assertEqual(old_result['videos_added'],1)

    def test_old_library_still_usable_after_restore(self):
        recover_library(self.dest,self.old)
        self.assertEqual(len(self.source.references()),1)
        self.assertEqual(self.source.all('bookmark')[0]['label'],'Start at 2:55')

    def test_two_copied_legacy_libraries_do_not_duplicate_same_notes(self):
        mirror=self.root/'Documents'/'older-copy'/'Research Library'
        from shutil import copytree
        copytree(self.old,mirror)
        first=recover_library(self.dest,self.old)
        second=recover_library(self.dest,mirror)
        self.assertEqual(first['videos_added'],1)
        self.assertEqual(second['videos_added'],0)
        self.assertEqual(second['bookmarks_added'],0)
        self.assertEqual(second['observations_added'],0)
        self.assertEqual(second['tasks_added'],0)
        self.assertEqual(len(self.dest.all('bookmark')),1)
        self.assertEqual(len(self.dest.all('insight')),1)
        self.assertEqual(len(self.dest.all('game_task')),1)

    def test_no_symlink_escape_for_old_video(self):
        self.source.safe_path(self.ref['path']).unlink()
        outside=self.root/'secret.mp4';outside.write_bytes(b'not a video to read')
        self.source.safe_path(self.ref['path']).symlink_to(outside)
        result=recover_library(self.dest,self.old)
        self.assertEqual(result['video_files_restored'],0)
        self.assertEqual(result['missing_video_files'],1)
        self.assertIsNone(self.dest.references()[0]['path'])

    def test_http_scanner_and_recovery_job(self):
        # Override the discovery roots for the test; localhost request still
        # requires the UI's session token to schedule a recovery.
        import crrm.server as server_module
        original=server_module.scan_libraries
        server_module.scan_libraries=lambda current,app_dir=None,**kw:scan_libraries(current,roots=[self.root/'Downloads'],**kw)
        srv=serve(self.new)
        t=threading.Thread(target=srv.serve_forever,daemon=True);t.start()
        try:
            url='http://127.0.0.1:'+str(srv.server_port)
            with urlopen(url+'/api/recovery/sources',timeout=12) as resp:
                initial=json.load(resp)
            self.assertEqual(initial['scan']['state'],'not-started')
            req=Request(url+'/api/recovery/scan',data=b'{}',method='POST',headers={
                'Content-Type':'application/json','X-CRRM-Token':srv.token})
            with urlopen(req,timeout=12) as resp:
                self.assertEqual(resp.status,202)
            for _ in range(120):
                with urlopen(url+'/api/recovery/sources',timeout=12) as resp:
                    scan=json.load(resp)
                if scan['scan']['state'] in ('complete','failed'):break
                time.sleep(.05)
            self.assertEqual(scan['scan']['state'],'complete',scan)
            sources=scan['sources']
            self.assertEqual(len(sources),1)
            payload=json.dumps({'source_id':'all'}).encode()
            def send(token):
                req=Request(url+'/api/recovery/import',data=payload,method='POST',headers={
                    'Content-Type':'application/json','X-CRRM-Token':token})
                return urlopen(req,timeout=12)
            from urllib.error import HTTPError
            with self.assertRaises(HTTPError) as denial: send('invalid')
            self.assertEqual(denial.exception.code,400)
            with send(srv.token) as resp:
                jid=json.load(resp)['job']['id']
            for _ in range(120):
                with urlopen(url+'/api/jobs') as resp:jobs=json.load(resp)
                job=next(j for j in jobs if j['id']==jid)
                if job['state'] in ('complete','failed'):break
                time.sleep(.06)
            self.assertEqual(job['state'],'complete',job['message'])
            self.assertEqual(len(srv.store.references()),1)
        finally:
            srv.shutdown();srv.server_close();srv.pool.shutdown(wait=True,cancel_futures=True)
            t.join(3);server_module.scan_libraries=original

if __name__ == '__main__':unittest.main()
