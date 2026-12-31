"""Compose the two existing dashboard assets from fixed local sources."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def render(asset: str) -> str:
    extra = {
        "dashboard.js": ("boot.js", "preview.js", "lab.js", "vault.js", "activity.js",
                         "manual.js", "health.js", "analysis.js"),
        "dashboard.css": ("desk.css", "lab.css"),
    }[asset]
    base = (ROOT / asset).read_text(encoding="utf-8")
    parts = [(ROOT / "desk" / name).read_text(encoding="utf-8") for name in extra]
    if asset == "dashboard.css":
        return "\n".join([base, *parts])
    boot, desk, *components = parts
    script = desk.replace("// MANUAL", "\n".join(components))
    return base + "\n;(() => {\n'use strict'\n" + boot + script + "\n})();\n"
