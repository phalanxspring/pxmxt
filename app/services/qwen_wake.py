#!/usr/bin/env python3
"""Bounded standalone Qwen wake check. No sleep or shutdown actions."""
import argparse
import fcntl
import json
import os
from http.client import HTTPConnection
from pathlib import Path
import socket
import subprocess
import tempfile
import time

HOME = Path.home()/".local/share/qwen-power"
PC = "192.168.0.167"
SOURCE = "192.168.0.5"
MAC = bytes.fromhex("000af79f7d88")
MODEL = "qwen/qwen3-14b"
MAGIC = b"\xff"*6 + MAC*16
SCHEDULE = (0, 15, 30, 60)


def transmit(index):
    address, port = "192.168.0.255", 9 if index < 2 else 7
    prefix = ""
    if index == 3:
        try:
            with socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.htons(0x0842)) as sock:
                sock.bind(("vmbr0", 0))
                source = sock.getsockname()[4]
                if len(source) != 6:
                    raise OSError("Invalid bridge address")
                frame = b"\xff"*6 + source + b"\x08\x42" + MAGIC
                if sock.send(frame) != len(frame):
                    raise OSError("Incomplete Ethernet frame")
                return "Raw Ethernet sent"
        except OSError:
            prefix = "Raw unavailable · "
            address = "255.255.255.255"
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.bind((SOURCE, 0))
        if sock.sendto(MAGIC, (address, port)) != len(MAGIC):
            raise OSError("Incomplete packet")
    return prefix + f"Sent UDP {address}:{port}"


def agent():
    try:
        status = json.loads((HOME/"status").read_text())
        return 0 <= time.time()-status["at"] < 10 and status["guard"] != "offline"
    except (OSError, ValueError, KeyError, TypeError):
        return False


def network():
    try:
        return subprocess.run(["/usr/bin/ping","-n","-c1","-W1",PC],timeout=2,
                              stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def model(infer=False):
    conn = HTTPConnection(PC,1234,timeout=25 if infer else 2)
    try:
        if infer:
            body = dict(model=MODEL, messages=[dict(role="user",content="Reply with only READY /no_think")],
                        max_tokens=64, temperature=0)
            conn.request("POST","/v1/chat/completions",json.dumps(body),{"Content-Type":"application/json"})
        else:
            conn.request("GET","/v1/models")
        response = conn.getresponse()
        if response.status != 200:
            return "reachable"
        data = json.loads(response.read(65536))
        if infer:
            answer = data["choices"][0]["message"]["content"].replace("<think>","").replace("</think>","")
            return "verified" if data["model"] == MODEL and answer.strip()=="READY" else "reachable"
        return "listed" if any(x["id"]==MODEL for x in data["data"]) else "reachable"
    except Exception:
        return "offline"
    finally:
        conn.close()


def run(emit):
    start = time.monotonic()
    index = 0
    next_send = 0
    seen = checked = tested = passed = warned = False
    while time.monotonic()-start < 240:
        state = model()
        paired = agent()
        reachable = paired or state!="offline" or network()
        if reachable and not seen:
            seen = True
            emit("PC reachable · retries paused")
        elapsed = time.monotonic()-start
        if not reachable and seen:
            emit("Reachability lost · resuming wake checks")
            seen = passed = tested = False
        if not reachable and index < len(SCHEDULE) and elapsed >= next_send:
            try:
                emit(transmit(index))
            except OSError:
                emit("Packet send failed")
            index += 1
            if index < len(SCHEDULE):
                next_send = elapsed + SCHEDULE[index] - SCHEDULE[index-1]
        if elapsed>=120 and not checked:
            checked = True
            emit("Windows agent responding" if paired else "Waiting for Windows agent")
        if state=="listed" and not tested and elapsed < 210:
            tested = True
            passed = model(True)=="verified"
            emit("Inference verified" if passed else "Inference unverified")
        if passed and paired:
            emit("Wake verified · agent and Qwen responding" if index else "Already online · agent and Qwen responding")
            return 0
        if elapsed>=180 and not tested and not warned:
            warned = True
            emit("Qwen unavailable at 180 seconds")
        time.sleep(min(3,max(0,240-(time.monotonic()-start))))
    emit("Wake unverified · check agent or Qwen" if seen else "Wake failed · PC unreachable")
    return 1


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--send",action="store_true")
    if not parser.parse_args().send:
        print("Dry run only · UDP 9 twice, UDP 7, Ethernet or limited broadcast · 240s timeout")
        return 0
    with (HOME/"wake.lock").open("a") as lock:
        try:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            return 2
        start=time.time()
        def emit(message):
            event=dict(start=start,at=time.time(),message=message)
            print(round(event["at"]-start,1),message,flush=True)
            with tempfile.NamedTemporaryFile(mode="w",dir=HOME,delete=False) as f:
                json.dump(event,f)
            os.replace(f.name,HOME/"wake-result")
            with (HOME/"wake-history.jsonl").open("a") as log:
                print(json.dumps(event),file=log)
        emit("Checking PC")
        return run(emit)


if __name__=="__main__":
    raise SystemExit(main())
