"""Local provisioning only. Never echo API credentials or overwrite an existing file."""
from getpass import getpass
import json
import os
from pathlib import Path
import sys

if __name__ == "__main__":
    if not sys.stdin.isatty() or os.getuid()==0:
        sys.exit("Run interactively as the dashboard service user without sudo.")
    directory = Path.home()/".config/pxmxt-paper"
    directory.mkdir(mode=0o700,parents=True,exist_ok=True)
    path = directory/"alpaca-data.json"
    if path.exists():
        sys.exit("Configuration already exists. No changes made.")
    key = getpass("Alpaca Basic paper API key ID (hidden): ").strip()
    secret = getpass("Alpaca Basic paper secret (hidden): ").strip()
    if not all(s.isascii() and s.isalnum() and len(s)<=128 for s in (key,secret)):
        sys.exit("Unexpected credential format. No changes made.")
    with os.fdopen(os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600),"w") as out:
        json.dump(dict(key=key,secret=secret),out)
    print("Private configuration saved. The research worker checks automatically.")
