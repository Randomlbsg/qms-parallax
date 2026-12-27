#!/usr/bin/env python3
"""QMS Parallax Link. Python 3.10+, Linux. Only run a command from your own My Node tab."""
import hashlib
from http.client import HTTPException
import sys
import tempfile
import runpy
from pathlib import Path
BASE = "https://qms-parallax.nodeinfra.workers.dev"
RELEASE = "5c28285fde0c5e6cc464ffdde38a4dbcd08b038ecf242240cf1e75916fd11eae"
# Reused directly from Parallax 0.4.1 for installations without the collector.
import argparse
import datetime
import glob
import json
import os
import re
import shutil
import stat
import subprocess
import time
import urllib.request as http
import errno
import socket
import ssl
from urllib.error import HTTPError, URLError

PUBLIC = "https://rpc.testnet.qms.finance"
CHAIN = 19480

class NoRedirect(http.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


opener = http.build_opener(http.ProxyHandler({}), NoRedirect())


class RpcError(Exception):
    def __init__(self, code):
        self.code = code if type(code) is int and abs(code) < 10**9 else None


def error_type(exc):
    # Never echo raw URLs, exception text, remote messages or response bodies.
    if isinstance(exc, HTTPError):
        return f"HTTP {exc.code}"
    if isinstance(exc, RpcError):
        return f"JSON-RPC {exc.code}" if exc.code is not None else "JSON-RPC error"
    if isinstance(exc, URLError):
        exc = exc.reason
    if isinstance(exc, socket.gaierror):
        return "DNS lookup failed"
    if isinstance(exc, ssl.SSLCertVerificationError):
        return "TLS certificate verification failed"
    if isinstance(exc, ssl.SSLError):
        return "TLS error"
    if isinstance(exc, TimeoutError):
        return "timeout"
    if isinstance(exc, OSError):
        return errno.errorcode.get(exc.errno, type(exc).__name__)
    if isinstance(exc, str):
        return "transport error (no error code)"
    return type(exc).__name__


def quantity(value):
    if not isinstance(value, str) or not re.fullmatch(r"0x[0-9a-fA-F]{1,64}", value):
        raise ValueError()
    return int(value, 16)


def get(url, method=None, params=()):
    body = None if method is None else json.dumps(
        dict(jsonrpc="2.0", id=1, method=method, params=params)).encode()
    req = http.Request(url, body, {"Content-Type": "application/json",
                                  "User-Agent": "QMS-Parallax/0.4.1"})
    with opener.open(req, timeout=5) as resp:
        raw = resp.read(2097153)
        if len(raw) > 2097152:
            raise ValueError("Response exceeds cap")
        data = json.loads(raw)
    if method:
        if data.get("id") != 1 or data.get("jsonrpc") != "2.0":
            raise ValueError()
        if "error" in data:
            err = data["error"]
            raise RpcError(err.get("code") if isinstance(err, dict) else None)
    return data["result" if method else "data"]



def block(url, tag):
    b = get(url, "eth_getBlockByNumber", (tag, False))
    height = quantity(b["number"])
    if tag.startswith("0x") and height != int(tag, 16):
        raise ValueError()
    if not re.fullmatch(r"0x[0-9a-fA-F]{64}", b["hash"]):
        raise ValueError()
    return height, b["hash"].lower(), quantity(b["timestamp"])



def casimir(url):
    s = get(url + "/eth/v1/node/syncing")
    if type(s["is_syncing"]) is not bool or int(s["sync_distance"]) < 0:
        raise ValueError()
    return s["is_syncing"], int(s["sync_distance"])


SAFE_ERRORS = {"timeout", "TLS error", "TLS certificate verification failed",
               "DNS lookup failed", "transport error (no error code)", "JSON-RPC error",
               "wrong chain", "invalid response", "connection error", "inconsistent heights",
               "other error", "not checked"}
SAFE_ERRORS.update(errno.errorcode.values())



def clean_error(value):
    if value in SAFE_ERRORS or re.fullmatch(r"HTTP [0-9]{3}|JSON-RPC -?[0-9]{1,9}", value):
        return value
    return "other error"


def tracker_error(exc):
    if isinstance(exc, (KeyError, IndexError, TypeError, ValueError, AttributeError)):
        return "invalid response"
    return clean_error(error_type(exc))


def bounded(n):
    if type(n) is not int or not 0 <= n < 2**63:
        raise ValueError()
    return n


def observe(url):
    row = {"head": None, "final": None, "hash": None, "errors": []}
    for method in ("chain", "head", "final"):
        try:
            if method == "chain":
                if quantity(get(url, "eth_chainId")) != CHAIN:
                    row["errors"].append("chain=wrong chain")
                    break
            elif method == "head":
                row["head"] = bounded(quantity(get(url, "eth_blockNumber")))
            else:
                n, digest, _ = block(url, "finalized")
                row["final"], row["hash"] = bounded(n), digest
                if row["head"] is not None and n > row["head"]:
                    row["errors"].append("head=inconsistent heights")
                    row["head"] = None
        except Exception as exc:
            code = tracker_error(exc)
            row["errors"].append(method + "=" + code)
            if method == "chain" or code in {"HTTP 401", "HTTP 403", "HTTP 429",
                                            "TLS certificate verification failed", "DNS lookup failed"}:
                break
    return row


def collect_data(local_url, beacon_url, public=True):
    local = observe(local_url)
    try:
        syncing, distance = casimir(beacon_url)
        distance = bounded(distance)
        beacon = "syncing" if syncing or distance else "ok"
    except Exception as exc:
        beacon, distance = tracker_error(exc), None
    remote = observe(PUBLIC) if public else None
    match = common = None
    hash_error = None
    if remote and local["final"] is not None and remote["final"] is not None:
        common = min(local["final"], remote["final"])
        try:
            pair = [s["hash"] if s["final"] == common else block(url, hex(common))[1]
                    for s, url in ((local, local_url), (remote, PUBLIC))]
            match = int(pair[0] == pair[1])
        except Exception as exc:
            hash_error = tracker_error(exc)
    return dict(lh=local["head"], lf=local["final"],
                ph=remote["head"] if remote else None, pf=remote["final"] if remote else None,
                le=",".join(local["errors"]), pe=",".join(remote["errors"]) if remote else None,
                beacon=beacon, distance=distance, common=common, same=match, hash_error=hash_error)



# Parallax web adapter. Never collect logs, keys, hostnames or container details.
# BEGIN JOURNAL
from contextlib import closing
from pathlib import Path
import sqlite3
import sys
import tempfile

APP = "qms-parallax"
DB = "/var/lib/qms-parallax/history.sqlite3"
VERSION = "0.4.1"
STALL = 300
APP_ID = 0x514D5303
SCHEMA = """
CREATE TABLE IF NOT EXISTS samples (
    minute INTEGER PRIMARY KEY, ts INTEGER NOT NULL,
    lh INTEGER, lf INTEGER, ph INTEGER, pf INTEGER, le TEXT NOT NULL, pe TEXT,
    beacon TEXT NOT NULL, distance INTEGER, common INTEGER, same INTEGER, hash_error TEXT
);
CREATE TABLE IF NOT EXISTS incidents (
    id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL,
    started INTEGER NOT NULL, last_seen INTEGER NOT NULL, ended INTEGER,
    first_detail TEXT NOT NULL, detail TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS open_kind ON incidents(kind) WHERE ended IS NULL;
CREATE INDEX IF NOT EXISTS ended_idx ON incidents(ended);
"""


def connect_db(path, write=False):
    path = Path(path).absolute()
    if path.is_symlink():
        raise ValueError("Refusing database symlink")
    if write and not path.exists():
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        os.close(fd)
    conn = sqlite3.connect(path.as_uri() + ("?mode=rw" if write else "?mode=ro"),
                           uri=True, timeout=6)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA trusted_schema=OFF")
        identity = conn.execute("PRAGMA application_id").fetchone()[0]
        if write and identity == 0 and not conn.execute("SELECT 1 FROM sqlite_master").fetchone():
            conn.executescript(f"BEGIN; PRAGMA application_id={APP_ID};" + SCHEMA + "COMMIT;")
        elif identity != APP_ID:
            raise ValueError("Unrecognized database")
        if not write:
            conn.execute("PRAGMA query_only=ON")
        return conn
    except Exception:
        conn.close()
        raise


def evidence(row):
    def v(key):
        return str(row[key]) if row[key] is not None else "?"
    return f"L={v('lh')}/{v('lf')} P={v('ph')}/{v('pf')}"


def classify(row, history, active, lag):
    # Missing observations neither prove recovery nor count towards a stall.
    # Each key maps to (currently failing, first observed time, detail).
    ts = row["ts"]
    signals = {}
    def check(key, bad, detail, start=None):
        signals[key] = (bad, ts if start is None else start, detail)
    for key, source in [("local_rpc", "le"), ("public_rpc", "pe")]:
        if row[source] is not None:
            check(key, bool(row[source]), row[source] or "ok")
    check("casimir_api", row["distance"] is None, row["beacon"])
    if row["distance"] is not None:
        check("casimir_sync", row["beacon"] == "syncing", f"distance={row['distance']}")
    if row["common"] is not None:
        check("hash_check", bool(row["hash_error"]), row["hash_error"] or "ok")
    if row["same"] is not None:
        check("hash_mismatch", row["same"] == 0, f"finalized={row['common']}")
    for suffix, field in (("head", "h"), ("finalized", "f")):
        left, right = "l" + field, "p" + field
        if row[left] is not None and row[right] is not None:
            gap = row[right] - row[left]
            check("height_gap_" + suffix, abs(gap) > lag, f"public-local={gap:+d}")
        for name, col, other in (("local", left, right), ("public", right, left)):
            if row[col] is None:
                continue
            key = name + "_" + suffix + "_stall"
            prev = history[0] if history else None
            if prev is not None and prev[col] is not None:
                check(name + "_" + suffix + "_decrease", row[col] < prev[col],
                      f"{prev[col]}->{row[col]}")
            since = row
            for past in history:
                if (past["minute"] != since["minute"] - 1 or
                    since["ts"] - past["ts"] > 95 or past[col] != row[col]):
                    break
                since = past
            # For an existing stall require positive evidence of advancement
            # even after an RPC outage or a missing minute.
            old = active.get(key)
            if old:
                m = re.search(r"height=(\d+)", old["detail"])
                if m and row[col] > int(m[1]):
                    check(key, False, "advanced")
                    continue
                if ts - since["ts"] < STALL:
                    if m and row[col] == int(m[1]):
                        check(key, True, f"height={row[col]}, progress still unconfirmed")
                    continue
            if ts - since["ts"] >= STALL:
                a, b = since[other], row[other]
                if a is None or b is None:
                    note = "other endpoint unknown"
                elif b > a:
                    note = f"other endpoint advanced +{b-a}, check {name} side"
                elif b == a:
                    note = "both unchanged, shared issue possible"
                else:
                    note = "other endpoint decreased"
                check(key, True, f"height={row[col]}, {note}", since["ts"])
    return signals


def record(db, ts, reading, lag=5):
    row = dict(reading, ts=ts, minute=ts // 60)
    changes = []
    with db:
        db.execute("BEGIN IMMEDIATE")
        last = db.execute("SELECT max(minute) FROM samples").fetchone()[0]
        if last is not None and last >= row["minute"]:
            if last > row["minute"]:
                raise ValueError("Clock moved backwards")
            return ["Already sampled this minute"]
        history = db.execute("SELECT * FROM samples ORDER BY minute DESC LIMIT 8").fetchall()
        active = {v["kind"]: v for v in db.execute("SELECT * FROM incidents WHERE ended IS NULL")}
        signals = classify(row, history, active, lag)
        db.execute("""INSERT INTO samples(minute,ts,lh,lf,ph,pf,le,pe,beacon,distance,common,same,hash_error)
                       VALUES(:minute,:ts,:lh,:lf,:ph,:pf,:le,:pe,:beacon,:distance,:common,:same,:hash_error)""", row)
        for key, (bad, start, note) in signals.items():
            if bad:
                detail = note + " " + evidence(row)
                if key in active:
                    db.execute("UPDATE incidents SET last_seen=?,detail=? WHERE id=?",
                               (ts, detail, active[key]["id"]))
                else:
                    db.execute("""INSERT INTO incidents(kind,started,last_seen,first_detail,detail)
                                  VALUES(?,?,?,?,?)""", (key, start, ts, detail, detail))
                    changes.append("OPEN " + key + " " + detail)
            elif key in active:
                db.execute("UPDATE incidents SET ended=? WHERE id=?", (ts, active[key]["id"]))
                changes.append("RECOVERED " + key)
        db.execute("DELETE FROM samples WHERE minute < ?", (row["minute"] - 35 * 1440,))
    return changes


# END JOURNAL
CONFIG = Path("/etc/qms-parallax/ports.json")
INSTALLED = Path("/usr/local/bin/qms-parallax")
NAME = "qms-parallax-link"
PYTHON = "/usr/bin/python3"

PORTS = "link-ports.json"

def valid_ports(rpc,beacon):
    if not all(type(p) is int and 1<=p<=65535 for p in (rpc,beacon)) or rpc==beacon:
        raise ValueError()
    return rpc,beacon

def selected_ports(folder):
    # A Link override belongs only to this installation. Existing collector settings are read-only.
    path=folder/PORTS
    if not path.exists():
        path=CONFIG
    if not path.is_file():
        return 8545,5052
    if path.is_symlink() or path.stat().st_size>4096:
        raise ValueError()
    data=json.loads(path.read_bytes())
    return valid_ports(data["rpc"],data["casimir"])

def manual_ports(values):
    if len(values)!=2 or any(not re.fullmatch("[1-9][0-9]{0,4}",p) for p in values):
        raise SystemExit("Enter two local port numbers between 1 and 65535.")
    try:
        rpc,beacon=valid_ports(*map(int,values))
    except ValueError:
        raise SystemExit("Use two different local ports between 1 and 65535.")
    # Probe only the two local endpoints explicitly chosen on the VPS.
    try:
        chain=quantity(get(f"http://127.0.0.1:{rpc}","eth_chainId"))
    except Exception:
        raise SystemExit("Reth did not respond. Check its local RPC port in My Node. Nothing changed.")
    if chain!=CHAIN:
        raise SystemExit("Wrong chain. Choose the QMS Testnet 2 RPC port. Nothing changed.")
    try:
        casimir(f"http://127.0.0.1:{beacon}")
    except Exception:
        raise SystemExit("Casimir did not respond. Check its local API port in My Node. Nothing changed.")
    return rpc,beacon

def ports_data(ports):
    return json.dumps(dict(rpc=ports[0],casimir=ports[1])).encode()

def check_override(folder):
    path=folder/PORTS
    if present(path):
        raw=read_owned(path,128)
        try:
            if raw!=ports_data(selected_ports(folder)):
                refuse(path)
        except (KeyError,ValueError,TypeError):
            refuse(path)

def reading():
    try:
        rpc,beacon=selected_ports(Path(__file__).parent)
    except (OSError,ValueError,KeyError,TypeError):
        raise ValueError("Check local ports")
    collect = collect_data
    if INSTALLED.is_file() and not INSTALLED.is_symlink():
        meta = INSTALLED.stat()
        if meta.st_uid == 0 and not meta.st_mode & 0o022 and meta.st_size < 100000:
            if hashlib.sha256(INSTALLED.read_bytes()).hexdigest() == RELEASE:
                collect = runpy.run_path(str(INSTALLED))["collect_data"]
    return collect(f"http://127.0.0.1:{rpc}", f"http://127.0.0.1:{beacon}")


def measure(r=None):
    if r is None:
        r=reading()
    return dict(head=r["lh"], final=r["lf"], reference=r["ph"],
                rpc="wrong" if "wrong chain" in r["le"] else "down" if r["le"] else "ok",
                beacon=r["beacon"] if r["beacon"] in ("ok","syncing") else "unknown",
                distance=r["distance"], match=None if r["same"] is None else bool(r["same"]))

def snapshot(db):
    with db:
        db.execute("BEGIN")
        row=db.execute("SELECT * FROM samples ORDER BY minute DESC LIMIT 1").fetchone()
        if not row:
            raise ValueError("No sample")
        events=db.execute("""SELECT kind,started,ended FROM incidents WHERE started>=?
            ORDER BY ended IS NULL DESC,started DESC,id DESC LIMIT 8""",(row["ts"]-604800,)).fetchall()
        return dict(measure(row),taken=row["ts"],refFinal=row["pf"],incidents=[list(x) for x in events])


def payload(state,credential):
    if credential and (Path(credential)/"reading").exists():
        # A systemd credential contains only the projection made by the minute collector.
        data=json.loads((Path(credential)/"reading").read_bytes())
        if not -30<=time.time()-data["taken"]<=150:
            raise ValueError("Stale collector")
        return data
    with closing(connect_db(state/"history.sqlite3",True)) as db:
        now=int(time.time())
        if not db.execute("SELECT 1 FROM samples WHERE minute=?",(now//60,)).fetchone():
            record(db,now,reading())
        return snapshot(db)


def export_snapshot():
    with closing(connect_db(DB)) as db:
        write_file(Path(DB).with_name("web.json"),json.dumps(snapshot(db)).encode(),0o600)


def send(route, body, token=None):
    headers={"Content-Type":"application/json", "User-Agent":"QMS-Parallax-Link/1"}
    if token:
        headers["X-Parallax-Token"]=token
    request=http.Request(BASE+"/api/"+route,json.dumps(body).encode(),headers)
    with opener.open(request,timeout=12) as r:
        return json.loads(r.read(1024))

def write_file(path,data,mode):
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
        f.write(data)
        os.fchmod(f.fileno(), mode)
    os.replace(f.name,path)

def control(root,*args):
    return subprocess.run(["/usr/bin/systemctl", *([] if root else ["--user"]), *args],
                          check=True,timeout=30,stdout=subprocess.DEVNULL)

def locations(root):
    if root:
        return Path("/usr/local/lib")/NAME,Path("/etc/systemd/system")
    return Path.home()/".local/share"/NAME,Path.home()/".config/systemd/user"

def hook(system):
    return system/"qms-parallax.service.d"/"80-parallax-web.conf"

POST=b"[Service]\nExecStartPost=-/usr/bin/python3 -I -B /usr/local/lib/qms-parallax-link/agent.py export\n"


def bridge(root,folder,system,ports):
    if not root:
        return False
    target=hook(system)
    trusted_folder(target.parent)
    if present(target) and read_owned(target,4096)!=POST:
        refuse(target)
    shared=(INSTALLED.is_file() and not INSTALLED.is_symlink() and
            hashlib.sha256(read_owned(INSTALLED,100000)).hexdigest()==RELEASE and
            (system/"qms-parallax.service").is_file() and
            CONFIG.is_file() and selected_ports(CONFIG.parent)==ports and
            subprocess.run(["/usr/bin/systemctl","is-active","--quiet","qms-parallax.timer"],timeout=10).returncode==0)
    if shared:
        target.parent.mkdir(mode=0o755,exist_ok=True)
        if not present(target):
            write_file(target,POST,0o644)
    else:
        target.unlink(missing_ok=True)
    return shared


def units(root,folder,shared=False):
    extra = (f"""DynamicUser=yes
StateDirectory=qms-parallax-link
StateDirectoryMode=0700
LoadCredential=sender:{folder}/sender
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
PrivateDevices=yes
CapabilityBoundingSet=
RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX
""" if root else "")
    if root and shared:
        extra+="LoadCredential=reading:/var/lib/private/qms-parallax/web.json\n"
    src = str(folder) if root else "%h/.local/share/"+NAME
    service=f"""[Unit]
Description=QMS Parallax web metrics
After=network-online.target
[Service]
Type=oneshot
NoNewPrivileges=yes
UMask=0077
TimeoutStartSec=75
{extra}ExecStart={PYTHON} -I -B "{src}/agent.py" send
"""
    timer="""[Unit]
Description=QMS Parallax web update
[Timer]
OnActiveSec=1s
OnUnitActiveSec=60s
AccuracySec=1s
[Install]
WantedBy=timers.target
"""
    return service.encode(),timer.encode()

def connect(code,ports=None):
    if not re.fullmatch("[0-9a-f]{32}",code):
        raise SystemExit("Invalid code. Copy a new command from My Node.")
    root=os.geteuid()==0
    folder,system=locations(root)
    if not Path("/run/systemd/system").is_dir() or not Path(PYTHON).exists():
        raise SystemExit("Use a Linux node with systemd and Python 3.10+.")
    control(root,"show","--property=Version")
    folder.mkdir(mode=0o755 if root else 0o700,parents=True,exist_ok=True)
    system.mkdir(mode=0o755,parents=True,exist_ok=True)
    if folder.is_symlink() or folder.stat().st_uid!=os.geteuid() or folder.stat().st_mode&0o022:
        raise SystemExit("Unsafe directory. No changes made.")
    service,timer=units(root,folder)
    job=system/(NAME+".service")
    schedule=system/(NAME+".timer")
    if any(p.is_symlink() or (p.exists() and p.read_bytes() not in (data,units(root,folder,True)[0] if p==job else data)) for p,data in ((job,service),(schedule,timer))):
        raise SystemExit("A different service exists. No changes made.")
    check_override(folder)
    installed = folder/"agent.py"
    if installed.exists() and (folder/"sender").exists():
        origin = ('BASE = "' + BASE + '"').encode()
        if installed.is_symlink() or origin not in installed.read_bytes().splitlines():
            raise SystemExit("Another Parallax site is connected. Keep it running or uninstall its web agent before switching.")
    if not ports:
        try:
            values=selected_ports(folder)
        except (OSError,KeyError,TypeError,ValueError):
            raise SystemExit("Check local settings or use Custom ports in My Node. Nothing changed.")
    else:
        values=ports
    if values!=(8545,5052):
        print(f"Using local ports: Reth {values[0]}, Casimir {values[1]}. Adjust in My Node > Custom ports.")
    token=send("pair",{"code":code}).get("token")
    if not isinstance(token,str) or not re.fullmatch("[0-9a-f]{64}",token):
        raise SystemExit("Pairing failed. Copy a new command.")
    if ports:
        write_file(folder/PORTS,ports_data(ports),0o644)
    write_file(folder/"agent.py",Path(__file__).read_bytes(),0o644)
    write_file(folder/"sender",token.encode(),0o600)
    service=units(root,folder,bridge(root,folder,system,values))[0]
    write_file(job,service,0o644)
    write_file(schedule,timer,0o644)
    control(root,"daemon-reload")
    control(root,"enable","--now",NAME+".timer")
    control(root,"restart","--no-block",NAME+".service")
    print("Paired. Return to My Node and wait for the first sample.")
    if not root and not Path("/var/lib/systemd/linger", __import__("pwd").getpwuid(os.getuid()).pw_name).is_file():
        print("User timer may pause at logout. For continuous monitoring use a persistent systemd user session.")

def publish():
    credential=os.getenv("CREDENTIALS_DIRECTORY")
    key=(Path(credential) if credential else Path(__file__).parent)/"sender"
    token=key.read_text()
    if not re.fullmatch("[0-9a-f]{64}",token):
        raise ValueError()
    state=Path(os.getenv("STATE_DIRECTORY", str(Path(__file__).parent)))/"revoked"
    tag=hashlib.sha256(token.encode()).hexdigest()
    if state.exists() and state.read_text()==tag:
        return
    try:
        if send("push",payload(state.parent,credential),token).get("ok") is not True:
            raise ValueError()
    except HTTPError as e:
        if e.code==410 and e.headers.get_content_type()=="application/json":
            write_file(state,tag.encode(),0o600)
            print("Disconnected. Pair again in My Node.")
            return
        raise

# Prior public releases used the same systemd units and HTTPS origin.
# Never reuse sender credentials issued for another deployment.
PRIOR_LINKS = {"2b0156849f953b21fdba6e3c3d5c89837ecccc430efb44aecafb13eb4b64d6f8"}
STATE_BASE = Path("/var/lib")


def present(path):
    return os.path.lexists(path)


def refuse(path):
    raise SystemExit(f"Stopped. Check the unexpected file or permissions at {path}.")


def trusted_folder(path):
    # No redirects, including parent symlinks. Only the installing user may write.
    if not path.is_absolute() or path.resolve() != path:
        refuse(path)
    if present(path):
        meta = path.lstat()
        if not stat.S_ISDIR(meta.st_mode) or meta.st_uid != os.geteuid() or meta.st_mode & 0o022:
            refuse(path)


def read_owned(path, limit, private=False):
    # Do not follow symlinks or accept a device, FIFO, shared file or foreign owner.
    if path.is_symlink():
        refuse(path)
    with os.fdopen(os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),"rb") as f:
        meta=os.fstat(f.fileno())
        if (not stat.S_ISREG(meta.st_mode) or meta.st_nlink != 1 or meta.st_uid != os.geteuid()
                or meta.st_mode & (0o077 if private else 0o022) or meta.st_size > limit):
            refuse(path)
        return f.read(limit+1)


def check_unit(root,path):
    cmd=["/usr/bin/systemctl", *([] if root else ["--user"]), "show", path.name,
         "--property=FragmentPath,DropInPaths,LoadState,NeedDaemonReload"]
    data=subprocess.run(cmd,capture_output=True,text=True,timeout=15,check=True).stdout
    props=dict(line.split("=",1) for line in data.splitlines() if "=" in line)
    if (props.get("FragmentPath") != str(path) or props.get("DropInPaths") or
            props.get("LoadState") != "loaded" or props.get("NeedDaemonReload") == "yes"):
        refuse(path)


def state_paths(root,folder):
    if not root:
        return folder,None
    public=STATE_BASE/NAME
    private=STATE_BASE/"private"/NAME
    if public.is_symlink():
        if (public.lstat().st_uid != os.geteuid() or
                Path(os.path.abspath(public.parent/os.readlink(public))) != private):
            refuse(public)
        target,alias=private,public
    elif present(public):
        if present(private):
            refuse(public)
        target,alias=public,None
    else:
        target,alias=private,None
    if target.resolve()!=target or (present(target) and not target.is_dir()):
        refuse(target)
    return target,alias


def removal_plan(root):
    folder,system=locations(root)
    trusted_folder(folder)
    trusted_folder(system)
    check_override(folder)
    script=folder/"agent.py"
    key=folder/"sender"
    job=system/(NAME+".service")
    timer=system/(NAME+".timer")
    enabled=system/"timers.target.wants"/timer.name
    if enabled.parent.resolve()!=enabled.parent:
        refuse(enabled.parent)
    if present(enabled) and (not enabled.is_symlink() or enabled.resolve()!=timer):
        refuse(enabled)
    if not any(present(p) for p in (job,timer,script,key,enabled)):
        return None
    if present(script):
        actual=hashlib.sha256(read_owned(script,512000)).hexdigest()
        if actual not in PRIOR_LINKS and actual!=hashlib.sha256(Path(__file__).read_bytes()).hexdigest():
            refuse(script)
    elif not (present(job) and present(timer)):
        refuse(script)
    for path,data in zip((job,timer),units(root,folder)):
        if present(path):
            if read_owned(path,16384) not in (data,units(root,folder,True)[0] if path==job else data):
                refuse(path)
            check_unit(root,path)
    if present(enabled) and not present(timer):
        refuse(enabled)
    state,alias=state_paths(root,folder)
    marker=state/"revoked"
    if present(marker):
        meta=marker.lstat()
        if not stat.S_ISREG(meta.st_mode) or meta.st_nlink!=1 or meta.st_size!=64:
            refuse(marker)
    token=None
    if present(key):
        raw=read_owned(key,64,private=True)
        if not re.fullmatch(b"[0-9a-f]{64}",raw):
            refuse(key)
        token=raw.decode("ascii")
    return folder,job,timer,enabled,state,alias,token


def revoke(token):
    if token:
        try:
            result=send("revoke",{"action":"uninstall"},token)
            return isinstance(result,dict) and result.get("ok") is True
        except (OSError,ValueError,HTTPException):
            pass
    return False


def uninstall(dry=False):
    root=os.geteuid()==0
    plan=removal_plan(root)
    if not plan:
        print("No Parallax Link installation for this account. Use the same account used to install it.")
        return
    folder,job,timer,enabled,state,alias,token=plan
    print("Remove QMS Parallax Link ("+("system" if root else "user")+") from",folder)
    print("Stop the web timer and service, delete the linked web sample and remove agent files.")
    print("QMS, local history and Telegram stay unchanged.")
    if dry:
        print("Preview only. Nothing changed.")
        return
    try:
        reply=input("Continue? [y/N] ").strip().lower()
    except EOFError:
        reply=""
    if reply not in ("y","yes"):
        print("Cancelled.")
        return
    if removal_plan(root)!=plan:
        raise SystemExit("Installation changed. Run the command again.")
    if present(timer):
        control(root,"disable","--now",timer.name)
    if present(job):
        control(root,"stop",job.name)
    # Recheck after services stop. Never execute the installed file or recursively delete.
    after=removal_plan(root)
    if not after or after[:3]!=plan[:3] or after[-1]!=token or present(enabled):
        raise SystemExit("Could not verify the stopped installation. Files preserved.")
    _,_,_,_,state,alias,_=after
    if root:
        target=hook(job.parent)
        trusted_folder(target.parent)
        if present(target):
            if read_owned(target,4096)!=POST:
                refuse(target)
            target.unlink()
    remote_ok=revoke(token)
    for path in (state/"revoked",folder/"sender",folder/PORTS,timer,job,folder/"agent.py"):
        path.unlink(missing_ok=True)
    for path in dict.fromkeys((state,folder)):
        if present(path):
            try:
                path.rmdir()
            except OSError as exc:
                if exc.errno!=errno.ENOTEMPTY:
                    raise
                print("Other files preserved in",path)
    if alias and not present(state):
        alias.unlink(missing_ok=True)
    control(root,"daemon-reload")
    print("Parallax Link removed locally.")
    if remote_ok:
        print("The web link and its last sample are gone.")
    else:
        raise SystemExit("Web deletion unconfirmed. Use My Node > Disconnect in the paired browser.")


def configure(values):
    root=os.geteuid()==0
    plan=removal_plan(root)
    if not plan:
        raise SystemExit("Use the same account that installed Parallax Link.")
    folder,job,timer,_,_,_,token=plan
    script=folder/"agent.py"
    if not token or not all(present(x) for x in (job,timer,script)):
        raise SystemExit("Link installation is incomplete. Reconnect from My Node.")
    ports=manual_ports(values)
    if removal_plan(root)!=plan:
        raise SystemExit("Installation changed. Run the command again.")
    release=Path(__file__).read_bytes()
    if read_owned(script,512000)!=release:
        # Older verified agents cannot read the local override. Retain their token and units.
        write_file(script,release,0o644)
    write_file(folder/PORTS,ports_data(ports),0o644)
    sync_source()
    print("Local ports checked and saved. Wait for the next reading in My Node (about a minute).")

def sync_source():
    root=os.geteuid()==0
    plan=removal_plan(root)
    if not plan:
        return
    folder,job,timer,_,_,_,token=plan
    if not token or not job.exists() or not timer.exists():
        raise SystemExit("Reconnect from My Node.")
    shared=bridge(root,folder,job.parent,selected_ports(folder))
    write_file(folder/"agent.py",Path(__file__).read_bytes(),0o644)
    unit=units(root,folder,shared)[0]
    if job.read_bytes()!=unit or shared:
        write_file(job,unit,0o644)
        control(root,"daemon-reload")
    print("Web agent updated. Check My Node in two minutes.")


def main():
    if sys.argv[1:] in (["uninstall"],["uninstall","--dry-run"]):
        try:
            return uninstall("--dry-run" in sys.argv)
        except (OSError,subprocess.SubprocessError) as exc:
            raise SystemExit(f"Uninstall incomplete ({type(exc).__name__}). Check systemd and file permissions.")
    if len(sys.argv)==5 and sys.argv[1:3]==["configure","--ports"]:
        configure(sys.argv[3:])
    elif len(sys.argv)==6 and sys.argv[1]=="connect" and sys.argv[3]=="--ports":
        connect(sys.argv[2],manual_ports(sys.argv[4:]))
    elif len(sys.argv)==3 and sys.argv[1]=="connect":
        connect(sys.argv[2])
    elif sys.argv[1:]==["export"]:
        export_snapshot()
    elif sys.argv[1:]==["update"]:
        sync_source()
    elif sys.argv[1:]==["send"]:
        publish()
    else:
        raise SystemExit("Copy the connection command from your own My Node page.")

if __name__=="__main__":
    try:
        main()
    except HTTPError as e:
        if e.code==403 and e.headers.get_content_type()=="application/json":
            raise SystemExit("Code expired or already used. Copy a new command.")
        raise SystemExit(f"HTTPS request failed (HTTP {e.code}). Check access to Parallax from this server.")
    except (OSError,ValueError,KeyError,subprocess.SubprocessError):
        raise SystemExit("Connection failed. Check HTTPS, Python 3.10+ and systemd on the node.")
