"""Prevent accidental public release or malformed review-only workflow changes."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "windows-exe.yml"

class ReleaseWorkflowSafetyTests(unittest.TestCase):
    def test_manual_only_approval_requires_main_and_both_confirmations(self):
        text = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("workflow_dispatch:", text)
        self.assertNotIn("\n  push:", text)
        self.assertNotIn("\n  pull_request:", text)
        self.assertIn("github.ref == 'refs/heads/main'", text)
        self.assertIn("inputs.publish_release == true", text)
        self.assertIn("inputs.acknowledge_unsigned_windows_warning == true", text)
        self.assertIn("Refusing overwrite", text)

    def test_complete_single_release_after_checks_and_no_duplicate_sections(self):
        text = WORKFLOW.read_text(encoding="utf-8")
        self.assertEqual(text.count("      - name: FFmpeg test prerequisite"), 1)
        self.assertEqual(text.count("      - name: Build native Windows launchers"), 1)
        self.assertEqual(text.count("      - name: Publish only explicitly owner-approved"), 1)
        self.assertEqual(text.count("gh release create $tag $zip"), 1)
        self.assertIn("'-notmatch' ", text.replace("$v -notmatch", "'-notmatch' "))
        self.assertIn("Confirm approved main branch, source version and release notes", text)
        self.assertLess(text.index("python -m unittest discover"), text.index("gh release create"))
        self.assertLess(text.index("TestRealReleaseUpgradesWithoutTouchingOldLibrary"), text.index("gh release create"))
        self.assertLess(text.index("throw 'Failed to create approved version tag'"), text.index("gh release create"))

if __name__ == "__main__":
    unittest.main()
