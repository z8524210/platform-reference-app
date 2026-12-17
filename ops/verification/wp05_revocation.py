"""WP05 A22 仅在独占新装库中用真实管理员调整岗位，等待页面核对完毕才推进下一步。"""
import argparse
from contextlib import ExitStack
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import tempfile
from threading import Timer

from t04_mysql import APP, LOGIN, Lab, check, run, success, write_private
from t04_r02 import Browser, CONTEXT, FRESH, PAGE, ROLES, USERS, preview_server
from t05 import deploy
from wp05_auth import DIRECTORY, READ, UPDATE, without_system_permission


def verify(lab, args, evidence):
    lab.start_lab('+08:00')
    lab.assert_lab()
    lab.provision(args.delivery)
    deploy(lab, args)
    for key in ('second', 'changed', 'reset'):
        lab.s[key] = secrets.token_hex(24)
    with preview_server(lab, args.jar, args.dist, evidence) as (web, admin):
        catalog = admin.catalog()
        roles = {name: admin.role('post-' + name, [catalog[code]['id']])
                 for name, code in [('directory', DIRECTORY), ('profile', READ), ('other', READ), ('edit', UPDATE)]}
        staff = admin.create('post.staff', lab.s['second'])
        target = admin.create('post.target', lab.s['changed'])
        current = Browser(web, 'post.staff', lab.s['second'])
        member = f'{USERS}/{staff}/roles/'
        for name, role in roles.items():
            check(admin.grant(member + role, 'NONE' if name == 'directory' else 'CHECK'), '岗位预置失败')
        admin.call('PUT', f'{USERS}/{target}/profile', {'nickname': '待核对员工', 'email': 'demo@example.invalid'})
        write_private(lab.work / 'a22.json', json.dumps({
            'username': LOGIN, 'password': lab.s['first'], 'staffPassword': lab.s['second'],
            'staff': staff, 'target': target, 'roles': roles
        }))
        with ExitStack() as temporary:
            def command(action):
                """仅处理固定的隔离样本指令，不接收任意目标、SQL、路径或凭据。"""
                link = member + roles['profile']
                status = f"{ROLES}/{roles['profile']}/status"
                if action == 'suspend':
                    admin.call('PUT', status, {'enabled': False})
                elif action == 'restore':
                    admin.grant(status, 'CHECK')
                elif action == 'grant':
                    check(admin.grant(link, 'CHECK'), '原岗位读取未恢复')
                elif action == 'revoke':
                    check(admin.call('DELETE', link), '撤销读取未生效')
                elif action == 'leave':
                    check(admin.call('DELETE', member + roles['directory']), '撤销目录未生效')
                elif action in {'admin-restrict', 'role-restrict'}:
                    removed = READ if action == 'admin-restrict' else 'role:read'
                    temporary.enter_context(without_system_permission(lab, removed))
                    permissions = set(admin.call('GET', CONTEXT)['permissions'])
                    check({DIRECTORY, 'user:role:manage'} <= permissions and removed not in permissions,
                          '管理员单项降权的受控前提不符')
                    admin.call('GET', f'{USERS}/{target}/roles')
                    if removed == READ:
                        admin.call('GET', f'{USERS}/{target}/warehouse-scope', expect=403)
                    else:
                        admin.call('GET', ROLES + PAGE, expect=403)
                        admin.call('GET', f'{USERS}/{target}')
                    return
                elif action == 'admin-restore':
                    temporary.close()
                    check({READ, 'role:read'} <= set(admin.call('GET', CONTEXT)['permissions']), '管理员权限尚未恢复')
                    return
                elif action not in {'multisource', 'restricted'}:
                    raise RuntimeError('未识别的验证指令')
                allowed = action in {'restore', 'grant', 'multisource'}
                expected = {UPDATE}
                if action != 'leave':
                    expected.add(DIRECTORY)
                if allowed:
                    expected.add(READ)
                check(set(current.call('GET', CONTEXT)['permissions']) == expected, '原令牌实际权限不符')
                current.call('GET', f'{USERS}/{target}', expect=200 if allowed else 403)
                current.call('GET', USERS + PAGE, expect=200 if allowed else 403)
                current.call('GET', '/api/admin/user-directory' + PAGE, expect=403 if action == 'leave' else 200)

            env = {**os.environ, 'R02_ORIGIN': web.origin, 'R02_WORK': str(lab.work), 'R02_EVIDENCE': str(evidence)}
            with subprocess.Popen(['node', 'tests/wp05-revocation.mjs'], cwd=APP / 'web', text=True, env=env,
                                  stdout=subprocess.PIPE, stdin=subprocess.PIPE) as child:
                timeout = Timer(420, child.kill)
                timeout.start()
                try:
                    for line in child.stdout:
                        command(line.strip())
                        child.stdin.write('ok\n')
                        child.stdin.flush()
                    check(child.wait() == 0, 'A22 页面验证失败，请核对最后的场景名')
                finally:
                    timeout.cancel()
                    if child.poll() is None:
                        child.kill()
        remaining = admin.call('GET', member.rstrip('/'))
        check([role['id'] for role in remaining] == [roles['edit']], '最终角色来源有误')
        check(not admin.call('GET', f'{USERS}/{target}/roles') and
              lab.query(f"SELECT COUNT(*) FROM permission_audit WHERE subject_id={target}", FRESH) == '0',
              '确认过期的目标不应新增角色或授权审计')
        check(lab.query(f'SELECT nickname,avatar,eligibility_version FROM user_account WHERE id={target}', FRESH)
              == '回执中断后核对\texisting.png\t1', '已确认和回执中断后的真实提交终态不符')
        check(lab.query(f"""SELECT COUNT(*) FROM permission_role_permission p JOIN permission_definition d
              ON d.id=p.permission_id JOIN permission_role r ON r.id=p.role_id WHERE r.code='system-admin'
              AND d.code='user:read'""", FRESH) == '1', '模拟缺权后系统绑定未恢复')
        print('PASS A22 原令牌持续核对，最终仅有修改权，旧列表/详情/目录 403，'
              '真实写入终态和头像、资格版本、管理员关系均核实')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('delivery', 'jar', 'tool', 'dist'):
        parser.add_argument(name, type=lambda p: Path(p).resolve(strict=True))
    parser.add_argument('batch')
    args = parser.parse_args()
    if not re.fullmatch(r'[a-zA-Z0-9_-]+', args.batch):
        parser.error('证据批次须为单段名称')
    evidence = APP / '.local/evidence/wp05' / args.batch
    if evidence.resolve() != evidence or evidence.exists() or not (args.dist / 'index.html').is_file():
        parser.error('需要新批次和本次实际生产构建')
    os.umask(0o077)
    os.environ['TZ'] = 'Asia/Shanghai'
    with tempfile.TemporaryDirectory(prefix='wp05-revocation-') as work:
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
