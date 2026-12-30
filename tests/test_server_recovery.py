"""The desktop window survives a backend process restart on the same port."""
import json
import os
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.request import Request, urlopen
from crrm.server import serve
from crrm import VERSION

class DesktopRecoveryIntegrationTests(unittest.TestCase):
    def test_same_port_and_token_survive_backend_restart(self):
        with tempfile.TemporaryDirectory() as td:
            token='desktop-existing-window-session-token-for-recovery-01'
            with patch.dict(os.environ, {'CRRM_DESKTOP_UI_TOKEN': token,'CRRM_DESKTOP_SHUTDOWN_SECRET':'testdesktopsecret'}):
                first=serve(td)
                port=first.server_port
                thread=threading.Thread(target=first.serve_forever,daemon=True);thread.start()
                def fetch(method,path,data=None,headers=None):
                    req=Request(f'http://127.0.0.1:{port}'+path,data=data,method=method,headers=headers or {})
                    with urlopen(req,timeout=5) as resp:return resp.status,json.loads(resp.read())
                try:
                    self.assertEqual(first.token,token)
                    self.assertEqual(fetch('GET','/api/update/status')[1]['current_version'],VERSION)
                    self.assertEqual(fetch('POST','/api/desktop/heartbeat',b'',{'X-CRRM-Token':token})[0],200)
                finally:
                    first.shutdown();first.server_close();first.pool.shutdown(wait=True,cancel_futures=True);thread.join(3)
                replacement=serve(td,port=port)
                newthread=threading.Thread(target=replacement.serve_forever,daemon=True);newthread.start()
                try:
                    self.assertEqual(replacement.server_port,port)
                    self.assertEqual(replacement.token,token)
                    # The pre-existing UI's mutation token is STILL accepted.
                    self.assertEqual(fetch('POST','/api/desktop/heartbeat',b'',{'X-CRRM-Token':token})[0],200)
                    self.assertEqual(fetch('GET','/api/update/status')[1]['desktop_mode'],True)
                finally:
                    replacement.shutdown();replacement.server_close();replacement.pool.shutdown(wait=True,cancel_futures=True);newthread.join(3)

if __name__=='__main__':unittest.main()
