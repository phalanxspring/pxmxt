"""Build a standalone, network-free report from local aggregate studies."""
import json
from pathlib import Path
import sys


def render(context,risk):
    body = json.dumps(dict(context=context,risk=risk),allow_nan=False).replace("<","\\u003c")
    return Path(__file__).with_suffix(".html").read_text().replace("__DATA__",body)


if __name__=="__main__":
    print(render(*(json.loads(Path(p).read_text()) for p in sys.argv[1:])))
