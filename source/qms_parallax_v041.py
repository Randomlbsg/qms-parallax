#!/usr/bin/python3 -I
"""QMS Parallax 0.4.1 preview | Node Doctor, RPC Inspector, Incident Tracker, Telegram Alerts. Python 3.10+, Linux."""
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
IMAGE = re.compile(r"^ghcr\.io/qmsfinance/qms-testnet/(reth|casimir-node)(?=[:@]|$)")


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


class Report:
    def __init__(self, name):
        self.name = name
        self.level = 0
        self.last_error = None

    def issue(self, severity, message):
        self.level = max(self.level, severity)
        print(("INFO", "WARNING", "CRITICAL")[severity], self.name, "-", message)

    def read(self, label, fn, severity=1):
        self.last_error = None
        start = time.monotonic()
        try:
            return fn()
        except Exception as exc:
            self.last_error = error_type(exc)
            ms = round((time.monotonic() - start) * 1000)
            self.issue(severity, f"{label} unavailable ({self.last_error}, {ms} ms)")
            return None

    def summary(self):
        print(self.name.upper() + ":", ("OK", "WARNING", "CRITICAL")[self.level])


def block(url, tag):
    b = get(url, "eth_getBlockByNumber", (tag, False))
    height = quantity(b["number"])
    if tag.startswith("0x") and height != int(tag, 16):
        raise ValueError()
    if not re.fullmatch(r"0x[0-9a-fA-F]{64}", b["hash"]):
        raise ValueError()
    return height, b["hash"].lower(), quantity(b["timestamp"])


def sample(report, url, local=False):
    severity = 2 if local else 1
    chain = report.read("eth_chainId", lambda: quantity(get(url, "eth_chainId")), severity)
    if chain != CHAIN:
        if chain is not None:
            report.issue(severity, f"Wrong chain {chain}, expected {CHAIN}")
        return None
    head = report.read("eth_blockNumber", lambda: quantity(get(url, "eth_blockNumber")))
    head_error = report.last_error
    final = report.read("eth_getBlockByNumber(finalized)", lambda: block(url, "finalized"))
    if head is None and final is not None and head_error not in (
            "HTTP 429", "HTTP 401", "HTTP 403", "TLS certificate verification failed"):
        latest = report.read("eth_getBlockByNumber(latest)", lambda: block(url, "latest"))
        if latest is not None:
            head = latest[0]
            report.issue(0, f"Fallback head from latest block: {head}")
    if head is None and final is None and local:
        report.issue(2, "No local block data available")
    if head is not None and final and final[0] > head:
        report.issue(1, "Finalized height exceeded earlier head, excluding that head")
        head = None
    print(report.name, "chain", chain, "head", head if head is not None else "unknown",
          "finalized", final[0] if final else "unknown")
    return head, final


def casimir(url):
    s = get(url + "/eth/v1/node/syncing")
    if type(s["is_syncing"]) is not bool or int(s["sync_distance"]) < 0:
        raise ValueError()
    return s["is_syncing"], int(s["sync_distance"])


def docker_sockets():
    seen = set()
    for path in ["/var/run/docker.sock", *sorted(glob.glob("/run/user/*/docker.sock"))]:
        try:
            st = os.stat(path)
            key = (st.st_dev, st.st_ino)
            if stat.S_ISSOCK(st.st_mode) and key not in seen:
                seen.add(key)
                yield path
        except OSError:
            continue


def docker(exe, socket, *args):
    # Explicit local Unix socket; no inherited Docker context or remote host.
    env = {"PATH": os.defpath, "LANG": "C", "HOME": "/nonexistent"}
    result = subprocess.run([exe, "--host", "unix://" + socket, *args],
                            env=env, capture_output=True, text=True, timeout=6,
                            check=True)
    return result.stdout


def containers(report):
    exe = shutil.which("docker")
    if not exe:
        report.issue(1, "Docker CLI not found; container state not verified")
        return
    found = {"reth": [], "casimir-node": []}
    checked = 0
    for socket in docker_sockets():
        try:
            rows = docker(exe, socket, "ps", "-a", "--no-trunc", "--format",
                          "{{.ID}}\t{{.Image}}").splitlines()
            checked += 1
        except (OSError, subprocess.SubprocessError):
            continue
        for row in rows:
            parts = row.split("\t")
            if len(parts) != 2 or not re.fullmatch(r"[0-9a-f]{64}", parts[0]):
                continue
            cid, image = parts
            match = IMAGE.match(image)
            if not match:
                continue
            kind = match.group(1)
            try:
                raw = docker(exe, socket, "inspect", "--format",
                             "{{.State.Status}}\t{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}\t{{.RestartCount}}",
                             cid).strip().split("\t")
                state, health, restarts = raw
                if state not in ("created", "running", "paused", "restarting", "removing", "exited", "dead"):
                    raise ValueError()
                if health not in ("none", "starting", "healthy", "unhealthy"):
                    raise ValueError()
                restarts = int(restarts)
            except (OSError, subprocess.SubprocessError, ValueError):
                found[kind].append(None)
                continue
            found[kind].append((state, health, restarts))
            engine = "rootless" if socket.startswith("/run/user/") else "system"
            print("Docker", kind, engine, "state", state, "health", health, "restarts", restarts)
    if not checked:
        report.issue(1, "No accessible local Docker daemon; RPC checks continue")
        return
    for kind, states in found.items():
        if not states or not any(states):
            report.issue(1, kind + " container not verified (custom image or permissions possible)")
        viable = [s for s in states if s and s[0] == "running" and s[1] != "unhealthy"]
        if any(states) and not viable:
            report.issue(1, kind + " detected containers not running normally; compare RPC")
        if len(states) > 1:
            report.issue(1, "Multiple " + kind + " containers detected; endpoint mapping not verified")
        if any(s and s[1] == "starting" for s in states):
            report.issue(1, kind + " Docker health check still starting")


def resources(report):
    disk = shutil.disk_usage("/")
    free = disk.free / 2**30
    percent = disk.free / disk.total * 100
    print(f"Root filesystem free: {free:.1f} GiB ({percent:.1f}%)")
    if free < 2:
        report.issue(2, "Root filesystem critically low")
    elif free < 20 or percent < 10:
        report.issue(1, "Root filesystem low")
    try:
        with open("/proc/meminfo", encoding="ascii") as f:
            mem = {row.split(":")[0]: int(row.split()[1])
                   for row in f if row.startswith(("MemTotal:", "MemAvailable:"))}
        available = mem["MemAvailable"] / 2**20
        percent = mem["MemAvailable"] / mem["MemTotal"] * 100
        print(f"RAM available: {available:.1f} GiB ({percent:.1f}%)")
        if percent < 5:
            report.issue(1, "Low available RAM")
        load = os.getloadavg()[0]
        cpus = os.cpu_count() or 1
        print(f"Host CPU: {cpus} logical cores, 1-minute load {load:.2f}")
        if load > cpus * 1.5:
            report.issue(1, "High host load average (not CPU utilization)")
    except (OSError, ValueError, KeyError, ZeroDivisionError):
        report.issue(1, "Host resource data unavailable")


def height(sample_data, key):
    if sample_data is None:
        return None
    if key == "head":
        return sample_data[0]
    return sample_data[1][0] if sample_data[1] else None


def delta(first, second, key):
    a, b = height(first, key), height(second, key)
    return b - a if a is not None and b is not None else None


def compare(report, local, public, l, r, lag, local_url):
    if l is None or r is None:
        report.issue(1, "Chain identity unavailable or inconsistent, comparison skipped")
        return
    for key in ("head", "finalized"):
        gap = delta(l, r, key)
        if gap is None:
            report.issue(1, f"{key} gap unknown")
            continue
        print(f"Public minus local {key}: {gap:+d} blocks")
        if abs(gap) > lag:
            behind = "Local" if gap > 0 else "Public"
            report.issue(1, f"{behind} {key} behind by {abs(gap)} blocks")
    checks = [("Genesis", 0)]
    if l[1] and r[1]:
        checks.append(("Common finalized", min(l[1][0], r[1][0])))
    else:
        report.issue(1, "Finalized hash comparison unavailable")
    for title, n in checks:
        pair = []
        for source, url, data in ((local, local_url, l), (public, PUBLIC, r)):
            f = data[1]
            pair.append(f if f and f[0] == n else source.read(
                f"eth_getBlockByNumber({n})", lambda: block(url, hex(n))))
        if None in pair:
            report.issue(1, f"{title} hash comparison incomplete")
        elif pair[0][1] != pair[1][1]:
            report.issue(2, f"{title} {n} hash mismatch, verify with another trusted RPC")
        else:
            print(title, n, "hash matches public RPC")


def progression(local, public, comparison, l1, l2, r1, r2):
    for key in ("head", "finalized"):
        d, ref = delta(l1, l2, key), delta(r1, r2, key)
        for report, diff in ((local, d), (public, ref)):
            if report is None:
                continue
            if diff is None:
                report.issue(1, f"{key} progress unknown")
            else:
                print(f"{report.name} {key} progress: {diff:+d}")
                if diff <= 0:
                    report.issue(1, f"{key} did not advance in this window")
        if public is None:
            continue
        if d is None or ref is None:
            comparison.issue(1, f"{key} progress comparison incomplete")
        elif d <= 0 and ref > 0:
            comparison.issue(1, f"Only public {key} advanced, check local node")
        elif ref <= 0 and d > 0:
            comparison.issue(1, f"Only local {key} advanced, check reference RPC")
        elif ref <= 0 and d <= 0:
            comparison.issue(1, f"Neither {key} advanced, cause unconfirmed")


def sync_status(url):
    response = get(url, "eth_syncing")
    if response is False:
        return False
    if not isinstance(response, dict):
        raise ValueError()
    for field in ("startingBlock", "currentBlock", "highestBlock"):
        quantity(response[field])
    return True


def inspect_endpoint(name, url):
    """One sequential pass. Only validated values or sanitized errors are displayed."""
    checks = [
        ("eth_chainId", lambda: quantity(get(url, "eth_chainId"))),
        ("eth_blockNumber", lambda: quantity(get(url, "eth_blockNumber"))),
        ("eth_getBlockByNumber(latest)", lambda: block(url, "latest")),
        ("eth_getBlockByNumber(finalized)", lambda: block(url, "finalized")),
        ("eth_getBlockByNumber(0)", lambda: block(url, "0x0")),
        ("eth_syncing", lambda: sync_status(url)),
    ]
    results = {}
    level = 0
    print(f"\n{name}  |  method / elapsed / response", flush=True)
    for index, (method, query) in enumerate(checks):
        if index and url == PUBLIC:
            time.sleep(0.35)
        stop = False
        start = time.monotonic()
        try:
            result = query()
        except Exception as exc:
            if isinstance(exc, RpcError) and exc.code == -32601:
                note = "UNSUPPORTED (-32601)"
            elif isinstance(exc, (KeyError, ValueError, TypeError, AttributeError)):
                note = "INVALID RESPONSE"
            else:
                note = error_type(exc)
            level = max(level, 1)
            stop = index == 0 or note in {
                "HTTP 401", "HTTP 403", "HTTP 429", "DNS lookup failed",
                "TLS certificate verification failed", "TLS error", "ECONNREFUSED"
            }
        else:
            results[method] = result
            if method == "eth_chainId" and result != CHAIN:
                level = 2 if url != PUBLIC else 1
                note = f"WRONG CHAIN {result}, expected {CHAIN}"
                stop = True
            elif method == "eth_syncing":
                note = "OK, syncing" if result else "OK, not syncing"
                if result:
                    level = max(level, 1)
            elif isinstance(result, tuple):
                note = f"OK, block {result[0]}"
            else:
                note = f"OK, {result}"
        elapsed = (time.monotonic() - start) * 1000
        print(f"  {method:<33} {elapsed:8.1f} ms  {note}", flush=True)
        if stop:
            print(f"  Stopped. Remaining calls skipped: {len(checks) - index - 1}")
            break
    if results.get("eth_chainId") == CHAIN:
        heights = [results.get("eth_blockNumber")]
        for tag in ("latest", "finalized"):
            heights.append((results.get(f"eth_getBlockByNumber({tag})") or (None,))[0])
        if all(h is None for h in heights):
            print("  No usable block heights")
            level = 1
    print(f"{name.upper()} RPC:", ("OK", "WARNING", "CRITICAL")[level])
    return results, level


def rpc_inspector(local_url, only_local, lag):
    print("One sample per call, including connection and response time.")
    print("This checks RPC responses. Use doctor to measure chain progress.")
    local, level = inspect_endpoint("Local", local_url)
    if not only_local:
        public, other_level = inspect_endpoint("Public", PUBLIC)
        level = max(level, other_level)
        print("\nComparison")
        if local.get("eth_chainId") != CHAIN or public.get("eth_chainId") != CHAIN:
            print("  SKIPPED, could not confirm both chain IDs")
        else:
            for method in ("eth_blockNumber", "eth_getBlockByNumber(latest)",
                           "eth_getBlockByNumber(finalized)", "eth_getBlockByNumber(0)"):
                left, right = local.get(method), public.get(method)
                if left is None or right is None:
                    print(f"  {method}: unavailable")
                    continue
                if method == "eth_blockNumber":
                    gap = right - left
                else:
                    gap = right[0] - left[0]
                print(f"  {method}: public minus local {gap:+d}")
                if abs(gap) > lag:
                    level = max(level, 1)
                    print("    Gap above threshold. Samples are sequential, repeat with doctor.")
                if method in ("eth_getBlockByNumber(finalized)", "eth_getBlockByNumber(0)"):
                    if gap:
                        print("    Different heights, use doctor for common-height hash check")
                    elif left[1] == right[1]:
                        print(f"    Block {left[0]} hashes match")
                    else:
                        level = 2
                        print(f"    CRITICAL block {left[0]} hash mismatch, verify independently")
    print("RPC RESULT:", ("OK", "WARNING", "CRITICAL")[level],
          "(local only)" if only_local else "")
    return level


# Incident Tracker: one read-only network sample per UTC minute.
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
SAFE_ERRORS = {"timeout", "TLS error", "TLS certificate verification failed",
               "DNS lookup failed", "transport error (no error code)", "JSON-RPC error",
               "wrong chain", "invalid response", "connection error", "inconsistent heights",
               "other error", "not checked"}
SAFE_ERRORS.update(errno.errorcode.values())


def utc(t):
    return datetime.datetime.fromtimestamp(t, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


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


def collect(path, local_url, beacon_url, public, lag):
    with closing(connect_db(path, True)) as db:
        ts = int(time.time())
        if db.execute("SELECT 1 FROM samples WHERE minute=?", (ts // 60,)).fetchone():
            if path == DB:
                publish_summary(db)
            print("Already sampled this minute")
            return 0
        reading = collect_data(local_url, beacon_url, public)
        changes = record(db, ts, reading, lag)
        if path == DB:
            publish_summary(db)
        print(utc(ts), evidence(reading), "open incidents:",
              db.execute("SELECT count(*) FROM incidents WHERE ended IS NULL").fetchone()[0])
        for change in changes:
            print(change)
    # A successful collection counts as a successful systemd job even on a node outage.
    return 0


def rate(good, total):
    if not total:
        return "n/a"
    return f"{good}/{total} ({100 * good / total:.2f}%)"


def stats_line(db, minutes, label, now):
    # Exactly N scheduled UTC minute buckets, including the current minute.
    v = db.execute("""SELECT count(*) AS samples, count(pe) AS remote,
              sum(le='') AS lok, sum(pe='') AS pok, sum(beacon='ok') AS cok
              FROM samples WHERE minute BETWEEN ? AND ?""",
              (now // 60 - minutes + 1, now // 60)).fetchone()
    count = v["samples"]
    return (f"{label} | coverage {count}/{minutes} | local {rate(v['lok'], count)} | "
            f"public {rate(v['pok'], v['remote'])} | Casimir {rate(v['cok'], count)}")


def incident_line(v):
    end = utc(v["ended"]) if v["ended"] is not None else "OPEN, last seen " + utc(v["last_seen"])
    return f"#{v['id']} {v['kind']} {utc(v['started'])} -> {end} | {v['detail']}"


def history_view(db, command, limit, now):
    db.execute("BEGIN")
    last = db.execute("SELECT * FROM samples ORDER BY minute DESC LIMIT 1").fetchone()
    if last is None:
        return "No samples yet."
    age = now - last["ts"]
    age_note = "STALE" if age > 150 else ("CHECK CLOCK" if age < 0 else "recent")
    opened = db.execute("SELECT count(*) FROM incidents WHERE ended IS NULL").fetchone()[0]
    out = [f"QMS Parallax {VERSION} | Testnet 2 | chain {CHAIN} | UTC",
           f"Last sample {utc(last['ts'])} ({age_note}) | open incidents {opened}",
           "Head/finalized " + evidence(last) + " | L local, P public"]
    if command in ("status", "report"):
        remote = "skipped" if last["pe"] is None else (last["pe"] or "ok")
        out.append(f"Latest checks | local {last['le'] or 'ok'} | public {remote} | Casimir {last['beacon']}")
    if command == "history":
        out = out[:2]
        for r in db.execute("SELECT * FROM samples ORDER BY minute DESC LIMIT ?", (limit,)):
            p = "skipped" if r["pe"] is None else (r["pe"] or "ok")
            out.append(f"{utc(r['ts'])} {evidence(r)} local={r['le'] or 'ok'} public={p} Casimir={r['beacon']}")
    if command in ("status", "report"):
        hashes = {None: "unknown", 1: "match", 0: "MISMATCH"}
        out.append("Finalized hash: " + hashes[last["same"]] +
                   (f" at {last['common']}" if last["common"] is not None else ""))
        for mins, label in ((1440, "24h"), (10080, "7d"), (43200, "30d")):
            out.append(stats_line(db, mins, label, now))
        out.append("RPC = valid chain/head/finalized samples. Casimir = in sync. Missing minutes excluded.")
    if command != "history":
        if command == "status":
            rows = db.execute("SELECT * FROM incidents WHERE ended IS NULL ORDER BY last_seen DESC,id DESC LIMIT ?", (limit,))
        else:
            rows = db.execute("""SELECT * FROM incidents ORDER BY (ended IS NULL) DESC,
                                coalesce(ended,last_seen) DESC,id DESC LIMIT ?""", (limit,))
        events = list(rows)
        if events:
            out.append("Incident times are observations. Gaps can hide recovery.")
            for v in events:
                line = incident_line(v)
                if command == "report" and len("\n".join(out)) + len(line) > 1820:
                    out.append("More events omitted.")
                    break
                out.append(line)
                if command == "incidents" and v["first_detail"] != v["detail"]:
                    out.append("  On detection: " + v["first_detail"])
        elif command == "incidents":
            out.append("No incidents recorded.")
    return "\n".join(out)


SERVICE = """[Unit]
Description=QMS Parallax minute sample
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
DynamicUser=yes
StateDirectory=qms-parallax
StateDirectoryMode=0700
UMask=0077
ExecStart=/usr/bin/python3 -I -B /usr/local/bin/qms-parallax collect
TimeoutStartSec=50s
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
PrivateDevices=yes
ProtectKernelTunables=yes
ProtectKernelModules=yes
ProtectControlGroups=yes
RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6 AF_NETLINK
RestrictSUIDSGID=yes
CapabilityBoundingSet=
"""

TIMER = """[Unit]
Description=Check QMS once per UTC minute

[Timer]
OnCalendar=*-*-* *:*:17 UTC
AccuracySec=1s
Unit=qms-parallax.service

[Install]
WantedBy=timers.target
"""


def place_files(files):
    # Publish complete files and never overwrite an unknown binary/unit.
    for path, data, mode in files:
        if os.path.lexists(path):
            if path.is_symlink() or not path.is_file() or path.read_bytes() != data:
                raise RuntimeError("Existing file differs: " + str(path))
    for path, data, mode in files:
        if not os.path.lexists(path):
            path.parent.mkdir(mode=0o755, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=path.parent) as temp:
                temp.write(data)
                temp.flush()
                os.fchmod(temp.fileno(), mode)
                os.link(temp.name, path)


# Telegram is optional. No credentials in the program, command line or collector.
import getpass
import hashlib
import secrets
import warnings

TARGET = Path("/usr/local/bin/qms-parallax")
UNITS = Path("/etc/systemd/system")
CONFIG = Path("/etc/qms-parallax")
PORTS = CONFIG / "ports.json"
PRIVATE = CONFIG / "private"
CREDENTIAL = PRIVATE / "telegram.json"
SUMMARY = Path(DB).parent / "alerts.json"
ALERTS = "qms-parallax-alerts"
ALERT_STATE = Path("/var/lib/qms-parallax-alerts/delivery.json")
OLD_SHA = "971adec19b51b900e2e9e1df1dcf89119bf510bd985085f9edd5c8bee0f188d3"
LABELS = {
    "local_rpc": "Local RPC check failed",
    "public_rpc": "Reference RPC check failed",
    "casimir_api": "Casimir unavailable",
    "casimir_sync": "Casimir behind or syncing",
    "hash_check": "Hash check incomplete",
    "hash_mismatch": "Finalized hashes differ. Verify independently",
    "height_gap_head": "Head height gap",
    "height_gap_finalized": "Finalized height gap",
    "stale": "Monitoring samples overdue",
}
for side in ("local", "public"):
    for field in ("head", "finalized"):
        for suffix, description in (("stall", "no progress"), ("decrease", "height decreased")):
            LABELS[f"{side}_{field}_{suffix}"] = f"{side.title()} {field}: {description}"


def atomic(path, data, mode=0o600):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        try:
            f.write(data)
            f.flush()
            os.fchmod(f.fileno(), mode)
            os.fsync(f.fileno())
            f.close()
            os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)


RECOVERY = {
    "local_rpc": "Local RPC checks passed",
    "public_rpc": "Reference RPC checks passed",
    "casimir_api": "Casimir is responding again",
    "casimir_sync": "Casimir is in sync",
    "hash_check": "Finalized hash comparison is available",
    "hash_mismatch": "Compared finalized hashes now match",
    "height_gap_head": "Head gap within threshold",
    "height_gap_finalized": "Finalized gap within threshold",
    "stale": "Fresh monitoring samples available",
}
for side in ("local", "public"):
    for field in ("head", "finalized"):
        RECOVERY[f"{side}_{field}_stall"] = f"{side.title()} {field} advanced"
        RECOVERY[f"{side}_{field}_decrease"] = f"{side.title()} {field} no longer decreasing"


def timeout_level(db):
    # A failure is one observation, even if multiple RPC methods timed out.
    rows = db.execute("SELECT minute,ts,pe FROM samples ORDER BY minute DESC LIMIT 8").fetchall()
    if not rows or rows[0]["pe"] is None:
        return "unknown"
    last = rows[0]
    count = 0
    for r in rows:
        if last["minute"] - r["minute"] != count or not r["pe"]:
            break
        if count and prior_ts - r["ts"] > 95:
            break
        if not all(item in ("head=timeout", "chain=timeout", "final=timeout")
                   for item in r["pe"].split(",")):
            if not count:
                return "immediate"
            break
        count += 1
        prior_ts = r["ts"]
        if count >= 6 and last["ts"] - r["ts"] >= 300:
            return "critical"
    return "warning" if count >= 3 else "pending"


def publish_summary(db):
    with db:
        db.execute("BEGIN")
        ts = db.execute("SELECT max(ts) FROM samples").fetchone()[0]
        active = sorted(r[0] for r in db.execute(
            "SELECT kind FROM incidents WHERE ended IS NULL") if r[0] in LABELS and r[0] != "stale")
        snapshot = {"ts": ts, "active": active}
        if "public_rpc" in active:
            snapshot["public_level"] = timeout_level(db)
    if ts is not None:
        atomic(SUMMARY, json.dumps(snapshot).encode())


def transition(previous, snapshot, now, was_critical=False):
    old = set(previous)
    ts, current = snapshot["ts"], set(snapshot["active"])
    if type(ts) is not int or not current <= (LABELS.keys() - {"stale"}) or not old <= LABELS.keys():
        raise ValueError()
    level = snapshot.get("public_level", "unknown")
    if level not in ("unknown", "pending", "warning", "critical", "immediate"):
        raise ValueError()
    fresh = 0 <= now - ts <= 150
    if not fresh:
        current = old | {"stale"}
    elif level in ("pending", "unknown") and "public_rpc" not in old:
        current.discard("public_rpc")
    # Keep a delivered warning open across gaps. Only a confirmed good
    # observation closes the incident in the collector.
    critical = "public_rpc" in current and (was_critical or (fresh and level == "critical"))
    escalation = critical and not was_critical
    opened, closed = current - old, old - current
    if not (opened or closed or escalation):
        return sorted(current), None, critical
    lines = ["QMS Parallax"]
    if escalation:
        opened.discard("public_rpc")
        lines += ["CRITICAL", "- Reference RPC checks keep timing out (at least 5 min)"]
    elif "public_rpc" in opened and level == "warning":
        opened.remove("public_rpc")
        lines += ["WARNING", "- Reference RPC timeouts in 3 or more consecutive checks"]
    if "hash_mismatch" in opened:
        opened.remove("hash_mismatch")
        lines += ["CRITICAL", "- " + LABELS["hash_mismatch"]]
    if opened:
        lines.append("ALERT")
        lines.extend("- " + LABELS[k] for k in sorted(opened))
    if closed:
        lines.append("RECOVERED")
        lines.extend("- " + RECOVERY[k] for k in sorted(closed))
    if current - old or escalation:
        lines.append("Check the local report.")
    return sorted(current), "\n".join(lines), critical


class AlertError(Exception):
    pass


def valid_token(token):
    return isinstance(token, str) and re.fullmatch(r"[1-9][0-9]{4,19}:[a-zA-Z0-9_-]{25,100}", token)


def telegram(token, method, params):
    if not valid_token(token) or method not in ("getMe", "getWebhookInfo", "getUpdates", "sendMessage"):
        raise AlertError("Invalid bot configuration")
    try:
        request = http.Request("https://api.telegram.org/bot" + token + "/" + method,
                               json.dumps(params).encode(), {"Content-Type": "application/json"})
        with opener.open(request, timeout=8) as response:
            result = json.loads(response.read(2**20))
        if result.get("ok") is True:
            return result["result"]
    except HTTPError as e:
        raise AlertError("Telegram HTTP " + str(e.code)) from None
    except Exception:
        raise AlertError("Telegram request failed") from None
    raise AlertError("Telegram rejected request")


def send_private(token, recipient, text):
    if type(recipient) is not int or not 0 < recipient < 2**53:
        raise AlertError("Only a personal chat is allowed")
    answer = telegram(token, "sendMessage", {
        "chat_id": recipient, "text": text, "protect_content": True,
        "link_preview_options": {"is_disabled": True}})
    if answer["chat"]["type"] != "private" or answer["chat"]["id"] != recipient:
        raise AlertError("Unexpected chat response")


def match_pair(updates, challenge, start):
    choices = set()
    for update in updates:
        message = update.get("message") or {}
        chat, sender = message.get("chat", {}), message.get("from", {})
        cid = chat.get("id")
        if (message.get("text") == challenge and chat.get("type") == "private"
                and type(cid) is int and 0 < cid < 2**53 and sender.get("id") == cid
                and sender.get("is_bot") is False and "forward_origin" not in message
                and start - 30 <= message.get("date", 0) <= start + 330):
            choices.add(cid)
    if len(choices) != 1:
        raise AlertError("No unique private match. Start pairing again with a new code.")
    return choices.pop()


def hidden(prompt):
    if not sys.stdin.isatty() or not sys.stderr.isatty():
        raise AlertError("Use an interactive SSH terminal")
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        return getpass.getpass(prompt).strip()


def pair():
    if os.path.lexists(CREDENTIAL):
        raise AlertError("Already paired. Run telegram-off before changing the bot.")
    print("Step 1/3 - Create your own bot")
    print("Open https://t.me/BotFather in Telegram. Send /newbot.")
    print("Choose a display name and an available username ending in bot.")
    print("Copy the token. Paste it only at the hidden prompt here. Do not share it.")
    print("Use a NEW dedicated bot. Setup checks the private chat once using getUpdates.")
    print("Step 2/3 - Connect the bot")
    token = hidden("Dedicated bot token (hidden): ")
    if not valid_token(token):
        raise AlertError("Invalid token format")
    bot = telegram(token, "getMe", {})
    if not bot.get("is_bot") or not re.fullmatch(r"[A-Za-z0-9_]{3,64}", bot["username"]):
        raise AlertError("Invalid bot identity")
    if telegram(token, "getWebhookInfo", {}).get("url"):
        raise AlertError("This bot already uses a webhook. Use a new dedicated bot.")
    print("Step 3/3 - Verify your private chat")
    start, challenge = int(time.time()), secrets.token_hex(12)
    print("Open the private chat with @" + bot["username"] + " and press Start.")
    print("Send only this one-time code to that bot within five minutes:")
    print(challenge, flush=True)
    input("After sending, press Enter to verify and request a test message: ")
    if not 0 <= time.time() - start <= 300:
        raise AlertError("Pairing expired")
    updates = telegram(token, "getUpdates", {"limit": 100, "timeout": 0})
    cid = match_pair(updates, challenge, start)
    confirm = str(secrets.randbelow(900000) + 100000)
    send_private(token, cid, "QMS Parallax pairing test. Enter this code only in your VPS terminal: " + confirm)
    verified = hidden("Enter the six digits received in Telegram (hidden): ")
    if verified != confirm or not 0 <= time.time() - start <= 600:
        raise AlertError("Pairing cancelled. No configuration saved.")
    PRIVATE.mkdir(mode=0o700, exist_ok=True)
    if PRIVATE.is_symlink() or PRIVATE.stat().st_uid != 0 or PRIVATE.stat().st_mode & 0o077:
        raise AlertError("Private directory ownership or mode invalid")
    info = {"token": token, "chat": cid, "generation": secrets.token_hex(16)}
    atomic(CREDENTIAL, json.dumps(info).encode())
    print("Private chat verified. Alerts OFF until enabled. To enable later: qms-parallax telegram-enable")


def deliver(credentials, state, now):
    config = json.loads((credentials / "bot").read_text())
    snapshot = json.loads((credentials / "snapshot").read_text())
    prior = json.loads(state.read_text()) if state.exists() else {}
    old = prior["active"] if prior.get("generation") == config["generation"] else []
    was_critical = bool("public_rpc" in old and prior.get("public_critical"))
    current, text, critical = transition(old, snapshot, now, was_critical)
    if text:
        send_private(config["token"], config["chat"], text)
    if text or prior.get("generation") != config["generation"]:
        atomic(state, json.dumps({"active": current, "generation": config["generation"], "public_critical": critical}).encode())
    print("Private alert delivered" if text else "No alert change")


ALERT_SERVICE = """[Unit]
Description=QMS Parallax private Telegram alerts
After=network-online.target
ConditionPathExists=/etc/qms-parallax/private/telegram.json

[Service]
Type=oneshot
DynamicUser=yes
StateDirectory=qms-parallax-alerts
StateDirectoryMode=0700
UMask=0077
LoadCredential=bot:/etc/qms-parallax/private/telegram.json
LoadCredential=snapshot:/var/lib/private/qms-parallax/alerts.json
ExecStart=/usr/bin/python3 -I -B /usr/local/bin/qms-parallax telegram-send
TimeoutStartSec=20s
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
PrivateDevices=yes
ProtectKernelTunables=yes
ProtectKernelModules=yes
ProtectControlGroups=yes
RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6 AF_NETLINK
RestrictSUIDSGID=yes
CapabilityBoundingSet=
LimitCORE=0
"""

ALERT_TIMER = """[Unit]
Description=Check for private QMS alert transitions

[Timer]
OnCalendar=*-*-* *:*:52 UTC
AccuracySec=1s
Unit=qms-parallax-alerts.service

[Install]
WantedBy=timers.target
"""


def systemctl(*args):
    subprocess.run(["/usr/bin/systemctl", *args], check=True, timeout=75)


def require_root():
    if os.geteuid() or not Path("/run/systemd/system").is_dir():
        raise RuntimeError("Requires a root terminal on the systemd host")


def is_active(unit):
    return subprocess.run(["/usr/bin/systemctl", "is-active", "--quiet", unit],
                          timeout=10).returncode == 0


def telegram_command(cmd):
    # Never print tracebacks, request URLs or configuration values in this path.
    try:
        if cmd == "telegram-preview":
            print("OFFLINE EXAMPLE")
            state, first, _ = transition([], {"ts": 60, "active": ["public_rpc"], "public_level": "warning"}, 60)
            print(first, transition(state, {"ts": 120, "active": []}, 120)[1], sep="\n\n")
            return 0
        if cmd == "telegram-send":
            if os.geteuid() == 0 or not os.environ.get("CREDENTIALS_DIRECTORY"):
                raise AlertError("Sender runs only in the isolated service")
            deliver(Path(os.environ["CREDENTIALS_DIRECTORY"]), ALERT_STATE, int(time.time()))
            return 0
        require_root()
        timer, service = ALERTS + ".timer", ALERTS + ".service"
        if cmd == "telegram-status":
            print("Paired:", "yes" if CREDENTIAL.is_file() else "no")
            print("Telegram timer:", "ON" if is_active(timer) else "OFF")
        elif cmd == "telegram-off":
            systemctl("disable", "--now", timer)
            systemctl("stop", service)
            CREDENTIAL.unlink(missing_ok=True)
            print("Telegram disabled. Local pairing removed. Revoke the bot in BotFather if needed.")
        elif cmd == "telegram-setup":
            if not CONFIG.is_dir() or CONFIG.is_symlink() or CONFIG.stat().st_uid != 0 or CONFIG.stat().st_mode & 0o022:
                raise AlertError("Install Parallax first and check configuration directory permissions")
            if is_active(timer):
                raise AlertError("Disable existing alerts first")
            pair()
            print("Only incident categories and recovery messages go to your private chat.")
            print("Telegram sees bot traffic and the sending IP. No commands or incoming listener.")
            if input("Enable automated messages, including current open alerts? [y/N] ").strip().lower() in ("y","yes"):
                return telegram_command("telegram-enable")
        elif cmd == "telegram-enable":
            if not CREDENTIAL.is_file():
                raise AlertError("Run telegram-setup first")
            if not SUMMARY.is_file() or not 0 <= time.time() - SUMMARY.stat().st_mtime <= 150:
                raise AlertError("Wait for a fresh collector sample and check status")
            systemctl("start", service)
            systemctl("enable", "--now", timer)
            systemctl("is-active", timer)
            print("Private Telegram alerts ON")
        return 0
    except (Exception, KeyboardInterrupt) as exc:
        print("Telegram:", str(exc) if isinstance(exc, AlertError) else "operation failed or cancelled",
              file=sys.stderr)
        return 3


def parse_ports(pair):
    if any(type(p) is not int or not 1 <= p <= 65535 for p in pair):
        raise ValueError("Set two local ports in the range 1-65535")
    return pair


def old_ports(source):
    # Only a byte-identical v0.3.0 release is eligible for automatic migration.
    if hashlib.sha256(source).hexdigest() != OLD_SHA:
        raise RuntimeError("Unknown local version. Existing installation left intact.")
    fields = [re.search(r'add_argument\("--' + name + r'-port", type=int, default=(\d+)\)', source.decode())
              for name in ("rpc", "casimir")]
    if not all(fields):
        raise RuntimeError("Previous port defaults could not be read")
    return parse_ports(tuple(int(m[1]) for m in fields))


def choose_ports(a):
    rpc, beacon = a.rpc_port, a.casimir_port
    if rpc is None or beacon is None:
        if PORTS.exists():
            d = json.loads(PORTS.read_text())
            rpc = d["rpc"] if rpc is None else rpc
            beacon = d["casimir"] if beacon is None else beacon
        elif a.command == "upgrade" and TARGET.is_file():
            return old_ports(TARGET.read_bytes())
        elif a.command == "install" and sys.stdin.isatty():
            if rpc is None:
                rpc = int(input("Local QMS execution HTTP RPC port: "))
            if beacon is None:
                beacon = int(input("Local Casimir REST port: "))
    if a.command == "rpc" and type(rpc) is int and 1 <= rpc <= 65535:
        return rpc, None
    return parse_ports((rpc, beacon))


def optional_setup():
    print("Telegram is optional. Use a separate bot for this installation.")
    print("Keep alerts off by pressing Enter. Set up later with qms-parallax telegram-setup.")
    if sys.stdin.isatty():
        try:
            if input("Set up Telegram notifications now? [y/N] ").strip().lower() in ("yes","y"):
                return telegram_command("telegram-setup")
        except (EOFError, KeyboardInterrupt):
            pass
    print("Telegram OFF. No bot credentials required.")
    return 0


def install_v4(a):
    require_root()
    upgrade = a.command == "upgrade"
    if a.db != DB or a.local_only or a.lag != 5:
        raise RuntimeError("Use the default system database, comparison and lag settings for install/upgrade")
    script = Path(__file__).read_bytes()
    service, timer = APP + ".service", APP + ".timer"
    base_units = [(UNITS / service, SERVICE.encode(), 0o644), (UNITS / timer, TIMER.encode(), 0o644)]
    alerts_units = [(UNITS / (ALERTS + ".service"), ALERT_SERVICE.encode(), 0o644),
                    (UNITS / (ALERTS + ".timer"), ALERT_TIMER.encode(), 0o644)]
    if CONFIG.is_symlink() or (CONFIG.exists() and
        (CONFIG.stat().st_uid != 0 or CONFIG.stat().st_mode & 0o022)):
        raise RuntimeError("Untrusted configuration directory")
    if TARGET.is_symlink() or any(p.is_symlink() for p, _, _ in base_units + alerts_units):
        raise RuntimeError("Unexpected symlink, install cancelled")
    original = TARGET.read_bytes() if TARGET.is_file() else None
    if original == script and PORTS.is_file() and all(
            p.is_file() and p.read_bytes() == b for p, b, _ in base_units + alerts_units):
        print("This release is already installed. Existing settings unchanged.")
        return 0
    if upgrade and original and hashlib.sha256(original).hexdigest() == "5abe06079a6ff5adff0feb8a90739104d8a07a9c75fc58ea3a038fb55e16d7c6":
        # Patch only the executable. No reload, new sample, sender run,
        # database migration, token access or Telegram re-pairing.
        if not all(p.is_file() and p.read_bytes() == b for p,b,_ in base_units + alerts_units):
            raise RuntimeError("Expected unmodified v0.4.0 units")
        if not PORTS.is_file() or PORTS.is_symlink() or not is_active(timer):
            raise RuntimeError("Check the existing configuration and collector timer")
        if (a.rpc_port,a.casimir_port) != parse_ports(tuple(json.loads(PORTS.read_text())[k] for k in ("rpc","casimir"))):
            raise RuntimeError("Patch must preserve the configured ports")
        with closing(connect_db(DB)) as db:
            if db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise RuntimeError("Database check failed")
        place_files([(CONFIG / "previous-v040.py", original, 0o600)])
        atomic(TARGET,script,0o755)
        try:
            for cmd in ("--version", "status", "telegram-preview"):
                subprocess.run(["/usr/bin/python3", "-I", "-B", str(TARGET), cmd,
                                *(["--db", str(DB)] if cmd == "status" else [])],
                               stdout=subprocess.DEVNULL, timeout=15, check=True)
        except BaseException:
            atomic(TARGET,original,0o755)
            print("Patch failed. Original executable restored.",file=sys.stderr)
            raise
        print("QMS Parallax 0.4.1 installed. Timers, pairing and database unchanged.")
        print("Timeout filtering starts with the next collector sample.")
        return 0
    if any(os.path.lexists(p) for p in [CREDENTIAL, ALERT_STATE.parent, Path("/var/lib/private") / ALERTS]):
        raise RuntimeError("Existing notifier state detected, inspect it before installing")
    if upgrade:
        if not original or not all(p.is_file() and p.read_bytes() == b for p,b,_ in base_units):
            raise RuntimeError("Expected unchanged v0.3 collector files")
        if (a.rpc_port,a.casimir_port) != old_ports(original):
            raise RuntimeError("Upgrade must keep the existing ports")
        if not is_active(timer):
            raise RuntimeError("Collector timer is inactive, inspect it first")
        with closing(connect_db(DB)) as db:
            if db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise RuntimeError("Database check failed")
    elif original or any(os.path.lexists(p) for p in (Path(DB).parent, Path("/var/lib/private") / APP)):
        raise RuntimeError("Existing Parallax installation. Use upgrade from v0.3.0.")
    for p, _, _ in alerts_units + ([] if upgrade else base_units):
        if any(os.path.lexists(Path(d) / p.name) for d in
                ("/usr/lib/systemd/system", "/run/systemd/system", "/usr/local/lib/systemd/system")):
            raise RuntimeError("Conflicting systemd unit")
    config = json.dumps({"rpc": a.rpc_port, "casimir": a.casimir_port}).encode()
    files = [*alerts_units, (PORTS,config,0o644)]
    if upgrade:
        files.append((CONFIG / "previous-v030.py",original,0o600))
    else:
        files.extend(base_units + [(TARGET, script, 0o755)])
    subprocess.run(["/usr/bin/python3", "-I", "-B", str(Path(__file__).resolve()), "--version"],
                   check=True, timeout=10)
    if not CONFIG.exists():
        CONFIG.mkdir(mode=0o755)
        CONFIG.chmod(0o755)
    if not CONFIG.stat().st_mode & 0o001:
        raise RuntimeError("Collector must be able to traverse the port configuration directory")
    place_files(files)
    if upgrade:
        atomic(TARGET,script,0o755)
    try:
        systemctl("daemon-reload")
        systemctl("start", service)
        if upgrade and not SUMMARY.exists():
            # An already running old oneshot may have completed during replacement.
            systemctl("start",service)
        if not SUMMARY.is_file():
            raise RuntimeError("Collector did not publish a local snapshot")
        if not upgrade:
            systemctl("enable","--now",timer)
        systemctl("is-active",timer)
    except BaseException:
        if upgrade:
            atomic(TARGET,original,0o755)
            print("Original executable restored. History was retained.",file=sys.stderr)
        raise
    print("QMS Parallax 0.4.1 installed. Collector timer active.")
    return optional_setup()


def tracking_command(a, local):
    if a.command in ("install", "upgrade"):
        return install_v4(a)
    if a.command == "collect":
        return collect(a.db, local, f"http://127.0.0.1:{a.casimir_port}", not a.local_only, a.lag)
    if not Path(a.db).is_file():
        print("No history database. Run install or collect with a writable --db file.")
        return 1
    with closing(connect_db(a.db)) as db:
        print(history_view(db, a.command, a.limit, int(time.time())))
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", nargs="?", choices=["doctor", "rpc", "collect", "status", "history", "incidents", "report", "install", "upgrade",
                        "telegram-setup","telegram-status","telegram-enable","telegram-off","telegram-preview","telegram-send"], default="doctor",
                        help="doctor by default. install sets up a systemd timer, collect records one sample")
    parser.add_argument("--version", action="version", version="QMS Parallax " + VERSION)
    parser.add_argument("--db", default=DB, help="SQLite path for collect and history commands")
    parser.add_argument("--limit", type=int, default=10, help="Rows to display, 1 to 100")
    parser.add_argument("--rpc-port", type=int, default=None)
    parser.add_argument("--casimir-port", type=int, default=None)
    parser.add_argument("--interval", type=int, default=45, help="Seconds between samples; 0 skips progress")
    parser.add_argument("--lag", type=int, default=5, help="Preview lag warning threshold in blocks")
    parser.add_argument("--local-only", action="store_true")
    parser.add_argument("--no-docker", action="store_true")
    a = parser.parse_args()
    if a.command.startswith("telegram-"):
        return telegram_command(a.command)
    if a.command in ("install","upgrade","collect","rpc","doctor"):
        try:
            a.rpc_port, a.casimir_port = choose_ports(a)
        except (OSError, TypeError, ValueError, KeyError, RuntimeError, EOFError):
            parser.error("Check --rpc-port and --casimir-port, installed settings or v0.3 source")
    if not 0 <= a.interval <= 3600 or a.lag < 0:
        parser.error("Invalid interval or lag")
    if not 1 <= a.limit <= 100:
        parser.error("Limit must be 1 to 100")
    if a.command not in ("doctor", "rpc"):
        try:
            return tracking_command(a, f"http://127.0.0.1:{a.rpc_port}")
        except (OSError, RuntimeError, ValueError, sqlite3.Error, subprocess.SubprocessError) as exc:
            print(f"Parallax {a.command} failed: {type(exc).__name__}: {exc}", file=sys.stderr)
            return 3
    report = Report("Local")
    public = None if a.local_only else Report("Public RPC")
    comparison = Report("Comparison")
    local = f"http://127.0.0.1:{a.rpc_port}"
    title = "RPC Inspector" if a.command == "rpc" else "Node Doctor"
    print(f"QMS Parallax 0.4.1 preview | {title} |", datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"))
    if a.command == "rpc":
        return rpc_inspector(local, a.local_only, a.lag)
    report.read("Resources", lambda: resources(report))
    if not a.no_docker:
        containers(report)
    else:
        report.issue(1, "Docker checks skipped")
    s = report.read("Casimir", lambda: casimir(f"http://127.0.0.1:{a.casimir_port}"))
    if s is not None:
        print("Casimir syncing", s[0], "distance", s[1])
        if s[0] or s[1]:
            report.issue(1, "Casimir is syncing or behind")
    l1 = sample(report, local, True)
    if l1 is not None:
        peers = report.read("Reth peer count", lambda: quantity(get(local, "net_peerCount")))
        print("Reth peers:", peers)
        if peers == 0:
            report.issue(0, "Zero Reth peers alone does not establish a fault")
    r1 = sample(public, PUBLIC) if public else None
    l2, r2 = l1, r1
    if a.interval:
        print(f"Waiting {a.interval}s for progress check...", flush=True)
        time.sleep(a.interval)
        l2 = sample(report, local, True)
        r2 = sample(public, PUBLIC) if public else None
        progression(report, public, comparison, l1, l2, r1, r2)
    else:
        report.issue(1, "Snapshot only, progress not verified")
    if public:
        compare(comparison, report, public, l2, r2, a.lag, local)
    if l2 and l2[1]:
        age = int(time.time()) - l2[1][2]
        print("Local finalized block age (seconds):", age)
        if age > 300 or age < -30:
            report.issue(1, "Finalized block age outside preview threshold, check clock/network")
    report.summary()
    if public:
        public.summary()
        comparison.summary()
    else:
        print("PUBLIC RPC / COMPARISON: SKIPPED")
    status = max(report.level, public.level if public else 0, comparison.level)
    label = ("HEALTHY", "WARNING", "CRITICAL")[status]
    print("RESULT:", label, "(local only)" if not public else "")
    return status


if __name__ == "__main__":
    raise SystemExit(main())
