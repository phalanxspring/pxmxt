"""Publish only validated, closed-session aggregates. Run privately after the close."""
from datetime import date, datetime, timedelta, timezone
import json
import os
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile

from app.services import shadow_dashboard as ui
from review.shadow_scorecard import build, interval, require


def aggregate(days):
    output = {}
    for day, source in sorted(days.items()):
        rows = output[day] = {}
        for key in ui.KEYS:
            item = source.get(key) or source.get(key.split()[0]) or {"status": source.get("gap", "evidence gap")}
            if "n" in item:
                rows[key] = {k: item.get(k) for k in ("n", "original", "alternative", "stress")}
            else:
                rows[key] = {"status": item["status"]}
    progress = {}
    for key in ui.KEYS:
        window = [d[key] for d in list(output.values())[-ui.WINDOW:]]
        matched = [r for r in window if "n" in r]
        vol = key == "QQQ volatility"
        bounds = interval([round((r["alternative"]-r["original"])*(-1 if vol else 1), 4)
                           for r in matched])
        rows = [ui.Result(**r) if "n" in r else ui.Gap(**r) for r in window]
        progress[key] = ui.assess(rows, key, bounds[0] if bounds else None)
    return ui.Card(days=output, progress=progress).checked()


def publish(end, now):
    root = Path.home()
    start = max(date(2026, 12, 30), end-timedelta(days=365))
    data = build(root/".local/share/pxmxt-shadow/results", root/"Downloads/QQQ-close-replay",
                 start, end, now)
    require(str(end) in data["days"])
    result = aggregate(data["days"])
    ui.FILE.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    previous = ui.load()
    if previous and max(previous["days"], default="") > str(end):
        raise ValueError("refuse older report")
    with NamedTemporaryFile(mode="w", dir=ui.FILE.parent, delete=False) as temp:
        json.dump(result, temp, allow_nan=False, separators=(",", ":"))
    os.replace(temp.name, ui.FILE)


if __name__ == "__main__":
    publish(date.fromisoformat(sys.argv[1]), datetime.now(timezone.utc))
