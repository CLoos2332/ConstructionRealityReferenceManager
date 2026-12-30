"""Release packages must never distribute private research or signing materials."""
from __future__ import annotations
import json
from pathlib import Path
import tempfile
import unittest
import zipfile
from tools.package_release import make_release
from crrm.updater import validate_zip

class ReleasePackagePrivacyTests(unittest.TestCase):
    def test_private_media_databases_and_signing_files_are_excluded(self):
        with tempfile.TemporaryDirectory(prefix="crrm-package-privacy-") as tmp:
            root = Path(tmp) / "source"
            for file, content in {
                "Construction Reality Reference Manager.exe": b"fake executable",
                "CRRM Update Helper.exe": b"fake helper",
                "CRRM Offline Repair.exe": b"fake offline helper",
                "run.py": b"print('test')",
                "crrm/__init__.py": b"VERSION = '0.4.3'",
                "assets/ConstructionReality.ico": b"image placeholder",
                "assets/personal-video.mp4": b"PRIVATE VIDEO",
                "assets/private-signing.pfx": b"PRIVATE KEY",
                "tests/research.sqlite3": b"PRIVATE DATABASE",
                "docs/crash.log": b"PRIVATE LOG",
                "docs/backups/stored-notes.txt": b"PRIVATE NOTES",
                "tools/.env": b"PRIVATE ENV",
            }.items():
                path = root / file
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(content)
            output = Path(tmp) / "release.zip"
            make_release(root, output, "0.4.3")
            details = validate_zip(output, "0.4.2")
            self.assertEqual(details["version"], "0.4.3")
            with zipfile.ZipFile(output) as z:
                names = [n.lower() for n in z.namelist()]
            self.assertTrue(any(n.endswith("/run.py") for n in names))
            for banned in ["personal-video.mp4","private-signing.pfx","research.sqlite3",
                           "crash.log","stored-notes.txt","/.env"]:
                self.assertFalse(any(banned in name for name in names), banned)

if __name__ == "__main__":
    unittest.main()
