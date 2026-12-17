"""WP05 修正专项第四阶段。只在本次独占回环实例核对 grant-v1 实办和新旧制品组合。"""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import tempfile
import time

from t04_mysql import APP, DB, DDL, LOGIN, Lab, check, run, success, write_private
from t04_r02 import FRESH, ROLES, USERS, preview_server
from t05 import deploy
from wp05_auth import DIRECTORY, READ, UPDATE, without_system_permission
from wp05_grant_cost import connections
from wp05_reliability_http import counts
from wp05_reliability_upgrade import install


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def inventory(dist):
    return {p.relative_to(dist).as_posix(): digest(p) for p in sorted(dist.rglob('*')) if p.is_file()}


def browse(lab, web, output, scene, **params):
    """沿用 WP05 登录表单。合成身份仅从父进程的匿名管道接收，失败只报脚本行号和固定步骤。"""
    lab.assert_lab()
    admin = dict(username=LOGIN, password=lab.s['first'])
    result = subprocess.run(['node', 'tests/wp05-reliability.mjs'], cwd=APP / 'web', timeout=180,
                            env={**os.environ, 'WP05_ORIGIN': web.origin, 'WP05_EVIDENCE': str(output)},
                            text=True, input=json.dumps(dict(admin=admin, scene=scene, **params)))
    check(result.returncode == 0, '浏览器步骤失败 ' + scene)


def fixture(lab, admin):
    role = admin.role('ops-office', [])
    staff = dict(username='qa.office', password=lab.s['changed'])
    staff['id'] = admin.create(staff['username'], staff['password'])
    catalog = admin.catalog()
    return dict(staff=staff, role=role, codes={c: catalog[c]['id'] for c in (READ, UPDATE, DIRECTORY)})


def results(lab, before, expected, active=0):
    """仅此独占组有业务写。按顺序核对主库、实办、审计和确认次数，不导出任何办理标识。"""
    settled = [row for row in expected if row[2] != '-']
    rows = lab.query("""SELECT r.action,r.confirmation_type,IFNULL(t.result,'-'),
        (r.claimed_at IS NOT NULL),(r.closed_at IS NOT NULL)
        FROM reference_grant_operation r
        LEFT JOIN reference_grant_operation t ON r.operation_id=t.operation_id AND t.slot='T'
        WHERE r.slot='R' ORDER BY r.row_seq""", FRESH)
    wanted = ['\t'.join([action, kind, result, str(int(result not in ('-', 'NOT_EXECUTED'))),
                          str(int(result != '-'))]) for action, kind, result in expected]
    check(rows.splitlines() == wanted, '登记、受理、关闭和业务结果顺序与预期不一致')
    saved = sum(r in ('CHANGED', 'SAVED') for _, _, r in settled)
    confirmed = sum(k != 'NONE' and r in ('CHANGED', 'SAVED') for _, k, r in settled)
    now = counts(lab)
    check((now[0] - before[0], now[1] - before[1], now[3], now[4]) ==
          (saved, confirmed, len(expected), len(settled)), '实办和审计、确认增量或登记闭合不符')
    check(lab.query('SELECT COUNT(active) FROM reference_grant_operation', FRESH) == str(active),
          '未决数量不符')
    print('PASS 主库登记、终态、权限审计增量、确认增量、未决', now[3], now[4], saved, confirmed, active)


def paired(lab, web, admin, output):
    data = fixture(lab, admin)
    initial = counts(lab)
    browse(lab, web, output, 'paired', **data)
    completed = [('BIND_PERMISSION', 'NOTICE', 'CHANGED'), ('ASSIGN_ROLE', 'CHECK', 'CHANGED'),
                 ('BIND_PERMISSION', 'TEXT', 'CHANGED'), ('DISABLE_ROLE', 'NONE', 'SAVED'),
                 ('ENABLE_ROLE', 'CHECK', 'SAVED'), ('DISABLE_PERMISSION', 'NONE', 'SAVED'),
                 ('ENABLE_PERMISSION', 'CHECK', 'SAVED'), ('UNBIND_PERMISSION', 'NONE', 'CHANGED'),
                 ('REVOKE_ROLE', 'NONE', 'CHANGED')]
    results(lab, initial, completed)
    role = ROLES + '/' + data['role']
    check(admin.call('GET', USERS + '/' + data['staff']['id'] + '/roles') == [], '员工仍有角色')
    check([x['code'] for x in admin.call('GET', role + '/permissions')] == [READ], '角色最终配置不符')
    check(admin.call('GET', role)['enabled'] and admin.catalog()[UPDATE]['enabled'], '启停后未恢复')
    # 原无 R 夹具只在独占库生效，不给用户目录添加额外入口。
    with without_system_permission(lab, READ):
        browse(lab, web, output, 'limited', **data)
    results(lab, initial, completed + [('UNBIND_PERMISSION', 'NONE', 'CHANGED')])
    check(admin.call('GET', role + '/permissions') == [], '缺完整读取时未完成独立收回')


def recovery(lab, web, admin, output):
    data = fixture(lab, admin)
    before = counts(lab)
    role = ROLES + '/' + data['role']
    browse(lab, web, output, 'cancel', **data)
    results(lab, before, [('BIND_PERMISSION', 'NONE', '-')], active=1)
    with without_system_permission(lab, 'role:permission:manage'):
        browse(lab, web, output, 'paused', **data)
    results(lab, before, [('BIND_PERMISSION', 'NONE', '-')], active=1)
    browse(lab, web, output, 'stop', **data)
    stopped = [('BIND_PERMISSION', 'NONE', 'NOT_EXECUTED')]
    results(lab, before, stopped)
    check(admin.call('GET', role + '/permissions') == [], '停止后仍有配置')
    # 独占临时库仅在新增终态时停留，复现原页面十秒等待先于业务提交结束。
    lab.assert_lab()
    lab.query("""CREATE TRIGGER wait_for_terminal BEFORE INSERT ON reference_grant_operation
               FOR EACH ROW SET @pause_terminal = IF(NEW.slot='T', SLEEP(14), 0)""", FRESH)
    browse(lab, web, output, 'timeout', **data)
    # 实际超时后从独立连接看到已受理、未关闭。应用没有自动重发。
    check(lab.query("""SELECT COUNT(*) FROM reference_grant_operation
                     WHERE slot='R' AND active=1 AND claimed_at IS NOT NULL""", FRESH) == '1',
          '浏览器返回时未观察到已经受理但尚未提交的窗口')
    check(counts(lab)[0] == before[0], '客户端超时时审计提前可见')
    until = time.monotonic() + 25
    while lab.query('SELECT COUNT(active) FROM reference_grant_operation', FRESH) != '0':
        check(time.monotonic() < until, '超时后原事务未正常结束')
        time.sleep(.15)
    results(lab, before, stopped + [('BIND_PERMISSION', 'NONE', 'CHANGED')])
    check([x['code'] for x in admin.call('GET', role + '/permissions')] == [DIRECTORY],
          '超时后独立关系未生效')
    browse(lab, web, output, 'reopen', **data)
    results(lab, before, stopped + [('BIND_PERMISSION', 'NONE', 'CHANGED')])


def old_page(lab, web, admin, output):
    data = fixture(lab, admin)
    initial = counts(lab)
    browse(lab, web, output, 'old-page', **data)
    check(counts(lab) == initial, '旧页面产生了登记、审计或确认')
    check(not admin.call('GET', ROLES + '/' + data['role'] + '/permissions'), '旧页面改变了绑定')
    print('PASS 原 WP05 缓存页旧写 409，零登记、零关系和零审计变化')


def archived_page(root, filename):
    expected = {path.removeprefix('dist/'): h for h, path in (
        row.split('  ', 1) for row in (APP / 'docs/evidence' / filename).read_text().splitlines())}
    check(len(expected) == 42 and expected == inventory(root), '原页面构建与历史证据不符')
    return root


def old_service(lab, args, output):
    """保留原 A10 用例和第 5 阶段实包。再用同一个旧库核对新版页面拒绝回退。"""
    root = args.archive
    prior = root / 'stage4-20261217-001'
    ddl = prior / 'sql/initialization' / DDL.name
    check(DDL.read_bytes().startswith(ddl.read_bytes()), '旧结构不匹配')
    old_dist = archived_page(root / 'stage1-20261217-001/dist', 'search/r01/web.sha256')
    folder = lab.work / 'legacy'
    folder.mkdir()
    for name, file, checksum in [
            ('server.jar', prior / 'jdk21/reference-server-0.1.0-SNAPSHOT.jar',
             '16373429c1be2c4fce7f9560fe0d8a31ddff3b6548892da1056bcddb162946f3'),
            ('tool.jar', root / 'stage5-20261217-001/l3/jdk21/bootstrap-tool.jar',
             '22375f734c24666b3b443709ad0b1e025331ca5b7d56d4fba5856dcbde68c387')]:
        check(digest(file) == checksum, '原第五阶段实包不匹配')
        shutil.copyfile(file, folder / name)
        print('WP05 legacy', name, checksum)
    install(lab, folder, args.delivery, ddl)
    lab.query("UPDATE permission_definition SET name='客户保留名称' WHERE code='user:read'", DB)
    with preview_server(lab, folder / 'server.jar', old_dist, output, db=DB) as (web, admin):
        catalog = admin.catalog()
        directory = admin.role('compat-directory', [catalog[DIRECTORY]['id']])
        reader = admin.role('compat-reader', [catalog[READ]['id']])
        write_private(lab.work / 'compat.json', json.dumps({
            'username': LOGIN, 'password': lab.s['first'], 'secret': lab.s['second'],
            'directory': directory, 'reader': reader}))
        subprocess.run(['node', 'tests/wp05-compat.mjs'], cwd=APP / 'web', check=True, timeout=150,
                       env={**os.environ, 'R02_ORIGIN': web.origin, 'R02_WORK': str(lab.work),
                            'R02_EVIDENCE': str(output)})
        staff = lab.query("SELECT id FROM user_account WHERE username='compat.staff'", DB)
        check([r['id'] for r in admin.call('GET', USERS + '/' + staff + '/roles')] == [reader],
              '原页面实办结果不符')
        print('PASS 旧名单配原 WP05 第五阶段服务，原 A10 页面授予和解除、敏感确认及资料回读')
    with preview_server(lab, folder / 'server.jar', args.dist, output.with_name(output.name + '-current'),
                        db=DB) as (web, admin):
        data = fixture(lab, admin)
        def snapshot():
            return lab.query("""SELECT COUNT(*) FROM permission_audit;
                SELECT COUNT(*) FROM reference_grant_confirmation;
                SELECT role_id,permission_id FROM permission_role_permission ORDER BY role_id,permission_id""", DB)
        before = snapshot()
        browse(lab, web, output.with_name(output.name + '-current'), 'old-service', **data)
        check(snapshot() == before, '新页面错误回退到旧写路径')
        print('PASS 新页面接旧服务未新增绑定、审计和确认')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ('delivery', 'jar', 'tool', 'dist'):
        parser.add_argument(key, type=lambda p: Path(p).resolve(strict=True))
    parser.add_argument('batch')
    parser.add_argument('scene', choices=('paired', 'recovery', 'old-page', 'old-service'))
    parser.add_argument('--archive', type=lambda p: Path(p).resolve(strict=True), help='指定 WP05 历史原件根目录')
    args = parser.parse_args()
    if not re.fullmatch(r'[A-Za-z0-9_-]+', args.batch):
        parser.error('截图批次限单段数字、字母、中划线及下划线')
    if args.scene.startswith('old-') and not args.archive:
        parser.error('版本组合需要历史原件')
    output = APP / '.local/evidence/wp05' / args.batch
    check(output.resolve() == output and not output.exists()
          and not output.with_name(output.name + '-current').exists(), '须使用新的独占批次')
    dist = (archived_page(args.archive / 'stage4-20261217-001/dist', 'wp05/stage4/web.sha256')
            if args.scene == 'old-page' else args.dist)
    check((dist / 'index.html').is_file(), '需要独立的前端构建')
    original = inventory(dist)
    print('WP05R', args.scene, 'index', original['index.html'], 'files', len(original))
    if args.scene != 'old-service':
        print('WP05R server', digest(args.jar), 'tool', digest(args.tool))
    os.umask(0o077)
    os.environ['TZ'] = 'Asia/Shanghai'
    with tempfile.TemporaryDirectory(prefix='wp05r-browser-') as folder:
        lab = Lab(folder)
        try:
            lab.start_lab('+08:00')
            lab.assert_lab()
            lab.s['first_id'] = 12344
            lab.save()
            for key in ('second', 'changed', 'reset'):
                lab.s[key] = secrets.token_hex(24)
            if args.scene == 'old-service':
                old_service(lab, args, output)
            else:
                lab.provision(args.delivery)
                deploy(lab, args)
                with preview_server(lab, args.jar, dist, output) as (web, admin):
                    {'paired': paired, 'recovery': recovery, 'old-page': old_page}[args.scene](lab, web, admin, output)
            check(connections(lab) == (0, 0, 0), '结束后仍有应用连接')
            check(original == inventory(dist), '验证期间静态制品有变化')
        finally:
            if lab.s.get('container'):
                lab.assert_lab()
                success(run(['docker', 'stop', lab.s['container']]), '回收临时 MySQL')
                print('已回收本轮独占的 MySQL')


if __name__ == '__main__':
    main()
