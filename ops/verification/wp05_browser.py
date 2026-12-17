"""WP05 第四阶段。每个批次只使用自建临时 MySQL、真实服务和生产页面，不接受外部库或身份。"""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import tempfile

from t04_mysql import APP, LOGIN, Lab, check, run, success
from t04_r02 import Browser, CAT, FRESH, PAGE, USERS, preview_server
from t05 import deploy, unit, visible, warehouse, WAREHOUSES

D = 'user:directory:read'
R = 'user:read'
RESET = 'user:reset-password'
STOP = 'user:disable'


def play(lab, web, evidence, scene, **extra):
    """仅在受控子进程标准输入传入一次性凭据，不落截图、日志、环境变量和命令行。"""
    lab.assert_lab()
    model = dict(admin={'username': LOGIN, 'password': lab.s['first'], 'id': str(lab.s['first_id'])},
                 secret=lab.s['changed'], scene=scene, **extra)
    result = subprocess.run(['node', 'tests/wp05-browser.mjs'], cwd=APP / 'web', timeout=240,
                            env={**os.environ, 'WP05_ORIGIN': web.origin, 'WP05_EVIDENCE': str(evidence)},
                            text=True, input=json.dumps(model))
    check(result.returncode == 0, '页面验证失败 ' + scene)


def fixed(lab, web, admin, evidence):
    from wp05_directory import fixed_sample
    records = {index: {k: v for k, v in row.items() if k != 'password'}
               for index, row in fixed_sample(lab, admin, db=FRESH).items()}
    check(records[43]['id'] == '9007199254740993' and records[2]['id'] == '12345', '固定快照未就绪')
    original = lab.query('SELECT id,nickname,status,eligibility_version FROM user_account ORDER BY id', FRESH)
    play(lab, web, evidence, 'fixed', sample=records)
    check(lab.query('SELECT id,nickname,status,eligibility_version FROM user_account ORDER BY id', FRESH)
          == original, '查询或对象失配后出现非预期写入')
    play(lab, web, evidence, 'edits', sample=records)
    target = admin.call('GET', USERS + '/' + records[43]['id'])
    check(target['profile']['avatar'] == 'existing.png' and target['profile']['nickname'] == '已核对改名',
          '头像丢失或并发编辑被覆盖')
    for k, nickname in ((42, '回执未到'), (44, '回读失败')):
        check(admin.call('GET', USERS + '/' + records[k]['id'])['profile']['nickname'] == nickname,
              '未核实写后受控故障的最终结果')
    check(lab.query('SELECT COUNT(*) FROM user_account', FRESH) == '45', '固定样本人数变化')
    print('PASS 固定名单读取与错配零变化。并发 409、丢回执、回读失败三组已提交资料复查通过')


def work(lab, web, admin, evidence, onboard=False):
    catalog = admin.catalog()
    roles = {code: admin.role(code, [catalog[item]['id'] for item in permissions])
             for code, permissions in [('directory', [D]), ('reader', [R]), ('personnel', [D, STOP]),
                                       ('east-query', ['warehouse:read'])]}
    org = unit(admin, 'SUPPLY')['id']
    east, west = [admin.call('POST', WAREHOUSES, {**warehouse(code, org), 'name': name})['id']
                  for code, name in [('EAST', '东仓'), ('WEST', '西仓')]]
    seats = {}
    for key, role in [('it', None), ('hr', 'personnel'), ('reset', 'directory'), ('stop', 'directory'),
                      ('dutyreset', 'reader'), ('dutystop', 'reader'), ('peer', 'directory'), ('former', None)]:
        password = secrets.token_hex(20)
        username = 'case.' + key
        uid = admin.create(username, password)
        path = USERS + '/' + uid
        if key not in ('it', 'hr'):
            admin.call('PUT', path + '/profile', {'nickname': '林舟'})
        if role:
            check(admin.grant(path + '/roles/' + roles[role]), '岗位分配失败')
        if key == 'former':
            admin.call('PUT', path + '/status', {'status': 'DISABLED'}, 204)
        replacement = secrets.token_hex(20)
        web.secret_values.add(replacement)
        seats[key] = dict(id=uid, username=username, password=password, replacement=replacement)
    data = dict(seats=seats, roles=roles, east=east)
    ids = {k: v['id'] for k, v in seats.items()}

    def state(k, status='NORMAL', version=1):
        check(lab.query('SELECT status,eligibility_version FROM user_account WHERE id=' + ids[k], FRESH)
              == f'{status}\t{version}', '账户状态或资格版本不符 ' + k)

    def session(key, status=200, new=False):
        who = seats[key]
        return Browser(web, who['username'], who['replacement'] if new else who['password'], status)

    if onboard:
        verify_onboarding(lab, web, admin, evidence, data, ids['peer'], east, west)
        return

    sessions = {k: session(k) for k in ('reset', 'stop', 'peer', 'dutyreset', 'dutystop')}
    play(lab, web, evidence, 'office', **data)
    it, hr = session('it'), session('hr')
    for person in [it, hr]:
        person.call('GET', USERS + PAGE, expect=403)
        for key in ['peer', 'dutyreset', 'dutystop']:
            person.call('GET', USERS + '/' + ids[key], expect=403)
    for person, key in [(it, 'dutyreset'), (hr, 'dutystop')]:
        for uid in [ids[key], str(lab.s['first_id']), ids['it' if person is it else 'hr']]:
            if person is it:
                person.call('POST', f'{USERS}/{uid}/reset-password', {'newPassword': lab.s['reset']}, 403)
            else:
                person.call('PUT', f'{USERS}/{uid}/status', {'status': 'DISABLED'}, 403)
    state('reset', version=2)
    state('stop', 'DISABLED', 2)
    state('former', 'DISABLED', 3)
    state('peer')
    for k in ['reset', 'stop']:
        web.rejected_before_expiry(sessions[k].token)
    session('reset', new=True)
    session('former', 401, new=True)
    session('stop', 401)
    check([r['id'] for r in admin.call('GET', USERS + '/' + ids['stop'] + '/roles')] == [roles['directory']],
          '停用误删原角色')
    print('PASS IT、人事直调完整列表、详情、受保护者、系统与本人拒绝。普通重置 v2、停用 v2、停用后重置 v3')
    # 已关闭页面会话。唯一系统管理员也退出，替补只有原岗位资格。交接登记不产生授权。
    admin.call('POST', '/api/auth/logout', expect=204)
    web.rejected_before_expiry(admin.token)
    play(lab, web, evidence, 'paused', **data)
    state('dutyreset')
    state('dutystop')
    admin = Browser(web, LOGIN, lab.s['first'])
    for action, key in [(RESET, 'dutyreset'), (STOP, 'dutystop')]:
        status = f"{CAT}/{catalog[action]['id']}/status"
        admin.call('PUT', status, {'enabled': False}, 204)
        play(lab, web, evidence, key, **data)
        state(key)
        admin.grant(status, 'CHECK', 204)
    play(lab, web, evidence, 'resume', **data)
    state('dutyreset', version=2)
    state('dutystop', 'DISABLED', 2)
    for k in ['dutyreset', 'dutystop']:
        web.rejected_before_expiry(sessions[k].token)
    session('dutyreset', new=True)
    session('dutystop', 401)
    state('peer')
    check(web.me(sessions['peer'].token), '同名人员会话被误伤')
    print('PASS 已恢复办理。受保护两人均 v2，原会话失效，停用不可登录；同名第三人 v1 原会话有效')


def verify_onboarding(lab, web, admin, evidence, data, peer, east, west):
    roles = data['roles']
    play(lab, web, evidence, 'onboard', **data)
    employee = Browser(web, 'case.new', lab.s['changed'])
    visible(employee, [east])
    employee.call('GET', WAREHOUSES + '/' + west, expect=403)
    uid = lab.query("SELECT id FROM user_account WHERE username='case.new'", FRESH)
    check([r['id'] for r in admin.call('GET', USERS + '/' + uid + '/roles')] == [roles['east-query']],
          '新员工角色异常')
    check(lab.query(f"SELECT subject_id, warehouse_id, can_write FROM reference_warehouse_scope_item "
                    f"WHERE subject_id IN ({uid},{peer})", FRESH) == f"{uid}\t{east}\t0",
          '同名人员范围、仓库或维护标志异常')
    check(lab.query(f"SELECT COUNT(*) FROM audit_event WHERE resource_id='{uid}' "
                    "AND module_code='warehouse' AND action_code='scope.change' AND result='SUCCESS'", FRESH)
          == '1', '仓库范围成功审计并非一次')
    print('PASS 新人查看东仓 200、西仓拒绝 403。只有一次范围变更成功审计，未给同名第三人开通')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ('delivery', 'jar', 'tool', 'dist'):
        parser.add_argument(arg, type=lambda p: Path(p).resolve(strict=True))
    parser.add_argument('batch')
    parser.add_argument('scene', choices=['fixed', 'work', 'onboard', 'mismatch'])
    args = parser.parse_args()
    if not re.fullmatch(r'[a-zA-Z0-9_-]+', args.batch):
        parser.error('批次限单段数字、字母、下划线、中划线')
    evidence = APP / '.local/evidence/wp05' / args.batch
    if evidence.resolve() != evidence or evidence.exists():
        parser.error('请使用新的独立截图批次')
    check((args.dist / 'index.html').is_file(), '需生产构建')
    os.umask(0o077)
    os.environ['TZ'] = 'Asia/Shanghai'
    with tempfile.TemporaryDirectory(prefix='wp05-page-') as workdir:
        lab = Lab(workdir)
        try:
            lab.start_lab('+08:00')
            lab.assert_lab()
            lab.s['first_id'] = 12344
            lab.save()
            lab.provision(args.delivery)
            deploy(lab, args)
            for key in ('second', 'changed', 'reset'):
                lab.s[key] = secrets.token_hex(20)
            print('WP05', args.scene, 'server', sha256(args.jar.read_bytes()).hexdigest(),
                  'page', sha256((args.dist / 'index.html').read_bytes()).hexdigest())
            with preview_server(lab, args.jar, args.dist, evidence) as (web, admin):
                if args.scene == 'mismatch':
                    play(lab, web, evidence, 'mismatch')
                elif args.scene == 'fixed':
                    fixed(lab, web, admin, evidence)
                else:
                    work(lab, web, admin, evidence, onboard=args.scene == 'onboard')
        finally:
            if lab.s.get('container'):
                lab.assert_lab()
                success(run(['docker', 'stop', lab.s['container']]), '停止本批 MySQL')
                print('本批临时实例已回收')


if __name__ == '__main__':
    main()
