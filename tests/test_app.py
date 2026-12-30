"""Dependency-free unit and HTTP integration checks for the standalone research manager."""
from __future__ import annotations
from contextlib import closing
import base64, io, json, sqlite3, tempfile, threading, unittest, zipfile
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen

from crrm.catalog import STAGES
from crrm.export import build_exports, csv_safe, EXPORT_FORMAT, EXPORT_SCHEMA_VERSION
from crrm.media import MediaLibrary, safe_youtube_url, clean_filename
from crrm.server import serve
from crrm.storage import Store

# Valid 1 x 1 GIF, sufficient for content-header validation and SHA256 tests.
GIF = base64.b64decode('R0lGODlhAQABAAD/ACwAAAAAAQABAAACADs=')

class StorageTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='crrm_tests_')
        self.store=Store(self.temp.name)
    def tearDown(self):self.temp.cleanup()

    def test_library_structure_seed_idempotence_and_scope(self):
        self.assertGreaterEqual(len(self.store.all('stage')),16)
        self.assertGreaterEqual(len(self.store.all('activity')),6)
        config=json.loads(self.store.config_path.read_text(encoding='utf-8'))
        self.assertEqual(config['sync_to_unreal'],False)
        before=len(self.store.all('activity'))
        starter=self.store.all('activity')[0]
        self.store.update('activity',starter['id'],{'title':'Personally refined worker animation'})
        self.store.init()
        self.assertEqual(before,len(self.store.all('activity')))
        self.assertEqual(self.store.one('activity',starter['id'])['title'],'Personally refined worker animation')
        self.assertTrue((self.store.root/'exports').is_dir())
        self.assertEqual(self.store.root, Path(self.temp.name).resolve())
        with self.assertRaises(ValueError):self.store.safe_path('../outside.txt')

    def test_image_ingest_original_provenance_and_dedup(self):
        lib=MediaLibrary(self.store)
        with self.assertRaises(ValueError):lib.ingest(io.BytesIO(GIF),len(GIF),'firsthand.gif',category='personal',metadata={})
        one=lib.ingest(io.BytesIO(GIF),len(GIF),'firsthand.gif',category='personal',metadata={'confirm_personal':True,'stage_key':'equipment'})
        self.assertFalse(one['duplicate'])
        self.assertEqual(one['reference']['category'],'personal')
        self.assertEqual(one['reference']['provenance'],'user-confirmed-firsthand')
        self.assertEqual(one['reference']['stage_key'],'equipment')
        self.assertEqual(self.store.safe_path(one['reference']['path']).read_bytes(),GIF)
        two=lib.ingest(io.BytesIO(GIF),len(GIF),'other.gif',category='local')
        self.assertTrue(two['duplicate'])
        self.assertEqual(one['reference']['id'],two['reference']['id'])
        self.assertEqual(two['reference']['category'],'personal') # never reclassify silently
        with self.assertRaises(ValueError):lib.ingest(io.BytesIO(b'MZtestbad'),9,'bad.jpg',category='local')
        with self.assertRaises(ValueError):lib.ingest(io.BytesIO(GIF),len(GIF),'example.gif',category='internet')
        self.assertEqual(clean_filename(r'C:\Users\someone\Documents\image.png'),'image.png')

    def test_youtube_permitted_url_validation_and_no_download(self):
        for url in ('https://www.youtube.com/watch?v=aqz-KE-bpKQ','https://youtu.be/aqz-KE-bpKQ','https://www.youtube.com/shorts/aqz-KE-bpKQ'):
            self.assertTrue(safe_youtube_url(url))
        for url in ('http://www.youtube.com/watch?v=aqz-KE-bpKQ','https://youtube.com.evil.example/watch?v=aqz-KE-bpKQ','file:///etc/passwd','https://example.com/x','https://www.youtube.com/watch?v=bad'):
            self.assertFalse(safe_youtube_url(url))
        lib=MediaLibrary(self.store)
        meta={'source_url':'https://youtu.be/aqz-KE-bpKQ','title':'Pool construction link','rights_confirmed':True}
        a=lib.youtube_link(meta)
        self.assertEqual(a['reference']['status'],'link-only')
        self.assertIsNone(a['reference']['path'])
        self.assertEqual(lib.youtube_link(meta)['duplicate'],True)
        self.assertEqual(lib.youtube_link({**meta,'rights_confirmed':False})['duplicate'],True)

    def test_backup_export_contract_and_csv_safety(self):
        lib=MediaLibrary(self.store)
        video_bytes=b'\x00\x00\x00\x18ftypisom'+b'video_fixture'*20
        item=lib.ingest(io.BytesIO(video_bytes),len(video_bytes),'pool.mp4',category='local')['reference']
        obs=self.store.insert('insight',{'reference_id':item['id'],'category':'machinery','observation':'Excavator spotter signals stop', 'game_impact':'Wait for spotter','proposed_action':'Add AI signal', 'confidence':'observed'})
        self.store.insert('game_task',{'title':'Spotter waits','insight_id':obs['id'],'reference_id':item['id']})
        backup=self.store.backup()
        self.assertTrue(backup.is_file())
        with closing(sqlite3.connect(backup)) as con:
            self.assertEqual(con.execute('SELECT COUNT(*) FROM reference').fetchone()[0],1)
        out=build_exports(self.store)
        contract=json.loads((out/'game_reference_v1.json').read_text(encoding='utf-8'))
        self.assertEqual(contract['format'],EXPORT_FORMAT)
        self.assertEqual(contract['schema_version'],EXPORT_SCHEMA_VERSION)
        self.assertEqual(contract['integration_mode'],'manual-offline-export')
        self.assertEqual(len(contract['data']['references']),1)
        self.assertEqual(len(contract['data']['observations']),1)
        self.assertEqual(len(contract['data']['implementation_tasks']),1)
        self.assertEqual(contract['data']['references'][0]['provenance'],'unverified')
        self.assertNotIn('C:\\UnrealProjects\\PoolConstructionSimulator',json.dumps(contract))
        for file in ['research_manifest.json','worker_activities.csv','observations.csv','construction_stages.csv','game_research_brief.md']:
            self.assertTrue((out/file).is_file())
        self.assertTrue(csv_safe('=HYPERLINK("evil")').startswith("'="))
        self.assertEqual(csv_safe('ordinary'),'ordinary')

    def test_backup_preserves_bookmarks_notes_and_original_media(self):
        record=self.store.insert('reference',{
            'title':'Recorded pool excavation','category':'local','media_type':'video',
            'notes':'Verify movement and soil grading'})
        self.store.insert('bookmark',{
            'reference_id':record['id'],'time_ms':2200,'label':'Excavator bucket',
            'note':'Arm movement is important'})
        media=self.store.root/'media'/'original-footage.mp4'
        original=b'original bytes of existing footage'
        media.write_bytes(original)
        backup=self.store.backup()
        self.assertTrue(backup.is_file())
        self.assertFalse(list((self.store.root/'backups').glob('*.partial')))
        with closing(sqlite3.connect(str(backup))) as con:
            self.assertEqual(con.execute('PRAGMA quick_check').fetchone()[0],'ok')
            self.assertEqual(con.execute('SELECT note FROM bookmark').fetchone()[0],'Arm movement is important')
            self.assertEqual(con.execute('SELECT notes FROM reference WHERE id=?',(record['id'],)).fetchone()[0],'Verify movement and soil grading')
        self.assertEqual(media.read_bytes(),original)
        self.assertEqual(self.store.one('reference',record['id'])['title'],'Recorded pool excavation')

    def test_stage_research_edit_preserves_dependency_graph(self):
        s=self.store.one('stage','equipment')
        updated=self.store.update('stage','equipment',{'description':'New research note','crew':'Two techs','dependencies':['bad']},key='key')
        self.assertEqual(updated['description'],'New research note')
        self.assertEqual(updated['crew'],'Two techs')
        self.assertEqual(updated['dependencies'],s['dependencies'])

class HttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory(prefix='crrm_http_')
        cls.server=serve(cls.temp.name)
        cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True)
        cls.thread.start()
        cls.url=f'http://127.0.0.1:{cls.server.server_port}'
    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown();cls.server.server_close();cls.server.pool.shutdown(wait=True,cancel_futures=True)
        cls.thread.join(timeout=3);cls.temp.cleanup()

    def request(self,path,method='GET',data=None,headers=None,authorized=True):
        h=headers.copy() if headers else {}
        if method!='GET' and authorized:h['X-CRRM-Token']=self.server.token
        if isinstance(data,dict):data=json.dumps(data).encode('utf-8');h['Content-Type']='application/json'
        request=Request(self.url+path,data=data,method=method,headers=h)
        try:
            with urlopen(request,timeout=15) as response:
                body=response.read();return response.status,response.headers,body
        except HTTPError as exc:return exc.code,exc.headers,exc.read()

    def test_local_ui_and_http_security(self):
        status,h,body=self.request('/')
        self.assertEqual(status,200)
        self.assertIn(b'Construction Reality',body)
        self.assertIn(self.server.token.encode(),body)
        self.assertEqual(self.request('/app.js')[0],200)
        self.assertEqual(self.request('/app.css')[0],200)
        self.assertEqual(self.request('/api/health')[0],200)
        self.assertEqual(self.request('/api/backup','POST',{},authorized=False)[0],400)
        self.assertEqual(self.request('/api/backup','POST',{},headers={'Origin':'https://elsewhere.example'})[0],400)
        self.assertEqual(self.request('/api/dashboard',headers={'Host':'evil.example'})[0],400)
        self.assertEqual(self.request('/api/stages')[0],200)

    def test_import_stream_partial_range_dedup_and_archiving(self):
        meta={'name':'sample.gif','category':'personal','confirm_personal':True,'stage_key':'equipment'}
        h={'X-CRRM-Metadata':quote(json.dumps(meta))}
        status,_,data=self.request('/api/upload','POST',GIF,headers=h)
        self.assertEqual(status,201,data)
        ref=json.loads(data)['reference'];id=ref['id']
        self.assertEqual(self.request('/api/upload','POST',GIF,headers=h)[0],200)
        self.assertEqual(self.request('/media/'+id)[2],GIF)
        response=self.request('/media/'+id,headers={'Range':'bytes=0-7'})
        self.assertEqual(response[0],206)
        self.assertEqual(response[2],GIF[:8])
        status,_,detail=self.request('/api/references/'+id)
        self.assertEqual(status,200)
        self.assertEqual(json.loads(detail)['id'],id)
        a=self.request('/api/bookmarks','POST',{'reference_id':id,'time_ms':1800,'label':'Check'});self.assertEqual(a[0],201)
        a=self.request('/api/insights','POST',{'reference_id':id,'category':'worker-animation','observation':'Worker uses a spade','game_impact':'Animate movement'});self.assertEqual(a[0],201)
        insight=json.loads(a[2])
        self.assertEqual(self.request('/api/insights/'+insight['id'],'PATCH',{'status':'reviewed'})[0],200)
        self.assertEqual(self.request('/api/tasks','POST',{'reference_id':id,'insight_id':insight['id'],'title':'Animate shovel'})[0],201)
        self.assertEqual(self.request('/api/references/'+id,'PATCH',{'archived':1})[0],200)
        visible=json.loads(self.request('/api/references')[2]);self.assertFalse(any(r['id']==id for r in visible))
        archived=json.loads(self.request('/api/references?archived=1')[2]);self.assertTrue(any(r['id']==id for r in archived))
        self.assertEqual(self.request('/api/references/'+id,'PATCH',{'archived':0})[0],200)

    def test_stage_edit_and_downloadable_export(self):
        status,_,data=self.request('/api/stages/equipment','PATCH',{'description':'Personal source should drive the equipment pad scene'})
        self.assertEqual(status,200,data)
        self.assertIn(b'Personal source',data)
        status,_,data=self.request('/api/stages/../../etc','PATCH',{'title':'bad'})
        self.assertEqual(status,400)
        status,_,data=self.request('/api/export','POST',{})
        self.assertEqual(status,200,data)
        res=json.loads(data)
        status,_,body=self.request(res['download'])
        self.assertEqual(status,200)
        with zipfile.ZipFile(io.BytesIO(body)) as z:
            names=z.namelist()
            self.assertIn('game_reference_v1.json',names)
            data=json.loads(z.read('game_reference_v1.json'))
            self.assertEqual(data['schema_version'],'1.0.0')
            self.assertIn('reference_index.csv',names)
        status,_,data=self.request('/api/backup','POST',{})
        self.assertEqual(status,200)
        self.assertTrue(self.request(json.loads(data)['download'])[0]==200)

if __name__=='__main__':unittest.main()
