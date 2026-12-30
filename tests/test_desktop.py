"""Desktop supervisor contract tests. No Windows build, network or YouTube required."""
import os
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from crrm.server import serve

class DesktopSupervisorTests(unittest.TestCase):
    def test_desktop_shutdown_requires_a_one_process_secret(self):
        with tempfile.TemporaryDirectory() as data:
            with patch.dict(os.environ, {'CRRM_DESKTOP_SHUTDOWN_SECRET':'unit-test-only-not-real-secret'}):
                server=serve(data)
            thread=threading.Thread(target=server.serve_forever,daemon=True)
            thread.start()
            url=f'http://127.0.0.1:{server.server_port}/_desktop/close'
            try:
                for token in ('', 'incorrect-secret'):
                    with self.subTest(token=token):
                        request=Request(url,data=b'',method='POST',headers={'X-CRRM-Desktop-Secret':token})
                        with self.assertRaises(HTTPError) as error:
                            urlopen(request,timeout=3)
                        self.assertEqual(403,error.exception.code)
                self.assertTrue(thread.is_alive())
                request=Request(url,data=b'',method='POST',headers={'X-CRRM-Desktop-Secret':'unit-test-only-not-real-secret'})
                with urlopen(request,timeout=3) as response:
                    self.assertEqual(200,response.status)
                thread.join(timeout=3)
                self.assertFalse(thread.is_alive())
            finally:
                server.shutdown()
                server.server_close()
                server.pool.shutdown(wait=False,cancel_futures=True)

    def test_no_public_shutdown_when_launcher_is_not_running(self):
        with tempfile.TemporaryDirectory() as data:
            with patch.dict(os.environ,{},clear=True):
                server=serve(data)
            thread=threading.Thread(target=server.serve_forever,daemon=True)
            thread.start()
            try:
                request=Request(f'http://127.0.0.1:{server.server_port}/_desktop/close',data=b'',method='POST',headers={'X-CRRM-Desktop-Secret':'guess'})
                with self.assertRaises(HTTPError) as error:
                    urlopen(request,timeout=3)
                self.assertEqual(403,error.exception.code)
                self.assertTrue(thread.is_alive())
            finally:
                server.shutdown();thread.join(timeout=3)
                server.server_close();server.pool.shutdown(wait=False,cancel_futures=True)
