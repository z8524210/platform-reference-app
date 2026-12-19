"""UX-R3 新旧版交互对照。每个场景独占一套合成库和回环实例，不接受外部地址。"""
import argparse
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import traceback
from types import SimpleNamespace

from ux_r3_cost import APP, inputs, require


def exercise(manual, lab, case, previous):
    manual.launch(lab)
    lab.s['first_id'] = 12344
    lab.save()
    lab.provision(manual.DELIVERY)
    keys = manual.passwords(True)
    lab.s['first'] = keys[manual.LOGIN]
    for field in ('second', 'changed', 'reset'):
        lab.s[field] = secrets.token_hex(20)
    args = SimpleNamespace(jar=manual.BACKEND / 'server.jar', tool=manual.BACKEND / 'tool.jar', delivery=manual.DELIVERY)
    manual.deploy(lab, args)
    version = '03' if previous else '04'
    output = APP / '.local/evidence/wp05' / f'uxR3-{version}-{case}-{secrets.token_hex(6)}'
    require(output.resolve() == output and not output.exists(), '无效批次目录')
    print('截图批次', output.name, flush=True)
    with manual.preview_server(lab, args.jar, manual.WEB / 'dist', output,
            JAVA_TOOL_OPTIONS='-XX:ActiveProcessorCount=2 -Xms512m -Xmx1g',
            SPRING_DATASOURCE_HIKARI_MAXIMUM_POOL_SIZE='10') as (web, owner):
        _, target = manual.prepare(lab, manual.GrantBrowser(web, manual.LOGIN, keys[manual.LOGIN]), keys)
        owner.call('POST', '/api/auth/logout', expect=204)
        if case == 'more':
            creator = manual.GrantBrowser(web, manual.LOGIN, keys[manual.LOGIN])
            from t04_r02 import ROLES
            role = creator.role('check-repeat', [])
            path = f"{ROLES}/{role}/permissions/{target['permissionId']}"
            for n in range(11):
                require(creator.grant(path) if n % 2 == 0 else creator.call('DELETE', path), '同一角色反复办理失败')
            creator.call('POST', '/api/auth/logout', expect=204)
        before = manual.counts(lab)
        data = {label: dict(username=name, password=keys[name]) for label, name in manual.ACCOUNTS.items()}
        data.update(expected=target, more=case == 'more')
        script = 'history' if case == 'more' else case
        result = subprocess.run(['node', 'tests/ux-r3-' + script + '.mjs'], cwd=APP / 'web',
            env={**os.environ, 'WP05_ORIGIN': web.origin, 'WP05_EVIDENCE': str(output),
                 'UX_PREVIOUS': '1' if previous else '0'}, text=True, input=json.dumps(data), timeout=200)
        require(result.returncode == 0, '浏览器核验失败')
        after = manual.counts(lab)
        active = int(lab.query('SELECT COUNT(active) FROM reference_grant_operation', manual.FRESH))
        print('登记、终态、未决', after[3], after[4], active)
        added = 2 if case == 'impact' else 0
        require(after[3:] == (before[3] + added, before[4] + added) and active == 1, '主库办理计数不符')
    require(manual.connections(lab) == (0, 0, 0), '服务退出仍有连接或事务')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('case', choices=('forms', 'impact', 'history', 'more'))
    parser.add_argument('--previous', action='store_true')
    args = parser.parse_args()
    os.umask(0o077)
    os.environ.update(CI='true', TZ='Asia/Shanghai')
    manual = inputs(args.previous)
    with tempfile.TemporaryDirectory(prefix='ux-r3-browser-') as temp:
        lab = manual.Lab(temp)
        try:
            exercise(manual, lab, args.case, args.previous)
        finally:
            if lab.s.get('container'):
                lab.assert_lab()
                manual.success(manual.run(['docker', 'stop', lab.s['container']]), '回收本批数据库')


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        print('FAIL', type(error).__name__, [(Path(e.filename).name, e.lineno)
              for e in traceback.extract_tb(error.__traceback__)], file=sys.stderr)
        sys.exit(1)
