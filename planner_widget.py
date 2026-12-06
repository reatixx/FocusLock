"""Desktop widget: today's FocusLock sessions and «Начать в …» to move one for today.

`pythonw planner_widget.py`. Borderless, drag with the left mouse button, right click closes.
Writes postpone.json the same way as `focus.py postpone slot HH:MM`; a waiting session
re-reads that file, so the time can be changed several times. A session can only be moved
later than its scheduled time (the scheduled task is what starts it).
"""
import ctypes
import datetime as dt
import json
import re
import tkinter as tk
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CONFIG = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
POSTPONE = ROOT / "postpone.json"
LOG = ROOT / "focus.log"
POS_FILE = ROOT / "planner_pos.json"

BG, FG, DIM, ACCENT, BTN = "#16181d", "#e8e6e3", "#7d8590", "#d9a066", "#2c313a"
FONT = "Segoe UI"
STEP = 15  # minutes per click


def _read(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def today_slots() -> list[dict]:
    now = dt.datetime.now()
    day, wd = now.strftime("%Y-%m-%d"), now.strftime("%A")
    moved = _read(POSTPONE).get(day, {})
    try:
        log = LOG.read_text(encoding="utf-8", errors="replace")
    except OSError:
        log = ""
    out = []
    for key, s in CONFIG["slots"].items():
        for sch in s.get("schedule", []):
            if "daily" in sch["days"] or wd in sch["days"]:
                # starts before 06:00 belong to yesterday's evening session moved past midnight
                started = re.search(rf"^{day} (0[6-9]|1\d|2[0-3]):\S+ start {re.escape(key)}$",
                                    log, re.M) is not None
                out.append({"key": key, "title": s["title"], "base": sch["time"],
                            "time": moved.get(key, sch["time"]), "minutes": s.get("minutes"),
                            "done": started})
    return sorted(out, key=lambda r: r["time"])


def save_postpone(slot: str, hhmm: str) -> None:
    data = _read(POSTPONE)
    today = dt.date.today().isoformat()
    data = {d: v for d, v in data.items() if d >= today}
    data.setdefault(today, {})[slot] = hhmm
    POSTPONE.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def shift(hhmm: str, minutes: int) -> str:
    h, m = map(int, hhmm.split(":"))
    t = (h * 60 + m + minutes) % (24 * 60)
    return f"{t // 60:02d}:{t % 60:02d}"


def mins(hhmm: str) -> int:
    h, m = map(int, hhmm.split(":"))
    return h * 60 + m


class Planner(tk.Tk):
    def __init__(self):
        super().__init__()
        self.overrideredirect(True)
        self.attributes("-alpha", 0.93)
        self.configure(bg=BG)
        self.frame = tk.Frame(self, bg=BG, padx=12, pady=10)
        self.frame.pack(fill="both", expand=True)
        self.choice: dict[str, str] = {}   # slot -> time picked in the widget, not saved yet
        x, y = self._load_pos()
        self.geometry(f"+{x}+{y}")
        for w in (self, self.frame):
            w.bind("<ButtonPress-1>", self._start_drag)
            w.bind("<B1-Motion>", self._drag)
            w.bind("<ButtonRelease-1>", lambda e: self._save_pos())
            w.bind("<Button-3>", lambda e: self.destroy())
        self.render()
        self.after(30_000, self._tick)
        self.after(50, self._pin)

    # --- desktop layer: no taskbar button, stays under normal windows ------
    def _pin(self):
        u = ctypes.windll.user32
        self.hwnd = u.GetParent(self.winfo_id()) or self.winfo_id()
        style = u.GetWindowLongW(self.hwnd, -20)
        u.SetWindowLongW(self.hwnd, -20, (style | 0x80) & ~0x40000)  # TOOLWINDOW, no APPWINDOW
        self._to_bottom()

    def _to_bottom(self):
        if not self.focus_displayof():
            ctypes.windll.user32.SetWindowPos(self.hwnd, 1, 0, 0, 0, 0, 0x13)
        self.after(1500, self._to_bottom)

    def _load_pos(self):
        p = _read(POS_FILE)
        return p.get("x", self.winfo_screenwidth() - 340), p.get("y", 650)

    def _save_pos(self):
        POS_FILE.write_text(json.dumps({"x": self.winfo_x(), "y": self.winfo_y()}), encoding="utf-8")

    def _start_drag(self, e):
        self._dx, self._dy = e.x_root - self.winfo_x(), e.y_root - self.winfo_y()

    def _drag(self, e):
        self.geometry(f"+{e.x_root - self._dx}+{e.y_root - self._dy}")

    # --- content ------------------------------------------------------------
    def render(self):
        for w in self.frame.winfo_children():
            w.destroy()
        tk.Label(self.frame, text="FocusLock · сегодня", bg=BG, fg=DIM, font=(FONT, 9)).grid(
            row=0, column=0, columnspan=5, sticky="w", pady=(0, 6))
        now = dt.datetime.now().hour * 60 + dt.datetime.now().minute
        slots = today_slots()
        if not slots:
            tk.Label(self.frame, text="сегодня сессий нет", bg=BG, fg=DIM, font=(FONT, 10)).grid(row=1, column=0)
        for i, s in enumerate(slots, start=1):
            key = s["key"]
            title = s["title"].split(" (")[0]
            tk.Label(self.frame, text=title, bg=BG, fg=DIM if s["done"] else FG, font=(FONT, 10),
                     anchor="w", width=16).grid(row=i, column=0, sticky="w", pady=2)
            if s["done"]:
                tk.Label(self.frame, text=f"{s['time']}  ✓ было", bg=BG, fg=DIM,
                         font=(FONT, 10)).grid(row=i, column=1, columnspan=4, sticky="w")
                self.choice.pop(key, None)
                continue
            pick = self.choice.get(key, s["time"])
            moved = s["time"] != s["base"]
            tk.Button(self.frame, text="−", command=lambda k=key, s=s: self.step(k, s, -STEP),
                      **self._btn()).grid(row=i, column=1)
            tk.Label(self.frame, text=pick, bg=BG, fg=ACCENT if pick != s["time"] else FG,
                     font=(FONT, 12, "bold"), width=5).grid(row=i, column=2)
            tk.Button(self.frame, text="+", command=lambda k=key, s=s: self.step(k, s, STEP),
                      **self._btn()).grid(row=i, column=3)
            late = mins(pick) < now and mins(pick) >= mins(s["base"])
            b = tk.Button(self.frame, text=f"Начать в {pick}", command=lambda k=key, p=pick: self.apply(k, p),
                          **self._btn(bold=True))
            b.grid(row=i, column=4, padx=(6, 0))
            if pick == s["time"] or late:
                b.configure(state="disabled")
            note = f"по плану {s['base']}" if moved else ""
            if note:
                tk.Label(self.frame, text=note, bg=BG, fg=DIM, font=(FONT, 8)).grid(
                    row=i, column=5, sticky="w", padx=(6, 0))

    def _tick(self):
        if not self.choice:   # don't reset a time the user is picking right now
            self.render()
        self.after(30_000, self._tick)

    @staticmethod
    def _btn(bold=False):
        return dict(bg=BTN, fg=FG, activebackground=ACCENT, activeforeground=BG, relief="flat", bd=0,
                    font=(FONT, 9, "bold" if bold else "normal"), padx=7, pady=1, cursor="hand2")

    def step(self, key: str, s: dict, delta: int):
        new = shift(self.choice.get(key, s["time"]), delta)
        if mins(new) < mins(s["base"]):   # earlier than the scheduled time is not possible
            new = s["base"]
        self.choice[key] = new
        self.render()

    def apply(self, key: str, hhmm: str):
        save_postpone(key, hhmm)
        self.choice.pop(key, None)
        self.render()


if __name__ == "__main__":
    Planner().mainloop()
