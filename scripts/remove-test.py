"""Exercise real file removal and systemd enable/disable in an isolated fake root only."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from contextlib import redirect_stdout
import os, io, runpy, subprocess, sys, hashlib
from types import SimpleNamespace

mod=runpy.run_path("source/agent.py")
g=mod["uninstall"].__globals__
name=g["NAME"]
check_unit=g["check_unit"]
def check_case(root,case,source=None):
    with TemporaryDirectory() as tmp:
        base=Path(tmp).resolve()
        svc=base/("etc/systemd/system" if root else "home/test/.config/systemd/user")
        folder=base/("usr/local/lib" if root else "home/test/.local/share")/name
        statebase=base/"var/lib"
        state=statebase/"private"/name if root else folder
        folder.mkdir(parents=True,mode=0o700)
        svc.mkdir(parents=True,mode=0o755)
        if root:
            state.mkdir(parents=True)
            (statebase/name).symlink_to(Path("private")/name,target_is_directory=True)
        (state/"revoked").write_text("0"*64)
        sent=[]
        ops=[]
        svcfile=svc/(name+".service");timerfile=svc/(name+".timer")
        enabled=svc/"timers.target.wants"/timerfile.name
        script=folder/"agent.py";key=folder/"sender"
        g['write_file'](script,source or Path('source/agent.py').read_bytes(),0o644)
        g['write_file'](key,b'e'*64,0o600)
        for path,blob in zip((svcfile,timerfile),g['units'](root,folder)):
            g['write_file'](path,blob,0o644)
        def offline(action):
            # The production command uses the running manager. Here use only offline unit files.
            subprocess.run(["systemctl","--root="+str(base),action,timerfile.name],check=True,capture_output=True)
        if root:
            (svc/"timers.target").write_text("[Unit]\nDescription=Timers\n")
            offline('enable')
            # Rebase systemctl --root's absolute target into the isolated fixture.
            assert base / os.readlink(enabled).lstrip('/') == timerfile
            enabled.unlink()
            enabled.symlink_to('../'+timerfile.name)
        else:
            enabled.parent.mkdir()
            enabled.symlink_to(timerfile)
        assert enabled.is_symlink()
        keep=[svc/'qms-parallax.timer',svc/'qms-parallax.service',svc/'qms-watch.timer',
              svc/'qms-parallax-alerts.service',base/'var/lib/private/qms-parallax/history.sqlite3',
              base/'etc/qms-parallax/private/telegram.json',base/'etc/qms-parallax/ports.json',
              base/'usr/local/bin/qms-parallax',base/'etc/qms/docker-compose.yaml']
        for x in keep:
            x.parent.mkdir(parents=True,exist_ok=True)
            x.write_text("preserve")
        def ctl(system,*args):
            assert system==root
            ops.append(args)
            if args==('disable','--now',timerfile.name):
                if case=='stop_failure':raise subprocess.CalledProcessError(1,'systemctl')
                if root:offline('disable')
                else:enabled.unlink()
            else:assert args in [('stop',svcfile.name),('daemon-reload',)]
        def send(route,data,token):
            assert route=='revoke' and token=='e'*64 and data=={'action':'uninstall'}
            sent.append(route)
            if case=='offline':raise TimeoutError()
            return {'ok':True}
        def check(system,path):
            assert system==root and path in (svcfile,timerfile)
            override='unexpected.conf' if case=='override' else ''
            reload='yes' if case=='stale' else 'no'
            fields=f'LoadState=loaded\nFragmentPath={path}\nDropInPaths={override}\nNeedDaemonReload={reload}\n'
            with patch('subprocess.run',return_value=SimpleNamespace(stdout=fields)) as run:
                check_unit(system,path)
                cmd=run.call_args.args[0]
                assert ('--user' in cmd)==(not root) and 'show' in cmd and path.name in cmd
        g.update(locations=lambda _: (folder,svc),STATE_BASE=statebase,check_unit=check,
                 control=ctl,send=send)
        if case=='custom':svcfile.write_text('unrelated')
        if case=='agent':script.write_text('unrelated')
        if case=='symlink':key.unlink();key.symlink_to(keep[0])
        if case=='state_symlink':
            (statebase/name).unlink()
            (statebase/name).symlink_to(keep[4].parent)
        if case=='unrelated':(folder/g['PORTS']).write_text('not a Link file')
        if case=='other':(folder/'custom.txt').write_text('keep me')
        if case=='missing':key.unlink()
        if case=='permissions':key.chmod(0o644)
        answer='' if case=='cancel' else 'y'
        output=io.StringIO()
        # This overrides the test interpreter's effective UID only. It never runs systemctl on the host.
        original_stat=Path.lstat
        def statinfo(path):
            v=original_stat(path)
            return SimpleNamespace(st_uid=0 if root else 1234,st_mode=v.st_mode,st_size=v.st_size,st_nlink=v.st_nlink)
        def fdinfo(fd):
            v=orig_fd(fd)
            return SimpleNamespace(st_uid=0 if root else 1234,st_mode=v.st_mode,st_size=v.st_size,st_nlink=v.st_nlink)
        orig_fd=os.fstat
        with patch.object(Path,'lstat',statinfo),patch('os.fstat',fdinfo),patch('os.geteuid',return_value=0 if root else 1234),patch('builtins.input',return_value=answer), redirect_stdout(output):
            if case in ('old','normal'):
                before=[x.read_bytes() for x in (key,svcfile,timerfile,script)]
                for fail in ('wrong','beacon','down'):
                    def fail_check(url,method=None,params=()):
                        if fail=='down' or method is None:raise ValueError('private exception')
                        return '0x1' if fail=='wrong' else '0x4c18'
                    g['get']=fail_check
                    try:g['configure'](['18545','15052'])
                    except SystemExit as e:assert 'Nothing changed' in str(e)
                    else:raise AssertionError('accepted bad local endpoints')
                    assert not (folder/g['PORTS']).exists()
                    assert [x.read_bytes() for x in (key,svcfile,timerfile,script)]==before
                g['get']=lambda url,method=None,params=(): '0x4c18' if method else dict(is_syncing=False,sync_distance='0')
                with patch.object(sys,'argv',['agent.py','configure','--ports','18545','15052']):g['main']()
                assert g['selected_ports'](folder)==(18545,15052)
                assert [x.read_bytes() for x in (key,svcfile,timerfile)]==before[:3]
                assert script.read_bytes()==Path('source/agent.py').read_bytes()
                assert not sent and not ops
            failure=None
            try:g['uninstall'](case=='dry')
            except (SystemExit,subprocess.CalledProcessError) as exc:failure=exc
            if case in ('normal','other','offline','missing','old'):
                if case in ('offline','missing'):assert failure and 'unconfirmed' in str(failure)
                else:assert failure is None,failure
                assert not any(os.path.lexists(x) for x in (timerfile,svcfile,script,key,enabled,state/'revoked'))
                if root:assert not os.path.lexists(statebase/name) and not state.exists()
                if case=='other':assert (folder/'custom.txt').read_text()=='keep me'
                else:assert not folder.exists()
                assert len(ops)==3 and len(sent)==(0 if case=='missing' else 1)
                g['uninstall']()
                assert len(ops)==3
            else:
                if case in ('dry','cancel'):assert not failure,(failure,os.readlink(enabled))
                else:assert failure,case
                assert not sent and (not ops or case=='stop_failure')
                assert svcfile.exists() and enabled.is_symlink() and timerfile.exists() and script.exists() and key.exists()
        assert all(p.read_text()=='preserve' for p in keep)
        assert 'e'*64 not in output.getvalue()
for root in (True,False):
    for case in ['dry','cancel','custom','agent','symlink','override','stale','unrelated','permissions','stop_failure','normal','other','offline','missing']:
        check_case(root,case)
    if root:check_case(True,'state_symlink')
    for previous in sys.argv[1:]:
        data=Path(previous).read_bytes()
        assert hashlib.sha256(data).hexdigest() in g['PRIOR_LINKS']
        check_case(root,'old',data)
print('PASS: system/user, preview, cancel, halt on mismatches, revoke, offline, idempotence, protected neighbors,',len(sys.argv)-1,'older releases')
