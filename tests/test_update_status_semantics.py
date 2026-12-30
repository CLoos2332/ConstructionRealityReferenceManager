"""Do not claim up-to-date unless a remote release lookup has succeeded."""
import tempfile
import unittest
from pathlib import Path
from crrm.updater import status

class UpdateStatusSemantics(unittest.TestCase):
    def test_no_online_feed_means_no_current_version_claim(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            result=status(root,'0.3.3',True)
            self.assertEqual(result['current_version'],'0.3.3')
            self.assertFalse(result['update_available'])
            self.assertFalse(result['online_check_available'])
            self.assertEqual(result['update_method'],'manual_zip')
            self.assertEqual(result['status'],'ready')

    def test_offline_repair_is_present_as_independent_escape_hatch(self):
        root = Path(__file__).resolve().parents[1]
        script = (root/'crrm/static/app.js').read_text(encoding='utf-8')
        self.assertIn('Automatic updates', script)
        self.assertIn('/api/update/start', script)
        self.assertNotIn('app-update-file', script)
        self.assertIn('api/update/status', script)
        self.assertTrue((root/'desktop/updatehelper/offline_apply.go').is_file())
