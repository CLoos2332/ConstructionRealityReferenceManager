"""Game UI research expansion: migration, preservation, independent review and HTTP tests."""
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from urllib.parse import quote
import io, json, sqlite3, tempfile, threading, unittest, zipfile
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from crrm.storage import Store
from crrm.media import MediaLibrary
from crrm.game_ui import CATEGORIES, GameResearch
from crrm.server import serve

VIDEO=b'\x00\x00\x00\x18ftypisom'+b'example video bytes'*100
JPEG=b'\xff\xd8\xff\xe0'+b'test jpeg data'

class GameResearchTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='crrm_game_ui_')
        self.store=Store(self.tmp.name)
        self.media=MediaLibrary(self.store)
        self.first=self.media.ingest(io.BytesIO(VIDEO),len(VIDEO),'pool.mp4',category='local')['reference']
        self.second=self.media.ingest(io.BytesIO(VIDEO+b'two'),len(VIDEO)+3,'tropico.mp4',category='local')['reference']
        self.game=self.store.game_research
        self.first_frame=self.store.insert('frame',{'reference_id':self.first['id'],'time_ms':175000,'path':'frames/example1.jpg'})
        self.second_frame=self.store.insert('frame',{'reference_id':self.second['id'],'time_ms':5000,'path':'frames/example2.jpg'})
        (self.store.root/'frames'/'example1.jpg').write_bytes(JPEG)
        (self.store.root/'frames'/'example2.jpg').write_bytes(JPEG)
    def tearDown(self):self.tmp.cleanup()

    def test_categories_filter_and_shared_video_ids(self):
        self.assertIn('Game UI & HUD',CATEGORIES)
        self.game.save_profile(self.first['id'],{'source_game':'', 'categories':['Real Pool Construction'],'status':'pending'})
        self.game.save_profile(self.second['id'],{'source_game':'Tropico 6','feature':'Placement preview',
             'categories':['Game UI & HUD','Building & Placement Systems'],'status':'in-review'})
        all_videos=self.game.video_index()
        self.assertEqual({r['id'] for r in all_videos},{self.first['id'],self.second['id']})
        self.assertEqual(len(self.game.video_index(game='TROPICO',category='Game UI & HUD',feature='place',status='in-review')),1)
        self.assertEqual(len(self.game.video_index(category='Real Pool Construction')),1)
        self.assertEqual(len(self.store.references()),2)
        self.assertEqual(self.store.one('reference',self.second['id'])['sha256'],sha256(VIDEO+b'two').hexdigest())
        with self.assertRaises(ValueError):self.game.save_profile(self.second['id'],{'categories':['Fake category']})
        self.assertEqual(len(self.game.video_index(game='Tropico 6')),1)

    def test_observations_validation_and_independent_approval(self):
        o=self.game.save_observation({'reference_id':self.second['id'],'frame_id':self.second_frame['id'],
           'time_ms':5000,'classification':'toolbar','element_function':'Build preview shows invalid location',
           'effectiveness':'Clear feedback','adaptation':'Construction pad preview with clearances',
           'original_direction':'Original blueprint styling with physically meaningful clearance markers',
           'priority':5,'status':'pending','tags':['placement','clarity'],
           'annotation':{'x':0.1,'y':0.2,'w':0.5,'h':0.4},'screenshot_permission':True})
        self.assertEqual(o['annotation']['w'],.5)
        self.assertEqual(o['status'],'pending')
        self.assertEqual(o['tags'],['placement','clarity'])
        self.assertEqual(len(self.game.observations(self.second['id'])),1)
        for bad in ({'annotation':{'x':.8,'y':0,'w':.4,'h':1}}, {'frame_id':self.first_frame['id']}, {'priority':20}):
            with self.assertRaises(ValueError):self.game.save_observation({**o,**bad},o['id'])
        p=self.game.save_proposal({'observation_id':o['id'],'target_system':'Pool blueprint designer',
           'requirement':'Explain clearance violations and likely costs before placement',
           'original_design':'Unique isometric plan with neutral turquoise and amber indicators',
           'status':'pending','priority':5})
        self.assertEqual(p['status'],'pending')
        with self.assertRaises(ValueError):self.game.approve_task(p['id'])
        self.assertEqual(len(self.store.all('game_task')),0)
        p=self.game.save_proposal({**p,'status':'approved'},p['id'])
        task=self.game.approve_task(p['id'])
        self.assertEqual(task['reference_id'],self.second['id'])
        self.assertEqual(task['system'],'UI / UX')
        again=self.game.approve_task(p['id'])
        self.assertEqual(task['id'],again['id'])
        self.assertEqual(len(self.store.all('game_task')),1)

    def test_frame_comparison_and_export_permission(self):
        self.game.save_profile(self.second['id'],{'source_game':'Tropico 6','categories':['Main Menus'],'status':'pending'})
        self.game.save_profile(self.first['id'],{'source_game':'Other Game','categories':['Game UI & HUD'],'status':'pending'})
        o=self.game.save_observation({'reference_id':self.second['id'],'frame_id':self.second_frame['id'],
                'classification':'menu','time_ms':5000,'element_function':'Highlights construction costs',
                'annotation':{'x':0.2,'y':0.1,'w':0.3,'h':0.3},'screenshot_permission':True})
        self.game.save_proposal({'observation_id':o['id'],'target_system':'Construction toolbar',
              'requirement':'Show costs before building','original_design':'Use original material receipt cards',
              'status':'approved'})
        with self.assertRaises(ValueError):self.game.save_comparison({'left_frame_id':self.first_frame['id'], 'right_frame_id':self.first_frame['id'],'notes':'same'})
        c=self.game.save_comparison({'left_frame_id':self.first_frame['id'], 'right_frame_id':self.second_frame['id'],
                'notes':'Tropico actions are contextual; use a different pool-specific construction grouping'})
        self.assertIn(c['id'],[v['id'] for v in self.game.comparisons()])
        target=self.game.export_handoff(include_screenshots=True)
        with zipfile.ZipFile(target) as z:
            names=z.namelist()
            self.assertIn('approved_screenshots/'+self.second_frame['id']+'.jpg',names)
            self.assertNotIn('approved_screenshots/'+self.first_frame['id']+'.jpg',names)
            data=json.loads(z.read('game_ui_handoff_v1.json'))
            self.assertEqual(data['schema_version'],'1.0.0')
            self.assertEqual(data['approved_design_count'],1)
            self.assertEqual(data['integration'],'manual/offline')
            self.assertNotIn('C:\\UnrealProjects',z.read('game_ui_handoff_v1.json').decode())
        target=self.game.export_handoff(include_screenshots=False)
        with zipfile.ZipFile(target) as z:
            self.assertFalse(any(n.startswith('approved_screenshots/') for n in z.namelist()))

    def test_migration_idempotent_and_backup_from_v042(self):
        original_ref=self.store.one('reference',self.first['id'])
        original_hash=sha256(self.store.safe_path(original_ref['path']).read_bytes()).hexdigest()
        with self.store.connect(write=True) as con:
            con.execute('DROP TABLE research_profile')
            con.execute('PRAGMA user_version=2')
        backup=self.game.migrate()
        self.assertTrue(backup.is_file())
        with closing(sqlite3.connect(backup)) as con:
            self.assertEqual(con.execute('PRAGMA user_version').fetchone()[0],2)
            self.assertEqual(con.execute('SELECT COUNT(*) FROM reference').fetchone()[0],2)
        self.assertIsNone(self.game.migrate())
        self.assertEqual(self.store.one('reference',self.first['id']),original_ref)
        self.assertEqual(sha256(self.store.safe_path(original_ref['path']).read_bytes()).hexdigest(),original_hash)
        with self.store.connect() as con:
            self.assertEqual(con.execute('PRAGMA integrity_check').fetchone()[0],'ok')
            self.assertEqual(con.execute('PRAGMA foreign_key_check').fetchall(),[])

    def test_migration_failure_rolls_back_and_keeps_backup(self):
        import crrm.game_ui as module
        with self.store.connect(write=True) as con:
            con.execute('DROP TABLE ui_comparison')
            con.execute('PRAGMA user_version=2')
        manifest_before={r['id']:r['sha256'] for r in self.store.references()}
        with patch.object(module,'SCHEMA',module.SCHEMA+('INVALID SQL INTENDED FOR ROLLBACK',)):
            with self.assertRaises(sqlite3.OperationalError):self.game.migrate()
        with self.store.connect() as con:
            self.assertEqual(con.execute('PRAGMA user_version').fetchone()[0],2)
            self.assertIsNone(con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='ui_comparison'").fetchone())
            self.assertEqual(con.execute('PRAGMA integrity_check').fetchone()[0],'ok')
        backups=list((self.store.root/'backups').glob('research-*.sqlite3'))
        self.assertTrue(backups,'Migration failure must retain a pre-migration backup')
        self.assertEqual({r['id']:r['sha256'] for r in self.store.references()},manifest_before)
        self.game.migrate()
        with self.store.connect() as con:self.assertEqual(con.execute('PRAGMA user_version').fetchone()[0],3)

    def test_concurrent_approved_task_creation_is_idempotent(self):
        o=self.game.save_observation({'reference_id':self.second['id'],'classification':'HUD',
            'element_function':'Reports treasury levels'})
        p=self.game.save_proposal({'observation_id':o['id'],'target_system':'Finances and project budgets',
            'requirement':'Indicate available build budget','original_design':'Original estimate breakdown',
            'status':'approved'})
        with ThreadPoolExecutor(max_workers=8) as pool:
            tasks=list(pool.map(lambda _:self.game.approve_task(p['id']),range(16)))
        self.assertEqual(len({t['id'] for t in tasks}),1)
        self.assertEqual(len(self.store.all('game_task')),1)

    def test_invalid_comparison_and_no_data_loss(self):
        original=self.store.one('reference',self.first['id'])
        with self.assertRaises(ValueError):
            self.game.save_comparison({'left_frame_id':self.first_frame['id'], 'right_frame_id':'0'*32,'notes':'oops'})
        with self.assertRaises(ValueError):
            self.game.save_observation({'reference_id':self.first['id'],'classification':'toolbar','element_function':'test',
                                        'annotation':{'x':0,'y':0,'w':2,'h':.2}})
        self.assertEqual(self.store.one('reference',self.first['id']),original)
        self.assertEqual(self.game.observations(),[])

class GameResearchAPITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory(prefix='crrm_ui_http_')
        cls.server=serve(cls.tmp.name)
        cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True);cls.thread.start()
        cls.base='http://127.0.0.1:'+str(cls.server.server_port)
    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown();cls.server.server_close()
        cls.server.pool.shutdown(wait=True,cancel_futures=True)
        cls.server.recovery_pool.shutdown(wait=True,cancel_futures=True)
        cls.server.scan_pool.shutdown(wait=True,cancel_futures=True)
        cls.thread.join(3);cls.tmp.cleanup()
    def request(self,path,verb='GET',body=None,token=True):
        headers={}
        if verb!='GET' and token:headers['X-CRRM-Token']=self.server.token
        if isinstance(body,dict):body=json.dumps(body).encode();headers['Content-Type']='application/json'
        req=Request(self.base+path,data=body,method=verb,headers=headers)
        try:
            with urlopen(req,timeout=10) as rsp:return rsp.status,json.loads(rsp.read())
        except HTTPError as e:return e.code,json.loads(e.read())
    def test_local_video_upload_with_game_metadata_and_duplicate_preservation(self):
        content=VIDEO+b'upload-seeded-game-video'
        meta={'name':'game-demo.mp4','category':'local','title':'Construction interface example',
            'source_game':'Tropico 6','feature':'Building placement',
            'research_categories':['Game UI & HUD','Building & Placement Systems'],
            'rights':'Research only; permission must be checked'}
        headers={'X-CRRM-Metadata':quote(json.dumps(meta)),'X-CRRM-Token':self.server.token}
        request=Request(self.base+'/api/upload',data=content,method='POST',headers=headers)
        with urlopen(request,timeout=30) as rsp:
            result=json.loads(rsp.read())
            self.assertEqual(rsp.status,201)
        ref=result['reference']
        profile=self.server.store.game_research.profile(ref['id'])
        self.assertEqual(profile['source_game'],'Tropico 6')
        self.assertEqual(len(profile['categories']),2)
        self.assertEqual(self.server.store.safe_path(ref['path']).read_bytes(),content)
        headers['X-CRRM-Metadata']=quote(json.dumps({**meta,'source_game':'Other title'}))
        with urlopen(Request(self.base+'/api/upload',data=content,method='POST',headers=headers),timeout=30) as rsp:
            duplicate=json.loads(rsp.read());self.assertTrue(duplicate['duplicate'])
        self.assertEqual(self.server.store.game_research.profile(ref['id'])['source_game'],'Tropico 6')

    def test_api_permissions_reviews_proposals_and_export(self):
        self.assertEqual(self.request('/api/game-research/taxonomy')[0],200)
        self.assertEqual(self.request('/api/game-research/observations','POST',{},False)[0],400)
        r=self.server.store.insert('reference',{'media_type':'video','category':'local','title':'Tropico demo',
                  'original_name':'demo.mp4','status':'ready'})
        rid=r['id']
        p={'source_game':'Tropico 6','categories':['Main Menus','Game UI & HUD'],'feature':'HUD','status':'in-review'}
        self.assertEqual(self.request('/api/game-research/profile/'+rid,'POST',p)[0],200)
        self.assertEqual(self.request('/api/game-research/references?game=Tropico')[1][0]['id'],rid)
        bad={'reference_id':rid,'classification':'malicious','element_function':'hello'}
        self.assertEqual(self.request('/api/game-research/observations','POST',bad)[0],400)
        good={**bad,'classification':'HUD','time_ms':175000,'status':'pending'}
        status,o=self.request('/api/game-research/observations','POST',good)
        self.assertEqual(status,201)
        proposal={'observation_id':o['id'],'target_system':'Camera and time controls','requirement':'Responsive pause','original_design':'Custom original time widgets','status':'pending'}
        s,p=self.request('/api/game-research/proposals','POST',proposal)
        self.assertEqual(s,201)
        self.assertEqual(self.request('/api/game-research/proposals/'+p['id']+'/create-task','POST',{})[0],400)
        self.assertEqual(self.request('/api/game-research/proposals/'+p['id'],'PATCH',{**proposal,'status':'approved'})[0],200)
        self.assertEqual(self.request('/api/game-research/proposals/'+p['id']+'/create-task','POST',{})[0],201)
        status,zipmeta=self.request('/api/game-research/export','POST',{'include_screenshots':False})
        self.assertEqual(status,200)
        self.assertTrue(zipmeta['download'].startswith('/download?kind=gameui&'))
        with zipfile.ZipFile(self.server.store.root/'exports'/zipmeta['name']) as z:
            self.assertIn('game_ui_handoff_v1.json',z.namelist())
