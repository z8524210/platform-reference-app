"""仅在本次一次性新库设置故障点。运行正式 JAR，不在应用中增加故障开关。"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import hashlib
import http.client
import os
from pathlib import Path
import subprocess
import tempfile
import time
from unittest.mock import patch

from t04_mysql import DB, LOGIN, Lab, check, run, success
from t04_r02 import Browser, FRESH, ROLES, start
from t05 import deploy
from wp05_grant_cost import connections
from wp05_reliability_client import OPS, execution, lookup, preview, register, registration, request
from wp05_reliability_http import by_key, complete, counts as totals, require_bound, stop, stop_body


def wait_for(lab, query, expected='1'):
    """仅观测本实例的事务和同步点，不采集会话参数或语句原文。"""
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        if lab.query(query, FRESH) == expected:
            return
        time.sleep(.04)
    raise RuntimeError('缺少真实同步点')


RUNTIME_PAUSED = ("SELECT COUNT(*) FROM performance_schema.threads WHERE PROCESSLIST_USER='runtime' "
                  "AND PROCESSLIST_STATE='User sleep'")


def inject(lab, admin):
    """按原规则在写前、写后、实际提交前三个位置，分别用独立连接调整测试库策略。"""
    def query(sql):
        return lab.query(sql, FRESH)

    def counts():
        return query(f"""SELECT (SELECT COUNT(*) FROM permission_role_permission WHERE role_id={role}),
        (SELECT COUNT(*) FROM permission_audit),(SELECT COUNT(*) FROM reference_grant_confirmation)""")

    role = admin.role('revoke-at-commit', [])
    catalog = admin.catalog()
    direct = ROLES + '/' + role + '/permissions/'
    sensitive = direct + catalog['user:read']['id']
    baseline = counts()
    # 确保敏感空角色要提交确认流水，用写入前触发点区分 Permission 返回和外层真实提交。
    for phase in ('before', 'after', 'commit'):
        code = 'user:read' if phase == 'commit' else 'user:directory:read'
        path = direct + catalog[code]['id']
        review = preview(admin, path)
        envelope = register(admin, review)
        with ThreadPoolExecutor(2) as pool:
            if phase == 'before':
                holder = pool.submit(query, "START TRANSACTION; SELECT id FROM permission_write_lock "
                                           "WHERE id=1 FOR UPDATE; DO SLEEP(4); COMMIT")
                wait_for(lab, "SELECT COUNT(*) FROM performance_schema.threads "
                              "WHERE PROCESSLIST_USER='root' AND PROCESSLIST_STATE='User sleep'")
            else:
                table = 'permission_audit' if phase == 'after' else 'reference_grant_operation'
                delay = "IF(NEW.slot='T' AND NEW.result='CHANGED',SLEEP(4),0)" if phase == 'commit' else "SLEEP(4)"
                query(f"CREATE TRIGGER stage_point BEFORE INSERT ON {table} FOR EACH ROW SET @pause_r32 = {delay}")
            future = pool.submit(request, admin, *execution(path, review, envelope), expect=403)
            if phase == 'before':
                wait_for(lab, "SELECT COUNT(*) FROM performance_schema.data_lock_waits")
            else:
                wait_for(lab, RUNTIME_PAUSED)
            check(query(f"UPDATE reference_permission_policy SET delegable=0 WHERE permission_code='{code}' "
                        "AND delegable=1; SELECT ROW_COUNT()") == '1', '策略未变更')
            result = future.result(timeout=35)
            if phase == 'before':
                holder.result()
            else:
                query("DROP TRIGGER stage_point")
            check(counts() == baseline and connections(lab)[1:] == (0, 0), '外部撤权未回滚或连接未归还')
            check(query(f"UPDATE reference_permission_policy SET delegable=1 WHERE permission_code='{code}' "
                        "AND delegable=0; SELECT ROW_COUNT()") == '1', '样本策略未恢复')
        check(lookup(admin, envelope['receipt'])['result'] == 'ROLLED_BACK', '错误终态')
        print('PASS policy-changed', phase, 'http 403', result, 'unchanged, ROLLED_BACK, pool', connections(lab))
    return role, sensitive, catalog['user:read']['id']


@contextmanager
def process(lab, jar):
    """只捕获本验证夹具直接启动的一个 JVM，不根据进程名或端口查杀。"""
    live = []
    original = subprocess.Popen

    def launch(command, *args, **kwargs):
        child = original(command, *args, **kwargs)
        if command == [lab.java, '-jar', str(jar.resolve())] and kwargs.get('cwd') == lab.work:
            live.append(child)
        return child
    with patch('t03_http.subprocess.Popen', launch), start(lab, jar, FRESH) as (_, admin):
        check(len(live) == 1 and live[0].poll() is None, '未找到独占测试进程')
        yield live[0], admin


def interrupt(lab, child, admin, args):
    """只在本库事务确实抵达断点时结束本夹具持有的独占 JVM。"""
    lab.assert_lab()
    with ThreadPoolExecutor(1) as pool:
        response = pool.submit(request, admin, *args)
        wait_for(lab, RUNTIME_PAUSED)
        check(child.poll() is None, '进程提前结束')
        child.kill()
        child.wait(10)
        try:
            response.result(timeout=10)
        except (http.client.RemoteDisconnected, ConnectionResetError):
            pass
        else:
            raise RuntimeError('进程退出却有执行回执')


def crash(lab, child, admin, path, phase):
    """T1、T2、T3 及独立 T4 分开断开。仅在本库设置短期断点，不改动候选包。"""
    review = preview(admin, path)
    anchor = 'INSERT ON reference_grant_operation'
    if phase == 'register':
        body = registration(review)
        admin.web.secret_values.add(body['registrationKey'])
        args = ('POST', OPS, body)
        condition = "NEW.slot='R'"
    else:
        envelope = register(admin, review)
        if phase == 'stop':
            args = ('POST', OPS + '/seal', stop_body(admin, envelope['receipt']))
            condition = "NEW.slot='T' AND NEW.reason='STOP'"
        else:
            args = execution(path, review, envelope)
            if phase == 'claim':
                anchor = 'UPDATE ON reference_grant_operation'
                condition = 'NEW.claimed_at IS NOT NULL AND OLD.claimed_at IS NULL'
            elif phase == 'business':
                # T2 已经提交，Permission 尚未插入新关系。
                anchor = 'INSERT ON permission_role_permission'
                condition = 'TRUE'
            elif phase == 'finish':
                # 业务、审计和确认已写，仍未提交 T3。
                condition = "NEW.slot='T' AND NEW.result='CHANGED'"
            elif phase == 'rollback':
                # 先让确认失败，等待 T3 完成回滚再阻塞 T4 的终态写入。
                lab.query("CREATE TRIGGER fail_confirmation BEFORE INSERT ON reference_grant_confirmation "
                          "FOR EACH ROW SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='test rollback'", FRESH)
                condition = "NEW.slot='T' AND NEW.result='ROLLED_BACK'"
            else:
                raise ValueError('未知的事务断点')
    lab.query(f'CREATE TRIGGER freeze_step BEFORE {anchor} FOR EACH ROW SET @pause = '
              f'IF({condition}, SLEEP(5), 0)', FRESH)
    interrupt(lab, child, admin, args)
    # DDL 与原事务互斥。停机后还要核实已无运行连接，不能用网络断开推断回滚。
    lab.query('DROP TRIGGER freeze_step', FRESH)
    if phase == 'rollback':
        lab.query('DROP TRIGGER fail_confirmation', FRESH)
    check(connections(lab) == (0, 0, 0), '断点后仍有运行连接')
    return body['registrationKey'] if phase == 'register' else envelope['receipt']


def compete(lab, admin, role, path, permission, stop_first):
    """同一人的明确停止与首次执行各发一次，两个方向分别在终态未提交时启动另一请求。"""
    lab.assert_lab()
    before = totals(lab)
    review = preview(admin, path)
    envelope = register(admin, review)
    pending = envelope['receipt']
    write = execution(path, review, envelope)
    seal = ('POST', OPS + '/seal', stop_body(admin, pending))
    csrf = admin.call('GET', '/api/auth/csrf')['token']
    admin.web.secret_values.add(csrf)
    first, second = (seal, write) if stop_first else (write, seal)
    lab.query("CREATE TRIGGER hold_result BEFORE INSERT ON reference_grant_operation "
              "FOR EACH ROW SET @pause = IF(NEW.slot='T', SLEEP(3), 0)", FRESH)
    with ThreadPoolExecutor(2) as pool:
        leading = pool.submit(request, admin, *first, csrf=csrf)
        wait_for(lab, RUNTIME_PAUSED)
        following = pool.submit(request, admin, *second, csrf=csrf, expect=200 if stop_first else 409)
        # 核对在途时刻主库尚不可见终态，再分别检查两个实际响应。
        check(totals(lab) == (*before[:3], before[3] + 1, before[4])
              and not leading.done() and not following.done(), '未观测到两个在途请求或未提交状态提前可见')
        winner = leading.result(timeout=15)
        other = following.result(timeout=15)
    lab.query('DROP TRIGGER hold_result', FRESH)
    check(lookup(admin, pending) == winner and winner['state'] == 'CLOSED', '胜者与主库终态不一致')
    if stop_first:
        check(other == winner and winner['result'] == 'NOT_EXECUTED' and winner['claimedAt'] is None,
              '先停止未能阻止待执行项受理')
    else:
        check(other == 'REFERENCE_GRANT_CHANGED' and winner['result'] == 'CHANGED' and winner['claimedAt'],
              '停止改写了已成功的终态')
    change = 0 if stop_first else 1
    check(totals(lab) == (before[0] + change, before[1] + change, before[2], before[3] + 1, before[4] + 1),
          '竞争后权限审计、确认、登记或终态不符合唯一胜者')
    require_bound(lab, role, permission, not stop_first)
    if not stop_first:
        complete(admin, path, 'NONE', False)
        require_bound(lab, role, permission, False)
    print('PASS race', 'stop first' if stop_first else 'execute first', winner['result'],
          'audit and confirmation delta', change, 'R/T +1')


def scenario(lab, jar):
    with start(lab, jar, FRESH) as (_, admin):
        role, path, permission = inject(lab, admin)
        for stop_first in (True, False):
            compete(lab, admin, role, path, permission, stop_first)
    for phase in ('register', 'claim', 'business', 'finish', 'rollback', 'stop'):
        with process(lab, jar) as (child, admin):
            before = totals(lab)
            pending = crash(lab, child, admin, path, phase)
        with start(lab, jar, FRESH) as (_, admin):
            t0 = time.monotonic()
            if phase == 'register':
                # 原进程已退出，实例已隔离且无在途事务。另核全库及关系，不能只凭本人查空重办。
                check(by_key(admin, pending, expect=409) == 'REFERENCE_GRANT_UNAVAILABLE', '登记中断后查证不符')
                check(totals(lab) == before, '登记未提交却有新增记录')
                require_bound(lab, role, permission, False)
                print('PASS crash register: no R/T, no business submission, no change')
                continue
            state = lookup(admin, pending)
            unclaimed = phase in ('claim', 'stop')
            check(state['state'] == ('PENDING' if unclaimed else 'CLAIMED')
                  and (state['claimedAt'] is None) == unclaimed and state['result'] is None, '进程中断后终态不符')
            check(request(admin, 'GET', OPS + '/recent')[0] == state, '无号找回未定位到本人未决项')
            result = 'NOT_EXECUTED' if unclaimed else 'SEALED'
            stop(admin, state, result)
            duration = time.monotonic()-t0
            current = totals(lab)
            require_bound(lab, role, permission, False)
            check(duration <= 5 and current[:3] == before[:3]
                  and current[3:] == tuple(n+1 for n in before[3:]), '停止后不一致或查证超时')
            print('PASS crash', phase, state['state'], result, 'lookup+stop ms', round(duration*1000, 2))
    with start(lab, jar, FRESH) as (_, admin):
        before = totals(lab)
        review = preview(admin, path)
        envelope = register(admin, review)
        request(admin, *execution(path, review, envelope), discard=True)
    with start(lab, jar, FRESH) as (_, admin):
        t0 = time.monotonic()
        receipt = lookup(admin, envelope['receipt'])
        duration = time.monotonic()-t0
        require_bound(lab, role, permission, True)
        after = totals(lab)
        check(duration <= 5 and receipt['result'] == 'CHANGED' and after[3] == after[4]
              and all(after[i]-before[i] == 1 for i in (0, 1, 3, 4)), '丢回执后记录不符')
        complete(admin, path, 'NONE', False)
        require_bound(lab, role, permission, False)
        check(lookup(admin, receipt) == receipt, '后续解绑污染原终态')
        print('PASS commit-discard-restart CHANGED, audit/confirmation/R/T +1, still CHANGED after unbind, '
              'lookup ms', round(duration*1000, 2))


def lock_fault(lab, admin, args, deadlock):
    """独占库内只持有行锁，读取引擎为运行账号实际统计的等待超时或死锁次数。"""
    def errors():
        return int(lab.query("SELECT COALESCE(SUM(SUM_ERROR_RAISED),0) "
                             "FROM performance_schema.events_errors_summary_by_account_by_error "
                             f"WHERE USER='runtime' AND ERROR_NUMBER={number}"))

    number = 1213 if deadlock else 1205
    before = errors()
    # T3 已锁 R 再等 Permission。仅死锁组让观测事务也等待本次 R，两组均不修改业务数据。
    blocker = "START TRANSACTION; "
    if deadlock:
        # 单靠共享页上的多行读锁不能保证观测事务有足够权重。仅在另一独占样本库写入
        # 可回滚的测试行，实际牺牲方仍须由 runtime 的 1213 计数和办理终态证明。
        lab.query("CREATE TABLE test_contention (id BIGINT PRIMARY KEY) ENGINE=InnoDB", DB)
        blocker += (f"INSERT INTO {DB}.test_contention (id) WITH RECURSIVE seq(n) AS "
                    "(SELECT 1 UNION ALL SELECT n+1 FROM seq WHERE n<100) SELECT n FROM seq; ")
    blocker += "SELECT id FROM permission_write_lock WHERE id=1 FOR UPDATE; "
    if deadlock:
        blocker += "DO SLEEP(3); SELECT row_seq FROM reference_grant_operation WHERE active=1 FOR UPDATE; "
    else:
        blocker += "DO SLEEP(7); "
    with ThreadPoolExecutor(2) as pool:
        holder = pool.submit(lab.sql, blocker + "ROLLBACK", FRESH)
        wait_for(lab, "SELECT COUNT(*) FROM performance_schema.threads "
                      "WHERE PROCESSLIST_USER='root' AND PROCESSLIST_STATE='User sleep'")
        response = pool.submit(request, admin, *args, expect=503)
        wait_for(lab, "SELECT COUNT(*) FROM performance_schema.data_lock_waits w "
                      "JOIN performance_schema.data_locks l ON l.ENGINE_LOCK_ID=w.REQUESTING_ENGINE_LOCK_ID "
                      "WHERE l.OBJECT_NAME='permission_write_lock'")
        result = holder.result(timeout=15)
        check('ERROR 1213' not in result.stderr, '观测事务被选为死锁牺牲方，未证实应用回滚')
        success(result, '观测事务取得行锁并回滚')
        code = response.result(timeout=15)
    if deadlock:
        check(lab.query("SELECT COUNT(*) FROM test_contention", DB) == '0', '观测事务未回滚')
        lab.query("DROP TABLE test_contention", DB)
    check(errors() == before + 1 and code == 'PERMISSION_STORAGE_FAILURE', '主库冲突与存储故障不匹配')
    print('runtime MySQL error', number, 'delta 1, HTTP 503', code)


def pool_fault(lab, admin, args):
    """授权与另一位正常登录客户端各占一条连接。仅暂停本库插入，不读取登录内容。"""
    lab.query("CREATE TRIGGER pause_grant BEFORE INSERT ON reference_grant_confirmation "
              "FOR EACH ROW DO SLEEP(5)", FRESH)
    # 登录检查本身也会独立借连接。先在首次记账处暂停，避免误测成登录先借不到连接。
    lab.query("CREATE TRIGGER pause_login BEFORE INSERT ON auth_login_attempt "
              "FOR EACH ROW DO SLEEP(8)", FRESH)
    with ThreadPoolExecutor(2) as pool:
        response = pool.submit(request, admin, *args, expect=503)
        wait_for(lab, RUNTIME_PAUSED)
        login = pool.submit(Browser, admin.web, LOGIN, lab.s['first'])
        wait_for(lab, RUNTIME_PAUSED, '2')
        check(connections(lab) == (2, 2, 2), '未观察到两条连接均在事务中')
        login.result(timeout=15)
        code = response.result(timeout=15)
    lab.query('DROP TRIGGER pause_login; DROP TRIGGER pause_grant', FRESH)
    check(code == 'PERMISSION_AUTHORITY_FAILURE', '连接不足未按授权依赖故障处理 ' + code)
    print('pool 2/2 active, HTTP 503', code, 'other login completed')


def contention(lab, jar, group):
    """单独取证，不混入耗时样本。限额只作用于本轮新启动的独占 JVM 及其连接。"""
    lab.assert_lab()
    settings = {'SPRING_DATASOURCE_HIKARI_MAXIMUMPOOLSIZE': '2',
                'SPRING_DATASOURCE_HIKARI_CONNECTIONTIMEOUT': '1000',
                'SPRING_DATASOURCE_HIKARI_CONNECTIONINITSQL': 'SET SESSION innodb_lock_wait_timeout=4'}
    with patch.dict(os.environ, settings), start(lab, jar, FRESH) as (_, admin):
        role = admin.role('contention-sample', [])
        permission = admin.catalog()['user:read']['id']
        path = f'{ROLES}/{role}/permissions/{permission}'
        check(connections(lab) == (2, 0, 0), '受限连接池未生效')
        for phase in (('timeout', 'deadlock') if group == 'locks' else ('pool',)):
            before = totals(lab)
            review = preview(admin, path)
            envelope = register(admin, review)
            args = execution(path, review, envelope)
            if phase == 'pool':
                pool_fault(lab, admin, args)
            else:
                lock_fault(lab, admin, args, phase == 'deadlock')
            receipt = lookup(admin, envelope['receipt'])
            check(receipt['result'] == 'ROLLED_BACK' and receipt['claimedAt'] and receipt['state'] == 'CLOSED',
                  '事务冲突未按真实回滚关闭')
            check(totals(lab) == (*before[:3], before[3]+1, before[4]+1), '故障后审计、确认或终态错误')
            require_bound(lab, role, permission, False)
            check(connections(lab) == (2, 0, 0), '故障后未释放连接或事务')
            print('PASS', phase, 'ROLLED_BACK, R/T +1, unchanged, pool 2 idle')
        # 只在查实上一笔终态后，重新发起一笔新办理，不续用原申请。
        complete(admin, path, 'NOTICE')
        require_bound(lab, role, permission, True)
        print('PASS new grant after', group, 'recovery')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('delivery', 'jar', 'tool'):
        parser.add_argument(name, type=lambda p: Path(p).resolve(strict=True))
    parser.add_argument('--contention', choices=('locks', 'pool'), help='独立核实锁冲突或连接不足与恢复')
    args = parser.parse_args()
    os.umask(0o077)
    for source in (args.jar, args.tool, args.delivery / 'manifest.txt', Path(__file__)):
        print(source.name, 'sha256', hashlib.sha256(source.read_bytes()).hexdigest())
    with tempfile.TemporaryDirectory(prefix='wp05-transaction-') as work:
        lab = Lab(work)
        try:
            lab.start_lab('+08:00')
            lab.assert_lab()
            lab.s['first_id'] = 12344
            lab.save()
            lab.provision(args.delivery)
            deploy(lab, args)
            if args.contention:
                contention(lab, args.jar, args.contention)
            else:
                scenario(lab, args.jar)
            check(connections(lab) == (0, 0, 0), '未归还全部连接')
        finally:
            if lab.s.get('container'):
                lab.assert_lab()
                success(run(['docker', 'stop', lab.s['container']]), '回收专属实例')
                print('MySQL removed')


if __name__ == '__main__':
    main()
