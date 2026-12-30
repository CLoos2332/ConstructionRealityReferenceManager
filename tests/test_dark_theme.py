"""Guarantee shipped dark theme is served by the real HTTP app."""
import tempfile
import unittest
from pathlib import Path
from crrm.server import serve
from crrm import VERSION
from urllib.request import urlopen

class DarkThemeHTTPTest(unittest.TestCase):
    def test_index_and_stylesheet_are_local_and_dark(self):
        with tempfile.TemporaryDirectory() as tmp:
            server=serve(Path(tmp)/'Research Library')
            try:
                base=f'http://127.0.0.1:{server.server_port}'
                # urllib can request resources before serve_forever if handle_request runs in thread
                import threading
                worker=threading.Thread(target=server.serve_forever,daemon=True)
                worker.start()
                try:
                    with urlopen(base+'/',timeout=5) as r:
                        html=r.read().decode()
                    self.assertIn('href="/dark.css"',html)
                    self.assertIn('v'+VERSION,html)
                    with urlopen(base+'/dark.css',timeout=5) as r:
                        css=r.read().decode()
                        self.assertIn('text/css',r.headers['Content-Type'])
                    self.assertIn('--paper:#0c1422',css)
                    self.assertIn('max-width:1100px',css)
                    self.assertIn('.quick-youtube',css)
                    self.assertIn('.modal',css)
                finally:
                    server.shutdown()
                    worker.join(timeout=3)
            finally:
                server.server_close()
                server.pool.shutdown(wait=True,cancel_futures=True)
