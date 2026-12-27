"""Isolated dry run: a synthetic RPC, no live credentials, no system changes."""
import runpy, tempfile, json, subprocess, sys, os, hashlib
from pathlib import Path
from unittest.mock import patch
a=runpy.run_path('source/agent.py')
g=a['measure'].__globals__
with tempfile.TemporaryDirectory() as d:
    p=Path(d)
    def scenario(url,method=None,params=()):
        if method=="eth_chainId":return hex(19480)
        if method=="eth_blockNumber":return hex(500)
        if method=="eth_getBlockByNumber":return {'number':hex(498),'hash':'0x'+'ab'*32,'timestamp':'0x123'}
        if method is None:return dict(is_syncing=False,sync_distance="0")
        raise AssertionError()
    g.update(CONFIG=p/'ports.json',INSTALLED=p/'missing',get=scenario)
    sample=g['measure']()
    assert sample==dict(head=500,final=498,reference=500,rpc="ok",beacon="ok",distance=0,match=True)
    calls=[]
    def watch(url,*args):
        calls.append(url)
        return scenario(url,*args)
    g["get"]=watch
    assert g["measure"]()==sample
    assert calls[:4]==['http://127.0.0.1:8545']*3+['http://127.0.0.1:5052/eth/v1/node/syncing']
    assert set(calls[4:])=={g["PUBLIC"]}
    calls.clear()
    for attempt in (['0','5052'],['65536','5052'],['12','12'],['8545','1;ls'],['8545','1e3'],['0001','5052'],['abc','5052'],['8545'],['8545','65535','2']):
        try:g['manual_ports'](attempt)
        except SystemExit:pass
        else:raise AssertionError(attempt)
        assert not calls
    assert g['manual_ports'](['18545','15052'])==(18545,15052)
    assert calls==['http://127.0.0.1:18545','http://127.0.0.1:15052/eth/v1/node/syncing']
    g['CONFIG'].write_text('{"rpc":18545,"casimir":15052}')
    calls=[]
    def check(url,*args):
        calls.append(url)
        return scenario(url,*args)
    g['get']=check
    assert g['measure']()==sample
    assert calls[:4]==['http://127.0.0.1:18545']*3+['http://127.0.0.1:15052/eth/v1/node/syncing']
    g['get']=lambda *args:(_ for _ in ()).throw(ValueError('SENSITIVE'))
    result=g['measure']()
    assert 'SENSITIVE' not in str(result) and result['rpc']=='down' and result['match'] is None
    g['get']=lambda *args: '0x1'
    assert g['measure']()['rpc']=='wrong'
    g['get']=check
    for root in (True,False):
        folder,system=p/('system' if root else 'user'),p/('etc' if root else 'config')
        system.mkdir()
        g['locations']=lambda *_:(folder,system)
        g['control']=lambda *args:None
        g['send']=lambda route,body,token=None:dict(token='a'*64)
        orig=Path.is_dir
        with patch.object(Path,'is_dir',lambda x:str(x)=='/run/systemd/system' or orig(x)),patch('os.geteuid',return_value=0 if root else 1234),patch('os.getuid',return_value=0 if root else 1234),patch('pwd.getpwuid',return_value=type('User',(),{'pw_name':'test'})),patch.object(Path,'stat',autospec=True) as st:
            st.side_effect=lambda x,*a,**kw:os.stat(x,follow_symlinks=kw.get("follow_symlinks",True)) if x!=folder or not os.path.exists(folder) else type("FakeStat",(),{"st_uid":os.geteuid(),"st_mode":0o40755})
            g['connect']('1'*32)
            installed=folder/'agent.py'
            original=installed.read_bytes()
            different=original.replace(g['BASE'].encode(), b'https://other.invalid')
            installed.write_bytes(different)
            def unexpected(*args):
                raise AssertionError('Cross-origin re-pair attempted')
            with patch.dict(g,send=unexpected):
                try:
                    g['connect']('2'*32)
                except SystemExit as exc:
                    assert 'Another Parallax site' in str(exc)
                else:
                    raise AssertionError('Existing agent overwritten')
            assert installed.read_bytes()==different and (folder/'sender').read_text()=='a'*64
            installed.write_bytes(original)
        assert (folder/'sender').stat().st_mode&0o777==0o600
        assert (folder/'agent.py').read_bytes()==Path('source/agent.py').read_bytes()
        if root and Path('/usr/bin/systemd-analyze').exists():
            subprocess.run(['systemd-analyze','verify','--man=no',str(system/'qms-parallax-link.service'),str(system/'qms-parallax-link.timer')],check=True)
        g['__file__']=str(folder/'agent.py')
        def sink(route,data,token):
            assert route=='push' and token=='a'*64 and {k:data[k] for k in sample}==sample and data['incidents']==[] and data['refFinal']==498
            return dict(ok=True)
        g['send']=sink
        g['publish']()
        g['__file__']='source/agent.py'
        with patch.object(Path,'is_dir',lambda x:str(x)=='/run/systemd/system' or orig(x)),patch('os.geteuid',return_value=0 if root else 1234),patch('os.getuid',return_value=0 if root else 1234),patch('pwd.getpwuid',return_value=type('User',(),{'pw_name':'test'})),patch.object(Path,'stat',autospec=True) as st:
            st.side_effect=lambda x,*a,**kw:os.stat(x,follow_symlinks=kw.get("follow_symlinks",True)) if x!=folder or not os.path.exists(folder) else type("FakeStat",(),{"st_uid":os.geteuid(),"st_mode":0o40755})
            g['send']=lambda route,body,token=None:dict(token='b'*64)
            with patch.object(sys,'argv',['agent.py','connect','2'*32,'--ports','28545','25052']):g['main']()
        assert g['selected_ports'](folder)==(28545,25052)
        assert g['selected_ports'](p)==(18545,15052)
        calls.clear()
        g['__file__']=str(folder/'agent.py')
        assert g['measure']()==sample and calls[:4]==['http://127.0.0.1:28545']*3+['http://127.0.0.1:25052/eth/v1/node/syncing']
        g['__file__']='source/agent.py'
print('PASS: standard and configured RPC, allowlisted metrics, wrong chain, outage, system and user installation simulation, credential permissions and sender')
