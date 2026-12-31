from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from tools import package_assistant as package


class ReleasePackageTests(unittest.TestCase):
    def test_reused_runtime_always_gets_current_application(self):
        with TemporaryDirectory() as folder:
            build = Path(folder)
            runtime = build / "runtime.zip"
            output = build / "app.zip"
            manifest = (package.ROOT / "windows/launcher.manifest").read_bytes()
            (build / "Assistant.exe").write_bytes(manifest)
            with ZipFile(runtime, "w") as archive:
                archive.writestr("MHXY/python/python.exe", b"test runtime")
            original = runtime.read_bytes()
            with patch.multiple(package, BUILD=build, RUNTIME=runtime, OUTPUT=output), redirect_stdout(StringIO()):
                package.build(reuse_runtime=True)
                package.build(reuse_runtime=True)
            self.assertEqual(runtime.read_bytes(), original)
            with ZipFile(output) as archive:
                self.assertEqual(len(archive.namelist()), len(set(archive.namelist())))
                self.assertEqual(archive.read("MHXY/python/python.exe"), b"test runtime")
                for name in ("windows/VERSION", "mhxy/desktop.py", "app.pyw", "mhxy/disha.npz"):
                    self.assertEqual(archive.read("MHXY/" + name), (package.ROOT / name).read_bytes())
                self.assertNotIn("MHXY/smoke.py", archive.namelist())
