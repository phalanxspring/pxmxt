"""Post-decision local scan evidence. Never consulted by the trading path."""
import json
import logging
import os
import shutil
from tempfile import NamedTemporaryFile

from app.services.execution_evidence import RESERVE, RETENTION

FOLDER = "screen-evidence-v1"


def capture(root, symbol, slot, evaluated, data, best, answers):
    try:
        folder = root/FOLDER
        folder.mkdir(mode=0o700, exist_ok=True)
        for old in folder.glob("*.json"):
            prefix = old.stem.partition("-")[0]
            if prefix.isdecimal() and int(prefix)*300+300 < evaluated-RETENTION:
                old.unlink(missing_ok=True)
        if shutil.disk_usage(root).free <= RESERVE+262144:
            raise ValueError("disk reserve")
        spot, spot_at, contracts = data
        if symbol not in ("QQQ", "NDX") or len(contracts)>2048 or int(evaluated//300)!=slot:
            raise ValueError("out of bounds")
        body = dict(symbol=symbol, slot=slot, at=evaluated, spot=spot, spot_at=spot_at,
                    contracts=[vars(q) for q in contracts],
                    picks={style:x["legs"] for style,x in best.items()},
                    verdicts={style:answers.get(style) for style in best
                              if answers.get(style) in ("include", "skip")})
        raw = json.dumps(body, separators=(",", ":"), allow_nan=False).encode()
        if len(raw)>262144:
            raise ValueError("oversize")
        with NamedTemporaryFile(dir=folder, delete=False) as temp:
            temp.write(raw)
        os.replace(temp.name, folder/f"{slot}-{symbol}.json")
    except Exception as exc:
        logging.getLogger(__name__).warning("Scan evidence unavailable (%s)", type(exc).__name__)
