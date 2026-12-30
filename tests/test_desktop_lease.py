"""Desktop service heartbeat and authentication remain stable across failed downloads."""
import json
import tempfile
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request,urlopen
from crrm.server import serve

class LeaseTests(unittest.TestCase):
    def test_authenticated_lease_tracks_browser_without_browser_process_pid(self):
        with tempfile.TemporaryDirectory(prefix='crrm_desktop_lease_') as tmp:
            server=serve(tmp)
            thread=threading.Thread(target=server.serve_forever,daemon=True)
            thread.start()
            base=f'http://127.0.0.1:{server.server_port}'
            def request(path,method='GET',token=None):
                headers={'X-CRRM-Token':token} if token else {}
                try:
                    with urlopen(Request(base+path,method=method,headers=headers),timeout=4) as result:
                        return result.status,json.load(result)
                except HTTPError as err:
                    return err.code,json.load(err)
            try:
                self.assertEqual(request('/api/desktop/lease')[1]['seen'],False)
                self.assertEqual(request('/api/desktop/heartbeat','POST')[0],400)
                self.assertEqual(request('/api/desktop/closing','POST')[0],400)
                for i in range(3):
                    code,result=request('/api/desktop/heartbeat','POST',server.token)
                    self.assertEqual(code,200)
                    self.assertTrue(result['ok'])
                code,lease=request('/api/desktop/lease')
                self.assertEqual(code,200)
                self.assertTrue(lease['seen'])
                self.assertGreaterEqual(lease['count'],3)
                self.assertLess(lease['idle_ms'],3000)
                self.assertEqual(lease['closing'],False)
                request('/api/desktop/closing','POST',server.token)
                self.assertTrue(request('/api/desktop/lease')[1]['closing'])
                request('/api/desktop/heartbeat','POST',server.token)
                self.assertFalse(request('/api/desktop/lease')[1]['closing'])
                self.assertEqual(request('/api/health')[1]['ok'],True)
            finally:
                server.shutdown()
                server.server_close()
                server.pool.shutdown(wait=True,cancel_futures=True)
                thread.join(3)

if __name__=='__main__':unittest.main()
