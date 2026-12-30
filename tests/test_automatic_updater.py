"""Fault-injection tests for automatic GitHub release checks and self-updates."""
import hashlib
import io
import json
import os
import tempfile
import time
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from zipfile import ZipFile, ZIP_DEFLATED

from crrm.auto_update import AutoUpdater, ChannelUnavailable, parse_release, RELEASE_API, StrictReleaseRedirect
from crrm.updater import FORMAT, UpdateError
from crrm.server import serve


def fixture_bytes(version='0.4.4'):
    files={'crrm/__init__.py':f"VERSION='{version}'".encode(),
           'run.py':b'print("test-only")',
           'Construction Reality Reference Manager.exe':b'MZ-FIXTURE-WINDOWS-PE'}
    stream=io.BytesIO()
    with ZipFile(stream,'w',ZIP_DEFLATED) as z:
        for name,content in files.items():z.writestr(f'ConstructionRealityReferenceManager_v{version}/'+name,content)
        z.writestr(f'ConstructionRealityReferenceManager_v{version}/release-manifest.json',json.dumps({
            'format':FORMAT,'version':version,'files':{k:hashlib.sha256(v).hexdigest() for k,v in files.items()}}))
    return stream.getvalue()


def fixture_release(data,version='0.4.4',**overrides):
    name=f'ConstructionRealityReferenceManager_v{version}_Windows_Desktop.zip'
    release={'tag_name':'v'+version,'draft':False,'prerelease':False,'assets':[{'name':name,
        'state':'uploaded','size':len(data),'digest':'sha256:'+hashlib.sha256(data).hexdigest(),
        'browser_download_url':f'https://github.com/CLoos2332/ConstructionRealityReferenceManager/releases/download/v{version}/{name}'}]}
    release.update(overrides)
    return release


def wait(manager,until=None):
    deadline=time.monotonic()+5
    while time.monotonic()<deadline:
        x=manager.snapshot()
        if x['state'] in ('ready','error','current','unavailable'):
            if until is None or x['state']==until:return x
        time.sleep(.01)
    raise AssertionError(f'Update stuck: {manager.snapshot()}')


class AutoUpdateTests(unittest.TestCase):
    def test_known_version_no_download(self):
        data=fixture_bytes('0.4.1')
        with tempfile.TemporaryDirectory() as temp:
            m=AutoUpdater(temp,'0.4.2',lambda:None,release_fetch=lambda:fixture_release(data,'0.4.1'),
                          download_open=lambda url: self.fail('should not download'))
            m.start();state=wait(m,'current')
            self.assertTrue(state['online_check_available'])
            self.assertIn('latest published',state['message'])

    def test_missing_channel_never_claims_latest(self):
        with tempfile.TemporaryDirectory() as temp:
            def no_release():raise ChannelUnavailable('No official release source')
            m=AutoUpdater(temp,'0.4.2',lambda:None,release_fetch=no_release)
            m.start();state=wait(m,'unavailable')
            self.assertFalse(state['online_check_available'])
            self.assertNotIn('up to date',state['message'].lower())

    def test_valid_release_staged_and_existing_media_preserved(self):
        data=fixture_bytes()
        with tempfile.TemporaryDirectory() as temp:
            lib=Path(temp);(lib/'media').mkdir()
            original=b'existing video content';(lib/'media'/'existing.mp4').write_bytes(original)
            backup_count=[]
            m=AutoUpdater(lib,'0.4.2',lambda:backup_count.append(True),
                  release_fetch=lambda:fixture_release(data),download_open=lambda url:io.BytesIO(data))
            m.start();state=wait(m,'ready')
            self.assertEqual(state['latest_version'],'0.4.4')
            self.assertEqual(state['progress'],100)
            self.assertEqual(len(backup_count),1)
            self.assertEqual((lib/'media'/'existing.mp4').read_bytes(),original)
            self.assertTrue((lib/'updates'/'pending.json').exists())
            self.assertFalse(list((lib/'updates').glob('auto-download-*.part')))

    def test_corrupt_bytes_rejected_without_install(self):
        data=fixture_bytes()
        with tempfile.TemporaryDirectory() as temp:
            m=AutoUpdater(temp,'0.4.2',lambda:self.fail('should not back up'),
                  release_fetch=lambda:fixture_release(data),download_open=lambda url:io.BytesIO(data[:-3]+b'xxx'))
            m.start();state=wait(m,'error')
            self.assertIn('checksum',state['message'])
            self.assertFalse((Path(temp)/'updates'/'pending.json').exists())

    def test_truncated_download_rejected(self):
        data=fixture_bytes()
        with tempfile.TemporaryDirectory() as temp:
            m=AutoUpdater(temp,'0.4.2',lambda:self.fail('should not back up'),
                  release_fetch=lambda:fixture_release(data),download_open=lambda url:io.BytesIO(data[:3]))
            m.start();state=wait(m,'error')
            self.assertIn('incomplete',state['message'])
            self.assertFalse((Path(temp)/'updates'/'pending.json').exists())

    def test_backup_failure_removes_pending(self):
        data=fixture_bytes()
        with tempfile.TemporaryDirectory() as temp:
            def fail():raise OSError('disk full')
            m=AutoUpdater(temp,'0.4.2',fail,release_fetch=lambda:fixture_release(data),download_open=lambda url:io.BytesIO(data))
            m.start();self.assertEqual(wait(m,'error')['state'],'error')
            self.assertFalse((Path(temp)/'updates'/'pending.json').exists())

    def test_metadata_rejects_wrong_owner_unsigned_zip_or_missing_digest(self):
        data=fixture_bytes();base=fixture_release(data)
        wrong=json.loads(json.dumps(base));wrong['assets'][0]['browser_download_url']=wrong['assets'][0]['browser_download_url'].replace('CLoos2332','attacker')
        nodigest=json.loads(json.dumps(base));nodigest['assets'][0]['digest']=None
        badsize=json.loads(json.dumps(base));badsize['assets'][0]['size']=0
        for payload in (wrong,nodigest,badsize):
            with self.assertRaises(UpdateError):parse_release(payload,'0.4.2')

    def test_redirect_restriction(self):
        red=StrictReleaseRedirect()
        req=Request('https://github.com/CLoos2332/ConstructionRealityReferenceManager/releases/download/v0.4.3/test.zip')
        with self.assertRaises(UpdateError):red.redirect_request(req,None,302,'found',{},'https://attacker.example/virus.zip')

    def test_parallel_start_is_single_download(self):
        data=fixture_bytes();calls=[]
        with tempfile.TemporaryDirectory() as temp:
            def opener(url):calls.append(1);time.sleep(.1);return io.BytesIO(data)
            m=AutoUpdater(temp,'0.4.2',lambda:None,release_fetch=lambda:fixture_release(data),download_open=opener)
            for _ in range(10):m.start()
            wait(m,'ready')
            self.assertEqual(len(calls),1)

    def test_api_is_authenticated_and_nonblocking(self):
        data=fixture_bytes()
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ,{'CRRM_DESKTOP_SHUTDOWN_SECRET':'dummy'}):
            server=serve(Path(temp)/'library')
            server.auto_updater._fetch=lambda:fixture_release(data)
            server.auto_updater._download_open=lambda url:io.BytesIO(data)
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            base=f'http://127.0.0.1:{server.server_port}'
            def call(path,method='GET',with_token=True):
                headers={'Content-Type':'application/json'}
                if with_token:headers['X-CRRM-Token']=server.token
                req=Request(base+path,method=method,data=b'{}' if method=='POST' else None,headers=headers)
                try:
                    with urlopen(req,timeout=5) as res:return res.status,json.loads(res.read())
                except HTTPError as exc:return exc.code,json.loads(exc.read())
            try:
                self.assertEqual(call('/api/update/start','POST',False)[0],400)
                self.assertEqual(call('/api/update/start','POST')[0],202)
                deadline=time.monotonic()+5
                while time.monotonic()<deadline:
                    _,status=call('/api/update/status')
                    if status['automatic']['state']=='ready':break
                    time.sleep(.05)
                self.assertEqual(status['automatic']['state'],'ready')
                self.assertEqual(call('/api/update/install','POST')[0],200)
                self.assertTrue(call('/api/desktop/lease')[1]['install_requested'])
                self.assertEqual(call('/api/health')[0],200)
                self.assertEqual(call('/api/update/cancel','POST')[0],200)
                self.assertFalse(call('/api/desktop/lease')[1]['install_requested'])
            finally:
                server.shutdown();server.server_close()
                server.pool.shutdown(wait=True,cancel_futures=True)
                server.scan_pool.shutdown(wait=True,cancel_futures=True)
                server.recovery_pool.shutdown(wait=True,cancel_futures=True)
                thread.join(timeout=2)


if __name__=='__main__':unittest.main()
