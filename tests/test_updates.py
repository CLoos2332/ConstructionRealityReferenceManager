"""Self-update safety, application separation, staging and authenticated API tests."""
import hashlib
import io
import json
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from zipfile import ZipFile, ZIP_DEFLATED

from crrm.updater import FORMAT, UpdateError, safe_relative, stage_archive, status, validate_zip
from crrm.server import serve


def make_release(path, version='0.3.4', replace=None):
    files={'crrm/__init__.py':b"VERSION = '0.3.4'\n",'run.py':b'print("updated")',
           'Construction Reality Reference Manager.exe':b'MZ fake exe fixture'}
    if replace: files.update(replace)
    prefix=f'ConstructionRealityReferenceManager_v{version}/'
    with ZipFile(path,'w',ZIP_DEFLATED) as z:
        for name,contents in files.items():z.writestr(prefix+name,contents)
        z.writestr(prefix+'release-manifest.json',json.dumps({'format':FORMAT,'version':version,
           'files':{k:hashlib.sha256(v).hexdigest() for k,v in files.items()}}))
    return Path(path).read_bytes()


class UpdateSafetyTests(unittest.TestCase):
    def test_path_traversal_and_device_names_rejected(self):
        for bad in ['../run.py','crrm/../server.py','Research Library/research.sqlite3',
                    'crrm\\file.py','crrm/NUL.txt','C:/evil','crrm/__pycache__/bad','README.md/sub']:
            with self.subTest(bad=bad),self.assertRaises(UpdateError):safe_relative(bad)
        self.assertEqual(safe_relative('crrm/updater.py'),'crrm/updater.py')

    def test_version_manifest_and_hashes(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'release.zip'
            data=make_release(path)
            report=validate_zip(path,'0.3.3')
            self.assertEqual(report['version'],'0.3.4')
            self.assertEqual(report['files_count'],3)
            with self.assertRaises(UpdateError):validate_zip(path,'0.3.4')
            # Replace one archived payload while retaining the original signed-by-checksum manifest.
            with ZipFile(path) as original:
                contents={name:original.read(name) for name in original.namelist()}
            with ZipFile(path,'w',ZIP_DEFLATED) as modified:
                for name,payload in contents.items():
                    if name.endswith('/run.py'):payload=b'malicious tamper'
                    modified.writestr(name,payload)
            with self.assertRaises(UpdateError):validate_zip(path,'0.3.3')

    def test_stage_keeps_research_db_and_declines_older_release(self):
        with tempfile.TemporaryDirectory() as tmp:
            library=Path(tmp)/'Research Library';library.mkdir()
            (library/'research.sqlite3').write_bytes(b'untouched demo data')
            archive=Path(tmp)/'new.zip';data=make_release(archive)
            result=stage_archive(io.BytesIO(data),len(data),library,'0.3.3')
            self.assertEqual(result['version'],'0.3.4')
            self.assertTrue((library/'updates'/'pending.json').is_file())
            self.assertEqual((library/'research.sqlite3').read_bytes(),b'untouched demo data')
            with self.assertRaises(UpdateError):stage_archive(io.BytesIO(data),len(data),library,'0.3.4')
            self.assertEqual(status(library,'0.3.3',True)['pending_version'],'0.3.4')

class UpdateHttpTests(unittest.TestCase):
    def test_desktop_only_update_requires_token_and_backs_up_db(self):
        with tempfile.TemporaryDirectory() as tmp:
            archive=Path(tmp)/'release.zip';data=make_release(archive,version='0.9.9')
            with patch.dict(os.environ,{'CRRM_DESKTOP_SHUTDOWN_SECRET':'test-secret'}):
                server=serve(str(Path(tmp)/'library'))
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            url=f'http://127.0.0.1:{server.server_port}'
            def call(method,path,data=None,headers=None):
                req=Request(url+path,data=data,method=method,headers=headers or {})
                try:
                    with urlopen(req,timeout=12) as r:return r.status,json.loads(r.read())
                except HTTPError as e:return e.code,json.loads(e.read())
            try:
                self.assertFalse(call('GET','/api/update/status')[1]['update_available'])
                self.assertEqual(call('POST','/api/update/upload',data,{'Content-Type':'application/zip'})[0],400)
                ok,body=call('POST','/api/update/upload',data,{'Content-Type':'application/zip','X-CRRM-Token':server.token})
                self.assertEqual(ok,201)
                self.assertEqual(body['version'],'0.9.9')
                self.assertTrue((server.store.root/'backups'/body['sqlite_backup']).is_file())
                self.assertEqual(call('GET','/api/update/status')[1]['pending_version'],'0.9.9')
                self.assertEqual(call('POST','/api/update/cancel',b'{}',{'Content-Type':'application/json','X-CRRM-Token':server.token})[0],200)
                self.assertFalse(call('GET','/api/update/status')[1]['update_available'])
            finally:
                server.shutdown();server.server_close();server.pool.shutdown(wait=True,cancel_futures=True);thread.join(timeout=2)
