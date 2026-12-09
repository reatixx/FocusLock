"""
FocusLock catch-up: runs after the PC wakes from sleep and at logon (task «FocusLock catchup»).

A slot whose start time passed while the PC was asleep never runs: the scheduler skips it.
For every slot due earlier today that left no trace (no log line, no running process, not skipped):
  - late by at most MAX_LATE_MIN  -> start it now (sessions queue one after another);
  - later than that               -> do not start, write «missed» to focus.log (Claude reads it).

  pythonw catchup.py         check and act
  python  catchup.py --dry   only print what it would do
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CONFIG = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
LOG = ROOT / "focus.log"
POSTPONE = ROOT / "postpone.json"
MAX_LATE_MIN = 120
DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
DETACHED = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP


def log(msg: str) -> None:
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}\n")


def at_today(hhmm: str) -> float:
    h, m = map(int, hhmm.split(":"))
    t = time.localtime()
    return time.mktime((t.tm_year, t.tm_mon, t.tm_mday, h, m, 0, 0, 0, -1))


def due_today(slot: str, s: dict, today: dict) -> tuple[float, str] | None:
    """When the slot should have started today: the postponed time if set, else the schedule."""
    if today.get(slot):
        return at_today(today[slot]), today[slot]
    wd = DAYS[time.localtime().tm_wday]
    for e in s.get("schedule", []):
        if "daily" in e["days"] or wd in e["days"]:
            return at_today(e["time"]), e["time"]
    return None


def log_today() -> list[str]:
    day = time.strftime("%Y-%m-%d")
    try:
        lines = LOG.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    return [ln[20:] for ln in lines if ln.startswith(day)]


def running_slots() -> set[str]:
    """Slots with a live `focus.py run <slot>` process (waiting or in session)."""
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             "Get-CimInstance Win32_Process -Filter \"Name like 'python%'\" | "
             "ForEach-Object { $_.CommandLine }"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
            creationflags=0x08000000).stdout
    except Exception:
        return set()
    return set(re.findall(r"focus\.py\"?\s+run\s+(\w+)", out))


def main() -> None:
    dry = "--dry" in sys.argv
    try:
        today = json.loads(POSTPONE.read_text(encoding="utf-8")).get(time.strftime("%Y-%m-%d"), {})
    except Exception:
        today = {}
    skipped = set(today.get("_skip", []))
    msgs = log_today()
    running = running_slots()
    now = time.time()
    due = []
    for slot, s in CONFIG["slots"].items():
        d = due_today(slot, s, today)
        if not d or d[0] > now or slot in skipped or slot in running:
            continue
        trace = re.compile(rf"^(start {slot}\b|{slot}\b)")
        if any(trace.match(m) for m in msgs) or any(s["title"] in m and "Фокус-сессия" in m for m in msgs):
            continue
        due.append((d[0], d[1], slot))
    for t, hhmm, slot in sorted(due):
        late = int((now - t) // 60)
        if late <= MAX_LATE_MIN:
            text = f"{slot}: missed {hhmm} while the PC was asleep, starting now ({late} min late)"
            print(text)
            if not dry:
                log(text)
                subprocess.Popen([sys.executable, "-X", "utf8", str(ROOT / "focus.py"), "run", slot],
                                 cwd=ROOT, creationflags=DETACHED, close_fds=True)
                time.sleep(20)  # let it take the queue first, so the order follows the schedule
        else:
            text = f"{slot}: missed {hhmm} while the PC was asleep, NOT started ({late} min late > {MAX_LATE_MIN})"
            print(text)
            if not dry:
                log(text)
    if not due:
        print("nothing missed")


if __name__ == "__main__":
    main()
