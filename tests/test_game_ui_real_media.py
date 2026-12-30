"""Real locally encoded MP4 fixture; tests video import, metadata, poster and frame paths.
Never downloads external media or touches Unreal/Windows libraries.
"""
import io, shutil, subprocess, tempfile, time, unittest
from pathlib import Path
from crrm.server import serve
from crrm.media import MediaLibrary

class LocalMediaTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'FFmpeg/FFprobe missing')
    def test_actual_ffmpeg_mp4_import_and_research_profile(self):
        with tempfile.TemporaryDirectory(prefix='crrm-real-media-') as td:
            video=Path(td)/'testsource.mp4'
            subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-y','-f','lavfi','-i',
                            'color=c=teal:size=320x180:rate=15','-t','2.2','-c:v','mpeg4',
                            '-q:v','4',str(video)],check=True,capture_output=True,timeout=25)
            original=video.read_bytes()
            self.assertGreater(len(original),200)
            server=serve(Path(td)/'library')
            try:
                media=MediaLibrary(server.store)
                result=media.ingest(io.BytesIO(original),len(original),'real-fixture.mp4',category='local',metadata={
                    'title':'UI reference from local video','rights':'Local fixture, not third-party copyrighted media'})
                ref=result['reference']
                server.store.game_research.save_profile(ref['id'],{'source_game':'Original Demo',
                    'feature':'HUD','categories':['Game UI & HUD','In-Game Menus'],'status':'in-review'})
                self.assertEqual(server.store.safe_path(ref['path']).read_bytes(),original)
                job=server.process_video(ref)
                server.pool.shutdown(wait=True,cancel_futures=False)
                done=server.store.one('job',job['id'])
                self.assertEqual(done['state'],'complete',done)
                after=server.store.one('reference',ref['id'])
                self.assertTrue(after['duration_ms']>=2000,after)
                self.assertTrue((server.store.root/'thumbs'/(ref['id']+'.jpg')).is_file())
                self.assertEqual(server.store.game_research.profile(ref['id'])['source_game'],'Original Demo')
                self.assertEqual(len(server.store.references()),1)
                self.assertEqual(server.store.safe_path(after['path']).read_bytes(),original)
            finally:
                server.server_close()
                server.recovery_pool.shutdown(wait=True,cancel_futures=True)
                server.scan_pool.shutdown(wait=True,cancel_futures=True)
