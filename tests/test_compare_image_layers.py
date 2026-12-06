import importlib.util
import io
from pathlib import Path
import tarfile
import unittest

spec = importlib.util.spec_from_file_location("layers",
    Path(__file__).resolve().parents[1] / "scripts" / "compare_image_layers.py")
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

class LayerTests(unittest.TestCase):
    def layer(self, data=b"abc", mtime=1):
        f = io.BytesIO()
        with tarfile.open(fileobj=f, mode="w") as t:
            i = tarfile.TarInfo("example")
            i.size = len(data)
            i.mtime = mtime
            t.addfile(i, io.BytesIO(data))
        f.seek(0)
        with tarfile.open(fileobj=f, mode="r") as t:
            return m.layer_entries(t)

    def test_equal(self):
        self.assertEqual(m.compare([self.layer()], [self.layer()]), [])

    def test_content(self):
        r = m.compare([self.layer()], [self.layer(b"abd")])
        self.assertEqual(r[0]["counts"]["content"], 1)

    def test_metadata(self):
        r = m.compare([self.layer()], [self.layer(mtime=2)])
        self.assertEqual(r[0]["counts"]["metadata"], 1)

    def test_layer_count(self):
        r = m.compare([self.layer()], [])
        self.assertEqual(r[0]["counts"]["only_a"], 1)

    def test_order(self):
        a = [["a", "x", "y"], ["b", "x", "y"]]
        r = m.compare([a], [a[::-1]])
        self.assertTrue(r[0]["entry_order_changed"])

    def test_duplicate(self):
        a = [["a", "x", "y"]]
        r = m.compare([a], [a+a])
        self.assertEqual(r[0]["counts"]["content"], 1)
