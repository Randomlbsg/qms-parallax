"""Optional Telegram setup. Run in the same terminal as the web agent installer."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile

TARGET = Path("/usr/local/bin/qms-parallax")
LOCAL_SOURCE = r'''__PARALLAX_RELEASE__'''


def ports():
    # Read a user installation's overrides as its owner, before sudo.
    base = Path("/usr/local/lib") if os.geteuid() == 0 else Path.home()/".local/share"
    path = base/"qms-parallax-link/link-ports.json"
    if not os.path.lexists(path):
        return 8545, 5052
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 4096:
        raise ValueError()
    data = json.loads(path.read_bytes())
    return data["rpc"], data["casimir"]


def sync_agent():
    # A user-writable path is never executed by the privileged installer.
    agent=Path("/usr/local/lib/qms-parallax-link/agent.py")
    if agent.is_file() and not agent.is_symlink() and agent.resolve()==agent and all(
            path.stat().st_uid==0 and not path.stat().st_mode & 0o022 for path in (agent,*agent.parents)):
        if hashlib.sha256(agent.read_bytes()).hexdigest()=="__LINK_SHA__":
            subprocess.run(["/usr/bin/python3","-I","-B",str(agent),"update"],check=True,timeout=40)


def start(pair):
    rpc, beacon = pair
    if any(type(n) is not int or not 1 <= n <= 65535 for n in pair) or rpc == beacon:
        raise SystemExit("Check your web agent port settings.")
    if os.geteuid():
        print("Local Parallax needs administrator access (sudo).", flush=True)
        return subprocess.call(["sudo", "/usr/bin/python3", "-I", "-B", str(Path(__file__).resolve()),
                                str(rpc), str(beacon)])
    if not os.path.lexists(TARGET):
        print(f"Installing local Parallax with Reth {rpc} and Casimir {beacon}.", flush=True)
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp)/"parallax.py"
            script.write_bytes(LOCAL_SOURCE.encode())
            result=subprocess.call(["/usr/bin/python3", "-I", "-B", str(script), "install",
                                    "--rpc-port", str(rpc), "--casimir-port", str(beacon)])
            if result==0:
                sync_agent()
            return result
    if (TARGET.is_symlink() or not TARGET.is_file() or TARGET.stat().st_uid != 0
            or TARGET.stat().st_mode & 0o022 or TARGET.read_bytes() != LOCAL_SOURCE.encode()):
        raise SystemExit("Different local Parallax installation. Check its version. Nothing changed.")
    app = runpy.run_path(str(TARGET))
    credential = app["CREDENTIAL"]
    if not os.path.lexists(credential):
        return app["telegram_command"]("telegram-setup")
    # Reuse the existing private sender without modifying the pairing, timer or incident state.
    if (credential.is_symlink() or not credential.is_file() or credential.stat().st_uid != 0
            or credential.stat().st_mode & 0o077):
        raise SystemExit("Check local Telegram configuration permissions.")
    config = json.loads(credential.read_bytes())
    app["send_private"](config["token"], config["chat"], "QMS Parallax · Test notification ✓")
    print("Telegram accepted the test. Check your private chat.")
    return app["telegram_command"]("telegram-status")


if __name__ == "__main__":
    try:
        if not sys.stdin.isatty() or not sys.stderr.isatty():
            raise SystemExit("Run in an interactive terminal.")
        if len(sys.argv) == 1:
            pair = ports() if not os.path.lexists(TARGET) else (8545, 5052)
        elif len(sys.argv) == 3 and not os.geteuid():
            pair = tuple(map(int, sys.argv[1:]))
        else:
            raise SystemExit("Copy the setup command from My Node.")
        raise SystemExit(start(pair))
    except (Exception, KeyboardInterrupt):
        raise SystemExit("Setup or test failed. Check local Parallax, sudo and Telegram connectivity.")
