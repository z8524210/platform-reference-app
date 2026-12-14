"""WP01 路径 B。只接收交付目录和两代应用制品，数据库始终是本批新建的临时 MySQL。"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import secrets
import subprocess
import tempfile

from t04_mysql import APP, DB, DDL, INIT, Lab, REFERENCE, RUNTIME, check, run, success
from t04_r02 import Browser, PAGE, ROLES, USERS, start
from t05 import (PRODUCTS, WAREHOUSES, assignment_fixture, details, grant, scope, selection,
                 unit, view_only, visible, warehouse)

T05 = 'a467252593f3035c3c1208212dd934f5d72bef6b'
UPGRADE = APP / 'sql/upgrade/WP01__upgrade_warehouse_scope.sql'
REVIEW = APP / 'sql/upgrade/WP01__review_warehouse_access.sql'
RESTORE = 'wp01restore'
NEW = 'wp01init'
SCOPES = ('reference_warehouse_scope', 'reference_warehouse_scope_item')


def baseline(file, digest):
    data = subprocess.check_output(['git', '--no-optional-locks', 'show', T05 + ':' + str(file.relative_to(APP))],
                                   cwd=APP)
    check(hashlib.sha256(data).hexdigest() == digest, 'T05 脚本与原件不符')
    return data


def install_t05(lab, delivery, jar):
    """实际使用旧版开户和初始化，运行账号保持 T05 原来的列授权。"""
    old = lab.work / DDL.name
    old.write_bytes(baseline(DDL, 'a5cfc172ccfda95f7ec8e45d355f7a19b1cf069abff6e64ecb9c9223233be77f'))
    dml = baseline(INIT, '4d6618f0ff4a028cd173b4551468bc21e15c0e3457f936e0dc9341b87406bd2b')
    lab.provision(delivery, ddl=old)
    lab.boot(jar, DB)
    success(lab.sql(dml, DB, 'deploy'), 'T05 首户初始化')
    lab.query(f"""
        ALTER USER 'bootstrap'@'%' ACCOUNT LOCK;
        ALTER USER 'deploy'@'%' ACCOUNT LOCK;
        GRANT UPDATE (name,description,enabled,update_time,update_by) ON {DB}.permission_definition TO runtime;
        GRANT SELECT,UPDATE (delegable,additional_sensitive,update_time,update_by)
            ON {DB}.reference_permission_policy TO runtime;
        GRANT INSERT ON {DB}.reference_permission_policy_audit TO runtime;
        GRANT INSERT ON {DB}.reference_grant_confirmation TO runtime;
        GRANT SELECT,INSERT,UPDATE (name,description,enabled,version,update_time,update_by)
            ON {DB}.reference_product TO runtime;
        GRANT SELECT,INSERT,UPDATE (name,organization_id,address,description,enabled,version,update_time,update_by)
            ON {DB}.reference_warehouse TO runtime;
        GRANT SELECT,INSERT,UPDATE (mode,version,update_time,update_by) ON {DB}.reference_warehouse_scope TO runtime;
        GRANT SELECT,INSERT,DELETE ON {DB}.reference_warehouse_scope_item TO runtime""")
    (lab.work / 'deployment/approval.properties').unlink()
    print('T05 历史初始化脚本原件及哈希校验通过', T05)


def old_preview(admin, uid, mode, ids=()):
    path = scope(uid)
    body = {**selection(mode, ids), 'version': admin.call('GET', path)['version']}
    change = admin.call('POST', path + '/impact', body)
    check(change['changed'], 'T05 需要真实范围变更')
    return {**body, 'confirmed': change['requiresCheck'], 'fingerprint': change['fingerprint']}


def employees(lab, jar):
    """旧应用建立代表性资料与实际资格。这里只让建档员缺查询动作，精确验证一项已知资格变化。"""
    ids, logins = {}, {}
    with start(lab, jar, DB) as (web, admin):
        org = unit(admin, 'HQ')['id']
        admin.call('POST', PRODUCTS, {'code': 'SKU', 'name': '原商品', 'unit': '个', 'description': None})
        first = admin.call('POST', WAREHOUSES, warehouse('Beijing', org))['id']
        catalog = admin.catalog()

        def employee(name, actions, mode=None):
            credentials = ('wp.' + name, secrets.token_hex(20))
            uid = admin.create(*credentials)
            ids[name], logins[name] = uid, credentials
            rid = admin.role('wp-' + name, [catalog['warehouse:' + action]['id'] for action in actions])
            check(admin.grant(f'{USERS}/{uid}/roles/{rid}'), 'T05 赋角')
            if mode:
                change = old_preview(admin, uid, mode, [first] if mode == 'SPECIFIED' else [])
                check(admin.call('PUT', scope(uid), change), 'T05 单范围授权')
            return rid

        employee('reader', ['read'], 'ALL')
        editor_role = employee('editor', ['read', 'update', 'status'], 'SPECIFIED')
        employee('creator', ['create'], 'ALL')
        employee('absent', ['read'])
        employee('closed', ['read'], 'SPECIFIED')
        closed = ids['closed']
        check(admin.call('PUT', scope(closed), old_preview(admin, closed, 'NONE')), 'T05 撤销至 NONE')
        employee('former', ['read', 'update'], 'SPECIFIED')
        admin.call('PUT', f"{USERS}/{ids['former']}/status", {'status': 'DISABLED'}, 204)
        disabled = employee('paused', ['read', 'update'], 'ALL')
        admin.call('PUT', f'{ROLES}/{disabled}/status', {'enabled': False})
        # T05 允许具备创建动作、ALL、有效组织的人员直接建档，WP01 还要查询动作。
        second = Browser(web, *logins['creator']).call('POST', WAREHOUSES, warehouse('Shanghai', org))['id']
        visible(Browser(web, *logins['reader']), [first, second])
        visible(Browser(web, *logins['editor']), [first])
        pending = old_preview(admin, ids['editor'], 'ALL')
        role_path = f"{USERS}/{ids['reader']}/roles/{editor_role}"
        confirmation = admin.confirm(role_path, 'CHECK')
    assignment_fixture(lambda sql: lab.query(sql, DB), lab.s['first_id'], ids['editor'], org)
    return ids, logins, org, first, second, pending, role_path, confirmation


def snapshot(lab, schema, tables=()):
    """备份只在内存，显式主键排序。传入表集合时仅导出这些表的数据比较字节。"""
    command = ['docker', 'exec', '-e', 'MYSQL_PWD', lab.s['container'], 'mysqldump', '--protocol=TCP',
               '-h127.0.0.1', '-uroot', '--single-transaction', '--quick', '--no-tablespaces',
               '--set-gtid-purged=OFF', '--hex-blob', '--order-by-primary', '--skip-add-drop-table', '--skip-comments']
    if tables:
        command.append('--no-create-info')
    result = subprocess.run([*command, schema, *sorted(tables)], capture_output=True, timeout=90,
                            env={**os.environ, 'MYSQL_PWD': lab.s['root']})
    check(result.returncode == 0 and result.stdout, '临时整库或数据导出失败')
    return result.stdout


def review(lab, schema):
    columns = ('uid status first system read write version disabled_roles has_create has_maintain '
               'can_view can_edit can_toggle old_create new_create govern latent_write review_create').split()
    rows, items = {}, []
    for line in lab.query(REVIEW.read_text(), schema).splitlines():
        fields = line.split('\t')
        if len(fields) == 3:
            items.append(fields)
        else:
            check(len(fields) == len(columns) and fields[0] not in rows, '升级报告缺字段或重复用户')
            rows[fields[0]] = dict(zip(columns, fields))
    return rows, items


def verify_review(lab, ids, rows, items):
    first = str(lab.s['first_id'])
    check(set(rows) == {*ids.values(), first} and rows[first]['first'] == rows[first]['system'] == '1'
          and rows[first]['govern'] == rows[first]['new_create'] == '1', '首户治理或建档资格缺失')
    check([uid for uid, row in rows.items() if row['old_create'] != row['new_create']] == [ids['creator']]
          and rows[ids['creator']]['old_create'] == rows[ids['creator']]['review_create'] == '1',
          '未准确识别仅有创建动作且持 ALL 的旧建档人')
    check(rows[ids['former']]['status'] == 'DISABLED' and rows[ids['paused']]['disabled_roles'] == '1'
          and {uid for uid, row in rows.items() if row['latent_write'] == '1'}
          == {ids[k] for k in ('reader', 'creator', 'former', 'paused')},
          '潜在维护范围或停用关系识别错误')
    check(rows[ids['editor']]['can_edit'] == rows[ids['editor']]['can_toggle'] == '1'
          and rows[ids['reader']]['can_view'] == '1' and rows[ids['reader']]['can_edit'] == '0'
          and rows[ids['absent']]['version'] == '0' and rows[ids['closed']]['read'] == 'NONE'
          and rows[ids['closed']]['version'] == '2' and len(items) == 2, '实际动作、缺记录或撤销记录不符')


def reject(lab, schema, sql, reason):
    result = lab.sql(sql, schema)
    check(result.returncode != 0 and '1062' in result.stderr and reason in result.stderr, '应拦截 ' + reason)


def upgrade(lab, ids):
    """隔离验证使用备份副本做负例，实际升级直接执行原文件。"""
    lab.assert_lab()
    before, items = review(lab, DB)
    verify_review(lab, ids, before, items)
    backup = snapshot(lab, DB)
    lab.query('CREATE DATABASE ' + RESTORE)
    success(lab.sql(backup, RESTORE), '恢复至独立空库')
    tables = set(RUNTIME) | set(REFERENCE)
    check(snapshot(lab, DB, tables) == snapshot(lab, RESTORE, tables)
          and review(lab, RESTORE) == (before, items), '试恢复后数据不一致')
    print('W17 停写整库备份、空库恢复及 26 表有序逐行比较通过')
    other = snapshot(lab, DB, tables - set(SCOPES))
    script = UPGRADE.read_text()
    lab.query('CREATE DATABASE ' + NEW)
    reject(lab, NEW, script, 'WP01_not_T05_columns')
    reject(lab, RESTORE, "SET SESSION sql_safe_updates=1;\n" + script, 'WP01_target_or_session')
    lab.query(f"GRANT UPDATE(mode) ON {RESTORE}.reference_warehouse_scope TO deploy")
    reject(lab, RESTORE, script, 'WP01_mode_grant')
    lab.query(f"UPDATE reference_warehouse_scope SET mode='NONE' WHERE subject_id={ids['editor']}", RESTORE)
    reject(lab, RESTORE, script, 'WP01_invalid_source')
    lab.query('ALTER TABLE reference_warehouse_scope DROP CHECK ck_reference_scope_mode', RESTORE)
    reject(lab, RESTORE, script, 'WP01_not_T05_constraints')

    result = lab.query(script, DB).splitlines()
    check(result[0].endswith("'runtime'@'%'\tT05_CHECKED") and result[-1] == f'{DB}\t7\t2\t4\t1\tWP01_CHECKED',
          '升级回执或影响人数错误')
    expected = sorted((uid, row['read'], row['latent_write'], str(int(row['old_create'] != row['new_create'])))
                      for uid, row in before.items() if row['latent_write'] == '1' or row['old_create'] != row['new_create'])
    check(sorted(tuple(line.split('\t')) for line in result[1:-1]) == expected, '升级提示与独立查询不符')
    reject(lab, DB, script, 'WP01_not_T05_columns')
    columns = lab.query(f"""SELECT column_name FROM information_schema.column_privileges
        WHERE table_schema='{DB}' AND table_name='reference_warehouse_scope'
          AND grantee='''runtime''@''%''' AND privilege_type='UPDATE'""").splitlines()
    check(sorted(columns) == ['read_mode', 'update_by', 'update_time', 'version', 'write_mode']
          and '1143' in lab.sql('UPDATE reference_warehouse_scope SET create_by=1 WHERE 1=0', DB, 'runtime').stderr,
          '运行账号列授权不等价')
    success(lab.sql(DDL.read_bytes(), NEW), '当前新装 V001')
    for table in SCOPES:
        query = 'SHOW CREATE TABLE ' + table
        check(lab.query(query, NEW) == lab.query(query, DB), '新装、升级结构或约束不符 ' + table)
    for sql in ("UPDATE reference_warehouse_scope SET write_mode='ALL' WHERE read_mode='SPECIFIED'",
                'UPDATE reference_warehouse_scope_item SET can_write=2'):
        check('3819' in lab.sql(sql, DB).stderr, '非法值应触发 CHECK')
    # 已有主记录统一加一，缺记录仍为版本零。动作、恢复风险、仓库明细均须和预判完全一致。
    for row in before.values():
        if row['version'] != '0':
            row['version'] = str(int(row['version']) + 1)
    check(review(lab, DB) == (before, items) and other == snapshot(lab, DB, tables - set(SCOPES)),
          '升级影响超出两表或兼容转换不符')
    print('W17 错结构、会话限制、异常列授权、数据异常、部分 DDL、重复执行均拦截。运行列权限等价。'
          '两表与 V001 SHOW CREATE 完全相同，非法值受约束')
    print('W15 其余 24 表数据逐字节一致，8 账户、7 份范围、2 条指定成员，4 人有潜在维护范围，'
          '仅缺查询动作的 1 位旧建档人资格收缩，无其他变化')


def verify_application(lab, jar, ids, logins, org, first, second, pending, role_path, confirmation):
    """启动新制品，验证升级前的凭据可用、已预览未提交的授权失效、允许与拒绝均按新规则执行。"""
    uid = ids['editor']
    path = scope(uid)
    audit = f"""SELECT details FROM audit_event WHERE module_code='warehouse' AND action_code='scope.change'
        AND resource_id='{uid}' AND result='SUCCESS' ORDER BY id"""
    history = lab.query(audit, DB)
    check(json.loads(history)['afterMode'] == 'SPECIFIED', '需保留 T05 历史事件')
    with start(lab, jar, DB) as (web, admin):
        for name, expected, version in (
                ('closed', selection('NONE'), '3'), ('absent', selection('NONE'), '0'),
                ('former', selection('SPECIFIED', [first]), '2'), ('paused', selection('ALL'), '2'),
                ('editor', selection('SPECIFIED', [first]), '2'), ('reader', selection('ALL'), '2')):
            row = admin.call('GET', scope(ids[name]))
            check(row['read'] == row['write'] == expected and row['version'] == version,
                  '新应用回读 T05 数据不符 ' + name)
        current = admin.call('GET', path)
        admin.call('PUT', path, pending, 400)
        adapted = {'read': selection('ALL'), 'write': selection('ALL'), 'confirmed': True,
                   'fingerprint': pending['fingerprint'], 'version': str(pending['version'])}
        admin.call('PUT', path, adapted, 409)
        admin.call('PUT', path, {**adapted, 'version': current['version']}, 409)
        admin.call('PUT', role_path, confirmation, 409)
        check(current == admin.call('GET', path), '旧确认不能变更权限')
        Browser(web, *logins['paused']).call('GET', WAREHOUSES + PAGE, expect=403)
        Browser(web, *logins['creator']).call('POST', WAREHOUSES, warehouse('NoRead', org), 403)
        reader = Browser(web, *logins['reader'])
        editor = Browser(web, *logins['editor'])
        visible(reader, [first, second])
        visible(editor, [first])
        view_only(reader, first)
        grant(admin, uid, 'ALL', write_mode='SPECIFIED', write_ids=[first], risk=True)
        future = admin.call('POST', WAREHOUSES, warehouse('New', org))['id']
        visible(reader, [first, second, future])
        visible(editor, [first, second, future])
        view_only(editor, second)
        view_only(editor, future)
        update = WAREHOUSES + '/' + first
        editor.call('PUT', update, details(editor.call('GET', update), '已核准维护'))
        grant(admin, uid, 'NONE')
        visible(editor, [])
    old, changed, revoked = lab.query(audit, DB).splitlines()
    check(old == history, '历史事件被重写')
    changed, revoked = json.loads(changed), json.loads(revoked)
    check(changed['format'] == revoked['format'] == '2' and changed['beforeVersion'] == '2'
          and changed['afterVersion'] == revoked['beforeVersion'] == '3' and revoked['afterVersion'] == '4'
          and changed['afterReadMode'] == revoked['beforeReadMode'] == 'ALL'
          and changed['afterWriteMode'] == revoked['beforeWriteMode'] == 'SPECIFIED'
          and changed['afterItems1'] == revoked['beforeItems1'] == 'W' + first
          and revoked['afterReadMode'] == revoked['afterWriteMode'] == 'NONE', '双范围变更和撤销审计不符')
    print('W15/W16/W17 新应用运行、旧请求 400、旧版本/摘要/赋角确认 409，原凭据登录、仅缺查询的建档人 403，'
          '首户建档、未来仓库、局部维护、撤销及两版审计均通过')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('delivery', type=Path)
    parser.add_argument('t05_jar', type=Path)
    parser.add_argument('wp01_jar', type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    os.environ['TZ'] = 'Asia/Shanghai'
    check(args.t05_jar.read_bytes() != args.wp01_jar.read_bytes(), '必须提供两代独立制品')
    print('WP01 JAR SHA-256', hashlib.sha256(args.wp01_jar.read_bytes()).hexdigest())
    with tempfile.TemporaryDirectory(prefix='wp01-upgrade-') as root:
        lab = Lab(root)
        try:
            lab.start_lab('+08:00')
            lab.assert_lab()
            install_t05(lab, args.delivery, args.t05_jar)
            data = employees(lab, args.t05_jar)
            upgrade(lab, data[0])
            verify_application(lab, args.wp01_jar, *data)
        finally:
            if lab.s.get('container'):
                lab.assert_lab()
                success(run(['docker', 'stop', lab.s['container']]), '回收本批隔离 MySQL')
                print('本批独立临时 MySQL 已停止')


if __name__ == '__main__':
    main()
