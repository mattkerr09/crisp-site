#!/usr/bin/env python3
"""Check the vendor licence rule on a temporary site."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import shipped_comments


NOTE = b"// note\r\nvar value = 1;\r\n"
VENDOR_FILE = "tools/x/vendor/example/runtime.js"
APP_FILE = "tools/x/app.js"


class ShippedCommentsVendorTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(prefix="shipped-comments-vendor-")
        self.addCleanup(temp.cleanup)
        self.site = Path(temp.name)

    def create(self, relative, data=NOTE):
        path = self.site / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def scan(self, *, write, expected):
        output = StringIO()
        with patch.object(shipped_comments, "SITE", self.site), redirect_stdout(output):
            result = shipped_comments.run(write=write)
        self.assertEqual(result, expected, output.getvalue())
        return output.getvalue()

    def test_licensed_packages_are_skipped(self):
        self.create(VENDOR_FILE)
        self.create("tools/x/vendor/example/LICENSE", b"Licence\n")
        for index, name in enumerate(("LICENSE.txt", "LICENSE.md", "COPYING")):
            package = f"tools/x/vendor/library{index}"
            self.create(f"{package}/{name}", b"Licence\n")
            self.create(f"{package}/dist/runtime.js")
        output = self.scan(write=False, expected=0)
        self.assertEqual(output.splitlines().count("shipped comments: skipped 4 licensed vendor files"), 1)

    def test_vendor_needs_a_licence_file_at_the_package_root(self):
        self.create(VENDOR_FILE)
        self.create("tools/x/vendor/LICENSE", b"Licence at the wrong level\n")
        self.create("tools/x/vendor/example/docs/LICENSE", b"Licence at the wrong level\n")
        (self.site / "tools/x/vendor/example/COPYING").mkdir()
        output = self.scan(write=False, expected=1)
        self.assertIn(f"{VENDOR_FILE}: '// note'", output)

    def test_first_party_comments_still_fail(self):
        self.create(VENDOR_FILE)
        self.create("tools/x/vendor/example/LICENSE", b"Licence\n")
        self.create(APP_FILE)
        output = self.scan(write=False, expected=1)
        self.assertIn(f"{APP_FILE}: '// note'", output)
        self.assertNotIn(VENDOR_FILE, output)

    def test_write_preserves_vendor_bytes(self):
        vendor = self.create(VENDOR_FILE)
        self.create("tools/x/vendor/example/LICENSE", b"Licence\n")
        app = self.create(APP_FILE)
        self.scan(write=True, expected=0)
        self.assertEqual(vendor.read_bytes(), NOTE)
        self.assertEqual(app.read_bytes(), b"var value = 1;\n")


if __name__ == "__main__":
    unittest.main()
