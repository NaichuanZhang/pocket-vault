"""End-to-end test of termux/bin/gphotos-import against a synthetic Takeout zip.

Runs anywhere with Python 3.8+ (no phone needed):  python3 -m unittest discover tests
"""
import json, os, pathlib, subprocess, sys, tempfile, unittest, zipfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
TOOL = ROOT / "termux" / "bin" / "gphotos-import"


def side(ts):
    return json.dumps({"title": "x", "photoTakenTime": {"timestamp": str(ts)}, "geoData": {"latitude": 1.5, "longitude": 2.5}})


class GPhotosImport(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = pathlib.Path(self.tmp.name)
        self.home, self.backup, self.dl = t / "home", t / "Backup", t / "Download"
        for d in (self.home, self.backup / "iCloud-Photos" / "2020" / "01", self.dl):
            d.mkdir(parents=True)
        # a photo that already exists in the iCloud copy -> must be skipped as duplicate
        (self.backup / "iCloud-Photos" / "2020" / "01" / "IMG_0001.HEIC").write_bytes(b"same-bytes")
        z = self.dl / "takeout-20261210T000000Z-001.zip"
        with zipfile.ZipFile(z, "w") as zf:
            base = "Takeout/Google Photos/Photos from 2021/"
            zf.writestr(base + "IMG_5.JPG", b"photo-five")
            zf.writestr(base + "IMG_5.JPG.supplemental-metadata.json", side(1620000000))  # 2021-05
            zf.writestr(base + "dup.HEIC", b"same-bytes")
            zf.writestr(base + "VID_20190704_101010.mp4", b"video")  # no sidecar -> date from name
            zf.writestr(base + "metadata.json", "{}")
        os.utime(z, (0, 0))  # old mtime = "download finished"
        self.env = dict(os.environ, HOME=str(self.home), BACKUP_ROOT=str(self.backup), GP_DOWNLOADS=str(self.dl), GP_STABLE_S="0")

    def tearDown(self):
        self.tmp.cleanup()

    def run_tool(self, *a):
        return subprocess.run([sys.executable, str(TOOL), *a], env=self.env, capture_output=True, text=True, check=True).stdout

    def test_import_dedupe_and_rerun(self):
        self.run_tool("run")
        gp = self.backup / "Google-Photos"
        self.assertEqual((gp / "2021" / "05" / "IMG_5.JPG").read_bytes(), b"photo-five")
        self.assertTrue((gp / "2019" / "07" / "VID_20190704_101010.mp4").exists())
        self.assertFalse(list(gp.rglob("dup.HEIC")), "iCloud duplicate must not be copied")
        recs = [json.loads(l) for f in (gp / "_takeout").glob("*.jsonl") for l in f.read_text().splitlines() if l]
        self.assertEqual(len(recs), 3)
        st = json.loads(self.run_tool("status"))
        self.assertTrue(any(z.get("status") == "imported" for z in st["zips"].values()))
        # the zip itself is never deleted, and a second run adds nothing
        self.assertTrue(next(self.dl.glob("takeout-*.zip")).exists())
        before = sorted(p for p in gp.rglob("*") if p.is_file())
        self.run_tool("run")
        self.assertEqual(before, sorted(p for p in gp.rglob("*") if p.is_file()))


if __name__ == "__main__":
    unittest.main()
