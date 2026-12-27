"""Exercise the actual shipped setup and sender with isolated files and simulated Telegram/systemd."""
import contextlib
import io
import json
import os
from pathlib import Path
import runpy
import subprocess
import tempfile
import time
from unittest.mock import patch

script = """import worker from './worker/index.js';
process.stdout.write(await (await worker.fetch(new Request('https://test.invalid/alerts.py'),{})).text())"""
bundle = subprocess.check_output(['node','--input-type=module','-e',script])
real_run = runpy.run_path
stat = Path.stat

with tempfile.TemporaryDirectory() as temp:
    root = Path(temp)
    launcher = root/'alerts.py'
    launcher.write_bytes(bundle)
    start = real_run(str(launcher))['start']
    target = root/'bin/qms-parallax'
    start.__globals__['TARGET'] = target
    assert start.__globals__['LOCAL_SOURCE'].encode() == Path('source/qms_parallax_v041.py').read_bytes()
    with patch.object(Path,'home',return_value=root),patch('os.geteuid',return_value=1000):
        ports = start.__globals__['ports']
        assert ports() == (8545,5052)
        override = root/'.local/share/qms-parallax-link/link-ports.json'
        override.parent.mkdir(parents=True)
        override.write_text('{"rpc":18545,"casimir":15052}')
        assert ports() == (18545,15052)
        with patch('subprocess.call',return_value=0) as elevate:
            assert start(ports()) == 0
            assert elevate.call_args.args[0][-2:] == ['18545','15052']
    config = root/'etc'
    private = config/'private'
    credential = private/'telegram.json'
    summary = root/'sample.json'
    units = root/'units'
    chat = 12345678
    challenge = 'one-time-pairing-challenge'
    dummy = '12345'+':'+'z'*32
    traffic, control = [], []
    def ctl(*args):
        control.append(args)
        if args == ('start','qms-parallax.service'):
            summary.write_text('{}')
    def owner(path,*args,**kwargs):
        st = stat(path,*args,**kwargs)
        return os.stat_result((*st[:4],0,*st[5:])) if path.is_relative_to(root) else st
    class Transport:
        def open(self,req,timeout):
            base = 'https://api.telegram.org/bot'+dummy+'/'
            assert req.full_url.startswith(base)
            method = req.full_url[len(base):]
            body = json.loads(req.data)
            traffic.append((method,body))
            if method == 'getMe':
                result = dict(is_bot=True,username='test_bot')
            elif method == 'getWebhookInfo':
                result = dict(url='')
            elif method == 'getUpdates':
                result = [{'message':{'chat':dict(id=chat,type='private'),'from':dict(id=chat,is_bot=False),
                                      'date':int(time.time()),'text':challenge}}]
            else:
                assert method == 'sendMessage'
                assert body['chat_id'] == chat and body['protect_content'] is True
                result = dict(chat=dict(id=chat,type='private'))
            return io.BytesIO(json.dumps(dict(ok=True,result=result)).encode())
    def module(path):
        ns = real_run(path)['main'].__globals__
        ns.update(TARGET=target,UNITS=units,CONFIG=config,PORTS=config/'ports.json',PRIVATE=private,
                  CREDENTIAL=credential,SUMMARY=summary,ALERT_STATE=root/'alerts/state',DB=str(root/'db/data'),
                  opener=Transport(),require_root=lambda:None,systemctl=ctl,is_active=lambda u:False,
                  hidden=lambda prompt:dummy if 'token' in prompt else '123456')
        return ns
    def install(args):
        assert args[4:] == ['install','--rpc-port','18545','--casimir-port','15052']
        ns = module(args[3])
        with patch('sys.argv',args[3:]):
            return ns['main']()
    out = io.StringIO()
    with patch('os.geteuid',return_value=0),patch.object(Path,'stat',owner),patch('runpy.run_path',module), \
         patch('subprocess.call',install),patch('secrets.token_hex',return_value=challenge), \
         patch('secrets.randbelow',return_value=23456),patch('sys.stdin.isatty',return_value=True), \
         patch('builtins.input',side_effect=['y','','y','','y']),contextlib.redirect_stdout(out):
        assert start((18545,15052)) == 0
        assert target.read_bytes() == Path('source/qms_parallax_v041.py').read_bytes()
        assert json.loads((config/'ports.json').read_text()) == dict(rpc=18545,casimir=15052)
        assert credential.stat().st_mode & 0o777 == 0o600
        assert private.stat().st_mode & 0o777 == 0o700
        assert json.loads(credential.read_bytes())['chat'] == chat
        assert traffic[-1][1]['text'].endswith('123456')
        assert ('enable','--now','qms-parallax-alerts.timer') in control
        saved = credential.read_bytes()
        control.clear()
        assert start((8545,5052)) == 0
        assert credential.read_bytes() == saved and not control
        assert 'Test notification' in traffic[-1][1]['text']
        ns = module(str(target))
        (root/'bot').write_bytes(saved)
        before = len(traffic)
        for events in [['local_rpc'],['local_rpc'],[]]:
            (root/'snapshot').write_text(json.dumps(dict(ts=100,active=events)))
            ns['deliver'](root,root/'state',100)
        assert len(traffic) == before + 2
        assert 'ALERT' in traffic[-2][1]['text'] and 'RECOVERED' in traffic[-1][1]['text']
        assert ns['telegram_command']('telegram-off') == 0 and not credential.exists()
        dummy = '67890'+':'+'k'*35
        assert start((8545,5052)) == 0
        assert json.loads(credential.read_bytes())['token'] == dummy
        assert dummy not in out.getvalue() and str(chat) not in out.getvalue()
        target.write_text('unknown version')
        try:
            start((8545,5052))
        except SystemExit as error:
            assert 'Nothing changed' in str(error)
        else:
            raise AssertionError('Unknown local installation accepted')
print('PASS: fresh CLI install, default/custom ports, admin path, hidden pairing, private test, enable/off, rotation, unchanged existing install. Simulated Telegram and systemd.')
