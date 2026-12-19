"""WP05R 四种办理状态的灾备样本。仅使用本批新建的独占实例，在同一实例另建空库恢复。"""
import argparse
import os
from pathlib import Path
from time import monotonic

from t04_mysql import DB, DDL, check, success
from t04_r02 import ROLES, start
from wp01_upgrade import snapshot
from wp05_reliability_client import execution, lookup, preview, register, request
from wp05_reliability_http import complete, finish, stop
from wp05_reliability_upgrade import OP, TABLES, contract, digest, inputs, install, isolated, review


def fixture(lab, new):
    """HTTP 产生四笔登记。两笔受理至业务开始前停机的状态用当前测试库精确条件迁移构造。"""
    with start(lab, new / 'server.jar', DB) as (_, admin):
        catalog = admin.catalog()
        role = admin.role('recover-ledger', [])
        codes = ('product:read', 'organization:read', 'role:read', 'permission:read')
        paths = [f"{ROLES}/{role}/permissions/{catalog[code]['id']}" for code in codes]
        committed = complete(admin, paths[0], 'NONE')
        first, second = (register(admin, preview(admin, path))['receipt'] for path in paths[1:3])
        lab.assert_lab()
        check(lab.query(f"""UPDATE {OP} SET claimed_at=CURRENT_TIMESTAMP(6)
              WHERE family='ROLE_PERMISSION' AND key1={int(role)} AND slot='R' AND active=1
                AND claimed_at IS NULL AND created_at<=CURRENT_TIMESTAMP(6) AND expires_at>CURRENT_TIMESTAMP(6);
              SELECT ROW_COUNT()""", DB) == '2', '隔离受理状态样本不符')
        claimed, other = lookup(admin, first), lookup(admin, second)
        check(claimed['state'] == other['state'] == 'CLAIMED', '受理状态读取错误')
        sealed = stop(admin, other, result='SEALED')
        pending = register(admin, preview(admin, paths[3]))['receipt']
        check(pending['state'] == 'PENDING' and committed['result'] == 'CHANGED', '初态不符')
        print('WP05R 4 HTTP registrations; two controlled CLAIMED fixtures; one HTTP commit and one HTTP seal')
    return role, committed, sealed, claimed, pending


def restore(lab, new, expected):
    role, committed, sealed, claimed, pending = fixture(lab, new)
    lab.assert_lab()
    start_at = monotonic()
    point = lab.position()
    check(lab.query('SELECT COUNT(*) FROM information_schema.innodb_trx') == '0', '仍有活动事务，不能备份')
    source = snapshot(lab, DB)
    tables = TABLES | {OP}
    rows = snapshot(lab, DB, tables)
    unchanged = {'permission_audit', 'reference_grant_confirmation', 'permission_role_permission'}
    grants = snapshot(lab, DB, unchanged)
    check(lab.position() == point, '备份期间存在其他提交')
    target = lab.restore('wp05recovery', source, runtime=True)
    check(snapshot(lab, target, tables) == rows and contract(lab, target) == expected,
          '恢复后 27 表数据、运行授权、结构或约束变化')
    print('WP05R point', *point, '27 tables including sessions, grants, latest versions, receipts and audit',
          digest(rows), 'backup/restore seconds', round(monotonic() - start_at, 3))
    with start(lab, new / 'server.jar', target) as (_, admin):
        for item in (committed, sealed, claimed, pending):
            check(lookup(admin, item) == item, '恢复后原回执变化')
        # 恢复后经在线登录查证，原执行请求从不重放。对两笔未决仅允许本人重新核对并停止。
        stop(admin, pending)
        stop(admin, claimed, result='SEALED')
        check(lookup(admin, committed) == committed and lookup(admin, sealed) == sealed, '终态不能被其他处理替换')
        check([item['code'] for item in admin.call('GET', f'{ROLES}/{role}/permissions')] == ['product:read'],
              '当前实际授权和本号结果不一致')
        check(lab.query(f"""SELECT COUNT(*),COUNT(active),COUNT(closed_at),COUNT(result) FROM {OP}""",
                        target) == '8\t0\t4\t4', '四笔操作未逐项闭合')
        check(snapshot(lab, target, unchanged) == grants, '查证与停止期间改变授权、权限审计或确认记录')
    check(snapshot(lab, DB, tables) == rows, '恢复演练改动了备份来源')
    print('WP05R PASS independent recovery; four receipts identical; unresolved closed by owner; '
          'no grant replay, no audit or permission change; source preserved')


def backup(lab):
    """整库备份和按主键排序的数据比对必须来自同一无并发写入窗口。"""
    lab.assert_lab()
    point = lab.position()
    check(lab.query('SELECT COUNT(*) FROM information_schema.innodb_trx') == '0', '备份前尚有活动事务')
    data = snapshot(lab, DB)
    rows = snapshot(lab, DB, TABLES | {OP})
    check(lab.position() == point, '备份窗口出现其他提交')
    return point, data, rows


def closed_admission(lab, db, role, catalog):
    """等效核验受理落库条件，不重放业务包。已成功、已封存分别验证，不能依赖五分钟到期才被拒绝。"""
    lab.assert_lab()
    for code in ('product:read', 'organization:read'):
        # 仅使用本次恢复副本的两个独占测试资源，每个恰好一条登记。省略同号约束使匹配范围更宽。
        resource = (f"scope_id=0 AND slot='R' AND family='ROLE_PERMISSION' AND actor_id={int(lab.s['first_id'])}"
                    f" AND key1={int(role)} AND key2={int(catalog[code]['id'])}")
        check(lab.query(f"""SELECT COUNT(*),COUNT(closed_at) FROM {OP} WHERE {resource}""", db) == '1\t1',
              '恢复点缺少对应办结登记')
        result = lab.sql(f"""START TRANSACTION;
            UPDATE {OP} SET claimed_at=CURRENT_TIMESTAMP(6) WHERE {resource}
              AND closed_at IS NULL AND claimed_at IS NULL
              AND CURRENT_TIMESTAMP(6)>=created_at AND CURRENT_TIMESTAMP(6)<expires_at;
            SELECT ROW_COUNT();
            SELECT COUNT(*) FROM {OP} WHERE {resource}
              AND CURRENT_TIMESTAMP(6)>=created_at AND CURRENT_TIMESTAMP(6)<expires_at;
            ROLLBACK;""", db, 'runtime')
        check(success(result, '恢复后受理条件复核') == '0\n1', '终态可再次受理或验证时已过期')
    print('WP05R S02 runtime conditional admission on two unexpired closed rows: affected 0 and 0')


def reconcile(lab, new, expected):
    """S02。以新备份保留旧点以后的真实办结和会话撤销，落后的恢复副本始终隔离。"""
    with start(lab, new / 'server.jar', DB) as (_, admin):
        catalog = admin.catalog()
        role = admin.role('restore-progress', [])
        path = f"{ROLES}/{role}/permissions/{catalog['product:read']['id']}"
        other = f"{ROLES}/{role}/permissions/{catalog['organization:read']['id']}"
        # 业务开始前的已受理状态只在本批隔离库构造，未执行授权，也不替代实际进程中断验证。
        registered = register(admin, preview(admin, other))['receipt']
        lab.assert_lab()
        check(lab.query(f"""UPDATE {OP} SET claimed_at=CURRENT_TIMESTAMP(6)
              WHERE slot='R' AND active=1 AND claimed_at IS NULL
                AND created_at<=CURRENT_TIMESTAMP(6) AND expires_at>CURRENT_TIMESTAMP(6);
              SELECT ROW_COUNT()""", DB) == '1', '受理夹具需恰好一笔')
        claimed = lookup(admin, registered)
        review_grant = preview(admin, path)
        envelope = register(admin, review_grant)
        pending = envelope['receipt']
        check(claimed['state'] == 'CLAIMED' and pending['state'] == 'PENDING', '早期恢复点状态不符')
        old_point, old_data, old_rows = backup(lab)
        # 备份后原会话仅首次发出一笔业务，另一笔由本人封存，随后真实退出。
        committed = finish(admin, review_grant, envelope, 'CHANGED',
                           request(admin, *execution(path, review_grant, envelope)))
        sealed = stop(admin, claimed, result='SEALED')
        admin.call('POST', '/api/auth/logout', expect=204)
    point, data, rows = backup(lab)
    check(point != old_point and rows != old_rows, '备份后的操作未形成可对账变化')
    stale = lab.restore('wp05stale', old_data, runtime=True)
    tables = TABLES | {OP}
    check(snapshot(lab, stale, tables) == old_rows and contract(lab, stale) == expected,
          '旧恢复点本身不完整')
    status = f"""SELECT COUNT(*),COUNT(active),COUNT(claimed_at),COUNT(result),
                 (SELECT COUNT(revoked_at) FROM auth_session) FROM {OP}"""
    check(lab.query(status, stale) == '2\t2\t1\t0\t0' and lab.query(status, DB) == '4\t0\t2\t2\t1',
          '旧点与最新办理、注销事实不符预期')
    print('WP05R S02 stale point isolated: two open registrations, missing completion, seal and logout')
    # 只在与最新主库一致的独立副本开放应用。旧点无登录、补写、按旧号重办或清表。
    target = lab.restore('wp05current', data, runtime=True)
    check(contract(lab, target) == expected and snapshot(lab, target, tables) == rows,
          '前向恢复结构、运行授权或数据与主库不同')
    facts = {OP, 'permission_role_permission', 'permission_audit', 'reference_grant_confirmation'}
    before = snapshot(lab, target, facts)
    with start(lab, new / 'server.jar', target) as (_, admin):
        # 新会话按原办理查证。不重复发送业务或旧凭据，同号须无可受理项、已有唯一终态。
        check(lookup(admin, pending) == committed and lookup(admin, claimed) == sealed,
              '恢复后同号未返回最新提交或封存事实')
        closed_admission(lab, target, role, catalog)
        check(lab.query(f"""SELECT COUNT(*) FROM {OP} WHERE slot='R'
                   AND claimed_at IS NULL AND closed_at IS NULL""", target) == '0',
              '存在可再次受理的旧登记')
        check(lab.query(status, target) == '4\t0\t2\t2\t1', '新登录改变旧会话撤销或操作终态')
        check([item['code'] for item in admin.call('GET', f'{ROLES}/{role}/permissions')] == ['product:read'],
              '恢复后实际权限未保留唯一成功变更')
    check(snapshot(lab, target, facts) == before and snapshot(lab, stale, tables) == old_rows
          and snapshot(lab, DB, tables) == rows, '对账期间改动原件或授权流水')
    print('WP05R S02 PASS newer 27-table point restored; original commit, seal, logout retained; '
          'zero eligible registrations; read-only receipt checks, no old execution packet sent')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    parser.add_argument('previous', type=Path)
    parser.add_argument('candidate', type=Path)
    parser.add_argument('--repository', type=Path, required=True, help='本批 JDK 21 平台制品仓库')
    args = parser.parse_args()
    os.umask(0o077)
    os.environ['TZ'] = 'Asia/Shanghai'
    new = args.candidate.resolve()
    delivery, *_ = inputs(args.archive.resolve(), args.previous.resolve(), new, args.repository.resolve())
    with isolated() as lab:
        install(lab, new, delivery, DDL)
        restore(lab, new, review(lab, DB))
    with isolated() as lab:
        install(lab, new, delivery, DDL)
        reconcile(lab, new, review(lab, DB))


if __name__ == '__main__':
    main()
