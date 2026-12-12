"""End-to-end test of termux/bin/vault-index with stand-in exiftool / vipsthumbnail / ffmpeg.

No phone, no media tools needed:  python3 -m unittest discover tests
"""
import importlib.machinery, importlib.util, json, os, pathlib, sqlite3, subprocess, sys, tempfile, unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
TOOL = ROOT / "termux" / "bin" / "vault-index"

# Fake exiftool: answers `-json ... -@ ARGFILE` from $FAKE_EXIF (a JSON map basename -> tags),
# and `-b -Tag FILE` (RAW preview extraction) with some bytes.
FAKE_EXIFTOOL = r'''#!/usr/bin/env python3
import json, os, sys
a = sys.argv[1:]
if "-b" in a:
    sys.stdout.buffer.write(b"\xff\xd8" + b"p" * 4096); sys.exit(0)
paths = [l.strip() for l in open(a[a.index("-@") + 1]) if l.strip()]
m = json.load(open(os.environ["FAKE_EXIF"]))
print(json.dumps([dict(m.get(os.path.basename(p), {}), SourceFile=p) for p in paths]))
'''
FAKE_VIPS = r'''#!/usr/bin/env python3
import sys
a = sys.argv[1:]
out = a[a.index("-o") + 1].split("[")[0]
if "broken" in a[0]:
    sys.stderr.write("VipsForeignLoad: not a known file format\n"); sys.exit(1)
open(out, "wb").write(b"\xff\xd8thumb")
'''
# Fake vips: `vips copy SRC[thumbnail] OUT[opts]` writes a minimal JPEG whose SOF0 says 240x320
# (what an iPhone HEIC preview is), or fails for files named *nopreview*.
FAKE_VIPSCLI = r'''#!/usr/bin/env python3
import sys
a = sys.argv[1:]
if a[0] != "copy" or "nopreview" in a[1]:
    sys.stderr.write("heifload: no thumbnail\n"); sys.exit(1)
sof = b"\xff\xc0\x00\x11\x08" + (320).to_bytes(2, "big") + (240).to_bytes(2, "big") + b"\x03" + b"\x00" * 9
open(a[2].split("[")[0], "wb").write(b"\xff\xd8\xff\xe0\x00\x04\x00\x00" + sof + b"\xff\xd9")
'''
FAKE_FFMPEG = r'''#!/usr/bin/env python3
import sys
open(sys.argv[-1], "wb").write(b"\xff\xd8poster")
'''


def load(env):
    os.environ.update(env)
    ldr = importlib.machinery.SourceFileLoader("vault_index_under_test", str(TOOL))
    spec = importlib.util.spec_from_loader(ldr.name, ldr)
    mod = importlib.util.module_from_spec(spec)
    ldr.exec_module(mod)
    return mod


class VaultIndex(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = pathlib.Path(self.tmp.name)
        self.backup, self.idx, self.bin = t / "Backup", t / "index", t / "bin"
        self.bin.mkdir()
        for name, body in (("exiftool", FAKE_EXIFTOOL), ("vipsthumbnail", FAKE_VIPS), ("ffmpeg", FAKE_FFMPEG), ("vips", FAKE_VIPSCLI)):
            p = self.bin / name
            p.write_text(body)
            p.chmod(0o755)
        ic = self.backup / "iCloud-Photos" / "2023" / "11"
        gp = self.backup / "Google-Photos" / "2018" / "09"
        for d in (ic, gp, self.backup / "Google-Photos" / "_takeout", self.backup / "iCloud-Drive" / "docs",
                  self.backup / "Google-Photos" / ".gp-tmp"):
            d.mkdir(parents=True)
        (ic / "IMG_0001.HEIC").write_bytes(b"heic-bytes")
        (ic / "IMG_0001_HEVC.MOV").write_bytes(b"live-video")
        (ic / "IMG_0002.HEIC").write_bytes(b"heic-bytes")              # same bytes as IMG_0001 -> dup
        (ic / "broken.JPG").write_bytes(b"not really a jpeg")
        (ic / "IMG_nopreview.HEIC").write_bytes(b"heic without preview")   # falls back to a full decode
        (gp / "DSC_0100.NEF").write_bytes(b"nikon-raw")
        (gp / "IMG_5.jpg").write_bytes(b"google-jpeg")
        (self.backup / "iCloud-Drive" / "docs" / "notes.txt").write_text("hello")
        (self.backup / "Google-Photos" / ".gp-tmp" / "scratch.jpg").write_bytes(b"x")  # excluded like tier2-sync
        (self.backup / "Google-Photos" / "_takeout" / "t-001.jsonl").write_text(json.dumps({
            "saved_as": "Google-Photos/2018/09/IMG_5.jpg", "taken": "2018-09-10T17:41:46+00:00", "album": "Trip",
            "title": "IMG_5.jpg", "description": "sunset", "geo": {"latitude": 37.5, "longitude": -122.25},
            "people": [{"name": "A"}]}) + "\n")
        exif = {
            "IMG_0001.HEIC": {"EXIF:DateTimeOriginal": "2023:11:10 11:52:10", "EXIF:OffsetTimeOriginal": "-08:00",
                              "EXIF:Make": "Apple", "EXIF:Model": "iPhone 13 Pro", "EXIF:ISO": 160, "File:ImageWidth": 4032,
                              "File:ImageHeight": 3024, "Composite:GPSLatitude": 37.1, "Composite:GPSLongitude": -122.1,
                              "Apple:ContentIdentifier": "CID-1"},
            "IMG_0002.HEIC": {"EXIF:DateTimeOriginal": "2023:11:10 11:52:10"},
            "IMG_0001_HEVC.MOV": {"QuickTime:CreateDate": "2023:11:10 19:52:10", "Keys:ContentIdentifier": "CID-1",
                                  "QuickTime:Duration": 1.9},
            "DSC_0100.NEF": {"EXIF:DateTimeOriginal": "2018:09:12 08:00:00", "EXIF:Make": "NIKON CORPORATION",
                             "EXIF:Model": "NIKON D90"},
            "IMG_5.jpg": {"EXIF:Make": "samsung"},
        }
        (t / "exif.json").write_text(json.dumps(exif))
        self.env = {"BACKUP_ROOT": str(self.backup), "VAULT_INDEX_DIR": str(self.idx), "FAKE_EXIF": str(t / "exif.json"),
                    "PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}"}
        self._old = {k: os.environ.get(k) for k in self.env}
        self.vi = load(self.env)

    def tearDown(self):
        for k, v in self._old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self.tmp.cleanup()

    def rows(self):
        c = sqlite3.connect(self.idx / "catalog.sqlite")
        c.row_factory = sqlite3.Row
        return {r["path"]: dict(r) for r in c.execute("SELECT * FROM files")}

    def test_update_indexes_everything_with_metadata_and_thumbs(self):
        self.vi.cmd_update()
        r = self.rows()
        self.assertNotIn("Google-Photos/.gp-tmp/scratch.jpg", r)           # excluded
        self.assertIn("Google-Photos/_takeout/t-001.jsonl", r)             # non-media still catalogued
        self.assertEqual(r["iCloud-Drive/docs/notes.txt"]["kind"], "other")
        self.assertIsNone(r["iCloud-Drive/docs/notes.txt"]["thumb"])

        h = r["iCloud-Photos/2023/11/IMG_0001.HEIC"]
        self.assertEqual(h["taken_at"], "2023-11-10T11:52:10-08:00")
        self.assertEqual((h["make"], h["model"], h["iso"], h["width"]), ("Apple", "iPhone 13 Pro", 160.0, 4032))
        self.assertAlmostEqual(h["gps_lat"], 37.1)
        self.assertTrue(h["thumb"].startswith("thumbs/2023-11/") and (self.idx / h["thumb"]).exists())
        self.assertEqual(json.loads(h["exif_json"])["EXIF:Model"], "iPhone 13 Pro")   # full metadata kept
        self.assertEqual(len(h["sha256"]), 64)

        # Live Photo pairing via ContentIdentifier; video date from QuickTime CreateDate (UTC)
        v = r["iCloud-Photos/2023/11/IMG_0001_HEVC.MOV"]
        self.assertEqual(h["live_pair"], v["path"])
        self.assertEqual(v["live_pair"], h["path"])
        self.assertEqual(v["taken_at"], "2023-11-10T19:52:10+00:00")
        self.assertEqual(v["taken_src"], "quicktime")
        self.assertTrue(v["thumb"])

        self.assertEqual(r["iCloud-Photos/2023/11/IMG_0002.HEIC"]["dup_of"], "iCloud-Photos/2023/11/IMG_0001.HEIC")

        self.assertTrue(r["iCloud-Photos/2023/11/IMG_nopreview.HEIC"]["thumb"])   # full-decode fallback worked

        # RAW: thumbnail from the embedded preview
        self.assertEqual(r["Google-Photos/2018/09/DSC_0100.NEF"]["kind"], "raw")
        self.assertTrue(r["Google-Photos/2018/09/DSC_0100.NEF"]["thumb"])

        # Google sidecar fills what EXIF lacks
        g = r["Google-Photos/2018/09/IMG_5.jpg"]
        self.assertEqual((g["taken_at"], g["taken_src"]), ("2018-09-10T17:41:46+00:00", "google"))
        self.assertEqual((g["gps_lat"], g["gps_lon"]), (37.5, -122.25))
        self.assertEqual((g["description"], json.loads(g["albums"]), json.loads(g["people"])), ("sunset", ["Trip"], [{"name": "A"}]))

        # thumbnail failure is recorded, not fatal
        b = r["iCloud-Photos/2023/11/broken.JPG"]
        self.assertIsNone(b["thumb"])
        self.assertIn("not a known file format", b["thumb_err"])

    def test_second_run_is_incremental_and_never_touches_backup(self):
        before = sorted((p, p.stat().st_mtime_ns, p.read_bytes()) for p in self.backup.rglob("*") if p.is_file())
        self.vi.cmd_update()
        first = self.rows()
        self.vi.cmd_update()
        self.assertEqual({k: v["indexed_at"] for k, v in self.rows().items()}, {k: v["indexed_at"] for k, v in first.items()})
        (self.backup / "iCloud-Photos" / "2023" / "11" / "IMG_0003.HEIC").write_bytes(b"new")
        self.vi.cmd_update()
        self.assertEqual(len(self.rows()), len(first) + 1)
        after = sorted((p, p.stat().st_mtime_ns, p.read_bytes()) for p in self.backup.rglob("*") if p.is_file()
                       if p.name != "IMG_0003.HEIC")
        self.assertEqual(before, after)
        (self.backup / "iCloud-Drive" / "docs" / "notes.txt").unlink()   # e.g. a pruned snapshot
        self.vi.cmd_update()
        self.assertEqual(self.rows()["iCloud-Drive/docs/notes.txt"]["on_phone"], 0)       # kept, flagged

    def test_old_database_gets_new_columns(self):
        self.idx.mkdir()
        c = sqlite3.connect(self.idx / "catalog.sqlite")
        c.execute("CREATE TABLE files (path TEXT PRIMARY KEY, size INTEGER, mtime REAL)")
        c.commit(); c.close()
        self.vi.cmd_update()
        cols = {r[1] for r in sqlite3.connect(self.idx / "catalog.sqlite").execute("PRAGMA table_info(files)")}
        self.assertTrue({"on_phone", "exif_json", "live_pair", "s3_key"} <= cols)

    def test_mirror_packs_gzipped_catalog_and_month_zips(self):
        import gzip, types, zipfile
        self.vi.cmd_update()
        calls = []
        real = self.vi.subprocess.run
        self.vi.subprocess.run = lambda cmd, **k: calls.append(cmd) or types.SimpleNamespace(returncode=0, stderr="", stdout="")
        try:
            self.vi.cmd_mirror()
        finally:
            self.vi.subprocess.run = real
        pack = self.idx / "pack"
        self.assertEqual(sorted(p.name for p in pack.iterdir()), ["catalog.sqlite.gz", "thumbs"])
        (self.idx / "restored.sqlite").write_bytes(gzip.open(pack / "catalog.sqlite.gz").read())
        n = sqlite3.connect(self.idx / "restored.sqlite").execute("SELECT COUNT(*) FROM files").fetchone()[0]
        self.assertEqual(n, len(self.rows()))
        with zipfile.ZipFile(pack / "thumbs" / "2023-11.zip") as zf:
            self.assertTrue(all(x.endswith(".jpg") for x in zf.namelist()) and zf.namelist())
        self.assertEqual(calls[0][:4], ["rclone", "--config", self.vi.RCLONE_CONF, "copy"])
        self.assertIn("vault-index:", calls[0])

    def test_s3_listing_encrypted_and_plain(self):
        import types
        self.vi.cmd_update()
        rel = "iCloud-Photos/2023/11/IMG_0001.HEIC"
        for encrypt, remote, key in ((True, "vault:", "data/ENC/abc"), (False, "vault-plain:", "photos/" + rel)):
            item = {"Path": rel, "Size": 10, "ModTime": "2026-12-11T00:00:00Z"}
            if encrypt:
                item["EncryptedPath"] = "ENC/abc"
            calls = []
            fake = lambda cmd, **k: calls.append(cmd) or types.SimpleNamespace(returncode=0, stderr="", stdout=json.dumps([item]))
            saved = (self.vi.ENCRYPT, self.vi.ARCHIVE_REMOTE, self.vi.ARCHIVE_PREFIX, self.vi.subprocess.run)
            self.vi.ENCRYPT, self.vi.ARCHIVE_REMOTE, self.vi.ARCHIVE_PREFIX = encrypt, remote, "data/" if encrypt else "photos/"
            self.vi.subprocess.run = fake
            try:
                self.vi.cmd_s3()
            finally:
                self.vi.ENCRYPT, self.vi.ARCHIVE_REMOTE, self.vi.ARCHIVE_PREFIX, self.vi.subprocess.run = saved
            self.assertEqual(calls[0][-1], remote)
            self.assertEqual("--encrypted" in calls[0], encrypt)
            self.assertEqual(self.rows()[rel]["s3_key"], key)

    def test_plain_mode_from_config(self):
        os.environ["TIER2_ENCRYPT"] = "0"
        try:
            vi = load({})
        finally:
            del os.environ["TIER2_ENCRYPT"]
        self.assertEqual((vi.ENCRYPT, vi.ARCHIVE_REMOTE, vi.INDEX_REMOTE, vi.ARCHIVE_PREFIX),
                         (False, "vault-plain:", "vault-plain-index:", "photos/"))

    def test_jpeg_size_reads_sof(self):
        p = self.idx.parent / "x.jpg"
        subprocess.run([str(self.bin / "vips"), "copy", "a.heic[thumbnail]", str(p) + "[Q=92]"], check=True)
        self.assertEqual(self.vi.jpeg_size(str(p)), (240, 320))
        p.write_bytes(b"nope")
        self.assertIsNone(self.vi.jpeg_size(str(p)))

    def test_exif_time_parsing(self):
        p = self.vi.parse_exif_time
        self.assertEqual(p("2021:06:09 14:41:33", "-07:00"), "2021-06-09T14:41:33-07:00")
        self.assertEqual(p("2021:06:09 14:41:33Z"), "2021-06-09T14:41:33+00:00")
        self.assertEqual(p("2021:06:09 14:41:33"), "2021-06-09T14:41:33")
        self.assertIsNone(p("0000:00:00 00:00:00"))
        self.assertIsNone(p("1970:01:01 00:00:00"))
        self.assertIsNone(p(None))


if __name__ == "__main__":
    unittest.main()
