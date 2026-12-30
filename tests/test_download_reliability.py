"""Regression: failed acquisition is a job error, never a dropped local API or false download."""
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.request import Request,urlopen

from crrm.server import serve

URL='https://www.youtube.com/watch?v=eWRv_AfR8FQ&t=175s'

class BackgroundFailureTests(unittest.TestCase):
    def test_failed_download_preserves_backend_and_link_and_can_retry(self):
        with tempfile.TemporaryDirectory(prefix='crrm_failure_recovery_') as tmp:
            server=serve(tmp)
            worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
            base=f'http://127.0.0.1:{server.server_port}'
            def call(url,method='GET',body=None):
                req=Request(base+url,method=method,data=None if body is None else json.dumps(body).encode(),
                            headers={'X-CRRM-Token':server.token,'Content-Type':'application/json'})
                with urlopen(req,timeout=10) as response:
                    return response.status,json.load(response)
            try:
                with patch('crrm.server.run_download_isolated',side_effect=RuntimeError('YouTube unavailable in test (offline fixture)')):
                    code,queued=call('/api/youtube/download','POST',{'source_url':URL})
                    self.assertEqual(code,202)
                    refid=queued['reference']['id'];jobid=queued['job']['id']
                    for _ in range(100):
                        job=server.store.one('job',jobid)
                        if job['state'] in ('complete','failed','cancelled'):break
                        time.sleep(.04)
                    self.assertEqual(job['state'],'failed',job)
                    self.assertIn('YouTube unavailable',job['message'])
                    self.assertEqual(server.store.one('reference',refid)['status'],'download-failed')
                    self.assertEqual(server.store.one('reference',refid)['bytes'],0)
                    self.assertIsNone(server.store.one('reference',refid)['path'])
                    self.assertTrue(worker.is_alive(),'Background exception must not kill API backend')
                    # Multiple subsequent requests succeed; not 'Failed to fetch'.
                    for _ in range(12):
                        self.assertEqual(call('/api/health')[1]['ok'],True)
                        self.assertEqual(call('/api/jobs')[0],200)
                    # Retry reuses the same reference and preserves the bookmarked source time.
                    _,retry=call('/api/youtube/download','POST',{'source_url':URL})
                    self.assertEqual(retry['reference']['id'],refid)
                    self.assertEqual(len(server.store.all('bookmark',where='reference_id=?',args=(refid,))),1)
                    for _ in range(100):
                        state=server.store.one('job',retry['job']['id'])['state']
                        if state in ('complete','failed','cancelled'):break
                        time.sleep(.04)
                    self.assertEqual(state,'failed')
            finally:
                server.shutdown();server.server_close();server.pool.shutdown(wait=True,cancel_futures=True)
                worker.join(timeout=3)

if __name__=='__main__': unittest.main()
