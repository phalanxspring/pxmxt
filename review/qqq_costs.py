"""Embed a local aggregate audit in the offline execution viewer."""
import json
from pathlib import Path
import sys


def render(report):
    safe = json.dumps(report, allow_nan=False).replace("<", "\\u003c")
    return Path(__file__).with_suffix(".html").read_text().replace("__REPORT__", safe)


if __name__ == "__main__":
    print(render(json.loads(Path(sys.argv[1]).read_text())))
