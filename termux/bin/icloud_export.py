"""Read-only export of iCloud Contacts, Calendar, Reminders and Notes to disk.

Runs inside the phone's Ubuntu proot (proot-distro) with pyicloud. Never writes to iCloud.
Usage: python icloud_export.py <apple_id> <session_dir> <out_dir>
"""
import datetime as dt
import json
import pathlib
import re
import sys
import time
import traceback

from pyicloud import PyiCloudService

apple_id, session_dir, out = sys.argv[1], sys.argv[2], pathlib.Path(sys.argv[3])
ONLY = set(sys.argv[4].split(",")) if len(sys.argv) > 4 else None
out.mkdir(parents=True, exist_ok=True)
api = PyiCloudService(apple_id, cookie_directory=session_dir)
summary = {"exported_at": dt.datetime.now().isoformat(timespec="seconds")}


def to_jsonable(obj):
    """Best-effort conversion of pyicloud model objects to plain JSON data."""
    if isinstance(obj, (str, int, float, bool)) or obj is None:
        return obj
    if isinstance(obj, (dt.date, dt.datetime)):
        return obj.isoformat()
    if isinstance(obj, dict):
        return {str(k): to_jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple, set)):
        return [to_jsonable(v) for v in obj]
    for attr in ("model_dump", "to_dict", "_asdict"):
        fn = getattr(obj, attr, None)
        if callable(fn):
            try:
                return to_jsonable(fn())
            except Exception:
                pass
    if hasattr(obj, "__dict__"):
        return {k: to_jsonable(v) for k, v in vars(obj).items() if not k.startswith("_")}
    return str(obj)


def save(name, data):
    path = out / name
    path.write_text(json.dumps(to_jsonable(data), ensure_ascii=False, indent=2))
    return path


def step(name, fn, attempts=6):
    for i in range(attempts):
        try:
            summary[name] = fn()
            break
        except Exception as exc:  # iCloud may answer TRY_AGAIN_LATER while indexing
            summary[name] = {"error": f"{type(exc).__name__}: {str(exc)[:300]}"}
            if "TRY_AGAIN_LATER" in str(exc) and i < attempts - 1:
                print(f"{name}: iCloud still indexing, retry {i + 1} in 60s", flush=True)
                time.sleep(60)
                continue
            traceback.print_exc()
            break
    print(f"{name}: {summary[name]}", flush=True)


def contacts():
    items = api.contacts.all or []
    save("contacts.json", items)
    return {"count": len(items)}


def calendar():
    cal = api.calendar
    cals = cal.get_calendars() if hasattr(cal, "get_calendars") else cal.calendars()
    save("calendars.json", cals)
    # Pull events in yearly windows back to 2010 and two years ahead.
    total, years = 0, {}
    for year in range(2010, dt.date.today().year + 3):
        start, end = dt.datetime(year, 1, 1), dt.datetime(year, 12, 31, 23, 59)
        events = cal.get_events(from_dt=start, to_dt=end, period="range") or []
        if events:
            save(f"calendar-events-{year}.json", events)
            years[year] = len(events)
            total += len(events)
    return {"calendars": len(cals), "events": total, "by_year": years}


def reminders():
    rem = api.reminders
    lists = list(rem.lists())
    save("reminder-lists.json", lists)
    total = {}
    for lst in lists:
        title = getattr(lst, "title", None) or getattr(lst, "id", "list")
        res = rem.list_reminders(lst, include_completed=True, results_limit=5000)
        items = res.reminders
        safe = re.sub(r"[^\w.-]+", "_", str(title))[:60]
        save(f"reminders-{safe}.json", items)
        total[str(title)] = len(items)
    return total


def notes():
    nts = api.notes
    ndir = out / "notes"
    adir = ndir / "assets"
    ndir.mkdir(exist_ok=True)
    folders = list(nts.folders())
    save("note-folders.json", folders)
    summaries = list(nts.iter_all())
    save("notes-index.json", summaries)
    ok, failed, locked = 0, [], 0
    for s in summaries:
        nid = getattr(s, "id", None) or s["id"]
        if getattr(s, "is_locked", False):
            locked += 1
            continue
        try:
            nts.export_note(nid, str(ndir), export_mode="archival", assets_dir=str(adir))
            ok += 1
        except Exception as exc:
            failed.append({"id": nid, "error": f"{type(exc).__name__}: {exc}"})
    if failed:
        save("notes-failed.json", failed)
    return {"notes": len(summaries), "exported": ok, "locked_skipped": locked, "failed": len(failed)}


for name, fn in [("contacts", contacts), ("calendar", calendar), ("reminders", reminders), ("notes", notes)]:
    if ONLY is None or name in ONLY:
        step(name, fn)
prev = out / "summary.json"
if ONLY is not None and prev.exists():
    merged = json.loads(prev.read_text())
    merged.update(summary)
    summary = merged
save("summary.json", summary)
