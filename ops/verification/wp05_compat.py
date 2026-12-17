"""WP05 原页面兼容验证。仅接受 SEARCH-R01 存档构建，连接独占的临时新装实例。"""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import tempfile

from t04_mysql import APP, LOGIN, Lab, check, run, success, write_private
from t04_r02 import FRESH, USERS, preview_server
from t05 import deploy


def verify(lab, args, evidence):
    lab.start_lab('+08:00')
    lab.assert_lab()
    lab.provision(args.delivery)
    deploy(lab, args)
    # 沿用 T03 的实际进程日志检查，纳入页面开户时的第二个随机凭据。
    for key in ('second', 'changed', 'reset'):
        lab.s[key] = secrets.token_hex(24)
    # 只在独占新库中模拟原有自定义展示名。真实连续迁移保留性另由升级场景核实。
    lab.query("UPDATE permission_definition SET name='客户保留名称' WHERE code='user:read'", FRESH)
    with preview_server(lab, args.jar, args.dist, evidence) as (web, admin):
        catalog = admin.catalog()
        check(len(catalog) == 28 and catalog['user:read']['name'] == '客户保留名称', '新库或自定义展示不符')
        directory = admin.role('compat-directory', [catalog['user:directory:read']['id']])
        reader = admin.role('compat-reader', [catalog['user:read']['id']])
        write_private(lab.work / 'compat.json', json.dumps({
            'username': LOGIN, 'password': lab.s['first'], 'secret': lab.s['second'],
            'directory': directory, 'reader': reader
        }))
        subprocess.run(['node', 'tests/wp05-compat.mjs'], cwd=APP / 'web', check=True, timeout=150,
            env={**os.environ, 'R02_ORIGIN': web.origin, 'R02_WORK': str(lab.work), 'R02_EVIDENCE': str(evidence)})
        staff, = [row for row in admin.call('GET', USERS + '?pageNumber=1&pageSize=10')['items']
                  if row['username'] == 'compat.staff']
        check(staff['protectedAccount'] and staff['profile']['nickname'] == '客户服务', '账户保护或资料不符')
        roles = admin.call('GET', f"{USERS}/{staff['id']}/roles")
        check([role['id'] for role in roles] == [reader], '原流程实办后应仅保留完整读取角色')
        print('PASS 新服务回读确认编辑成功、仅完整读取、保护生效')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('delivery', 'jar', 'tool', 'dist'):
        parser.add_argument(name, type=lambda p: Path(p).resolve(strict=True))
    parser.add_argument('batch')
    args = parser.parse_args()
    if not re.fullmatch(r'[a-zA-Z0-9_-]+', args.batch):
        parser.error('截图批次名只能是单段字母、数字、中划线或下划线')
    evidence = APP / '.local/evidence/wp05' / args.batch
    if evidence.resolve() != evidence or evidence.exists():
        parser.error('请使用未占用的独立批次')
    manifest = (APP / 'docs/evidence/search/r01/web.sha256').read_text(encoding='utf-8').splitlines()
    expected = {name: digest for digest, name in (line.split('  ', 1) for line in manifest)}
    actual = {str(p.relative_to(args.dist)): sha256(p.read_bytes()).hexdigest()
              for p in args.dist.rglob('*') if p.is_file()}
    check(len(actual) == 42 and actual == expected, '必须使用完整的 SEARCH-R01 原版页面')
    os.umask(0o077)
    os.environ['TZ'] = 'Asia/Shanghai'
    with tempfile.TemporaryDirectory(prefix='wp05-compat-') as work:
        lab = Lab(work)
        try:
            verify(lab, args, evidence)
        finally:
            if lab.s.get('container'):
                lab.assert_lab()
                success(run(['docker', 'stop', lab.s['container']]), '回收本轮独占 MySQL')
                print('已回收本批 MySQL')


if __name__ == '__main__':
    main()
