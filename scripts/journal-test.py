"""Use an isolated SQLite journal and the real tracker. No live RPC, credentials or systemd jobs."""
from pathlib import Path
import runpy, tempfile, time, json
from unittest.mock import patch
agent=runpy.run_path("source/agent.py")
g=agent["payload"].__globals__
now=int(time.time())//60*60
ok=dict(lh=300,lf=298,ph=300,pf=298,le="",pe="",beacon="ok",distance=0,common=298,same=1,hash_error=None)
with tempfile.TemporaryDirectory() as tmp:
    base=Path(tmp)
    g["DB"]=str(base/"history.sqlite3")
    with patch.dict(g,reading=lambda:ok),patch("time.time",return_value=now-900):
        first=agent["payload"](base,None)
        assert not first["incidents"]
        g["reading"]=lambda:1/0
        assert first==agent["payload"](base,None)
    with agent["closing"](agent["connect_db"](g["DB"],True)) as db:
        def add(offset,**kw):
            agent["record"](db,now+offset,{**ok,**kw})
            return agent["snapshot"](db)
        event=add(-840,le="not public",lh=None,lf=None,common=None,same=None)
        assert event["rpc"]=="down" and ["local_rpc",now-840,None] in event["incidents"]
        gap=add(-780,ph=310,pf=308)
        assert ["height_gap_head",now-780,None] in gap["incidents"]
        failed=add(-720,ph=None,pf=None,pe="head=timeout",common=None,same=None)
        assert ["height_gap_head",now-780,None] in failed["incidents"]
        assert ["public_rpc",now-720,None] in failed["incidents"]
        for i in range(7):
            stalled=add(-660+i*60,lh=301+i,ph=301+i,pf=299+i)
        assert any(k=="local_finalized_stall" and end is None for k,start,end in stalled["incidents"])
        stale=add(-240,lh=None,lf=None,same=None,le="not public",common=None)
        assert any(k=="local_finalized_stall" and end is None for k,start,end in stale["incidents"])
        fixed=add(-60,lh=311,lf=309,ph=311,pf=309,common=309)
        assert any(k=="local_finalized_stall" and end==now-60 for k,start,end in fixed["incidents"])
        with db:
            db.execute("INSERT INTO incidents(kind,started,last_seen,ended,first_detail,detail) VALUES(?,?,?,?,?,?)",("casimir_sync",now-700000,now-700000,now-699000,"sensitive","sensitive"))
        agent["export_snapshot"]()
        out=base/"web.json"
        assert out.stat().st_mode & 0o777==0o600
        assert all(w not in out.read_text() for w in ["sensitive","not public","casimir_sync","head=timeout","detail"])
        out.rename(base/"reading")
        with patch.dict(g,reading=lambda:1/0):
            assert agent["payload"](base,str(base))==fixed
            with patch("time.time",return_value=now+200):
                try:agent["payload"](base,str(base))
                except ValueError:pass
                else:raise AssertionError("Replayed stale reading")
        assert db.execute("SELECT count(*) FROM incidents").fetchone()[0]>=len(fixed["incidents"])
    assert "LoadCredential=reading:" in agent["units"](True,base,True)[0].decode()
print("PASS: one collection, real SQLite journal, local fault, missing evidence, finality stall, recovery, bounded export, stale rejection")
# Simulate a system upgrade using pinned collector bits. Never writes to host units.
import os,subprocess
from types import SimpleNamespace
with tempfile.TemporaryDirectory() as tmp:
    base=Path(tmp)
    folder=base/"link"
    system=base/"units"
    config=base/"config"
    for path in (folder,system,config):path.mkdir()
    installed=base/"collector"
    installed.write_bytes(Path("source/qms_parallax_v041.py").read_bytes())
    ports=config/"ports.json"
    ports.write_text('{"rpc":18545,"casimir":15052}')
    service=system/"qms-parallax.service"
    service.write_bytes(runpy.run_path(str(installed))["SERVICE"].encode())
    data=service.read_bytes()
    with patch.dict(g,INSTALLED=installed,CONFIG=ports),patch("subprocess.run",return_value=SimpleNamespace(returncode=0)):
        assert agent["bridge"](True,folder,system,(18545,15052))
        assert agent["hook"](system).read_bytes()==g["POST"]
        assert not agent["bridge"](True,folder,system,(8545,5052))
        assert not agent["hook"](system).exists()
        assert service.read_bytes()==data
    for name,blob in zip(("service","timer"),agent["units"](True,folder,True)):
        (system/("qms-parallax-link."+name)).write_bytes(blob)
    if Path("/usr/bin/systemd-analyze").is_file():
        subprocess.run(["systemd-analyze","verify","--man=no",str(system/"qms-parallax-link.service"),str(system/"qms-parallax-link.timer")],check=True)
print("PASS: verified system collector selection, custom endpoints, isolated unit syntax")
