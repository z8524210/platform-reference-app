"""独立验证 TIME-01。每次新建一个私有 MySQL 容器，仅允许预定部署组合。"""
import argparse
from datetime import datetime, timedelta
import os
from pathlib import Path
import tempfile

from bootstrap_tool import batch, probe
from t04_mysql import Lab, check, run, success
from t04_r02 import FRESH, business, start
from t04_r03_sql import audit_schema, initialize


def comments(lab):
    """全部 10 个时间列应直接包含部署时间语义，保持微秒、非空和无默认值。"""
    check(lab.query("""SELECT COUNT(*) FROM information_schema.columns WHERE table_schema=DATABASE()
        AND table_name LIKE 'reference_%' AND column_type='datetime(6)' AND is_nullable='NO'
        AND column_default IS NULL AND column_comment LIKE '%遵循数据库部署时间约定'""", FRESH) == '10',
        '10 列时间注释不完整')
    print('V001 10 列时间注释、精度、非空和默认值检查通过')


def grant_times(lab, jar, query, before):
    """仅用于修正版。按独立业务回执核对本次真实主库写入时刻，保留时间专项其余断言。"""
    from t04_r02 import ROLES, profile_policy_roundtrip
    from wp05_reliability_http import complete

    with start(lab, jar, FRESH) as (_, admin):
        permission = admin.catalog()['user:read']['id']
        profile_policy_roundtrip(lab, FRESH, admin, permission, True)
        path = f"{ROLES}/{admin.role('clock-check', [])}/permissions/{permission}"
        receipts = (complete(admin, path, 'NOTICE'), complete(admin, path, 'NONE', False))
    rows = query("""SELECT r.created_at,r.expires_at,r.claimed_at,r.closed_at,t.created_at
        FROM reference_grant_operation r JOIN reference_grant_operation t ON t.operation_id=r.operation_id
        WHERE r.slot='R' AND t.slot='T' AND r.active IS NULL AND t.result='CHANGED'
        ORDER BY r.row_seq""").splitlines()
    until = datetime.fromisoformat(query('SELECT CURRENT_TIMESTAMP(6)'))
    for receipt, row in zip(receipts, rows, strict=True):
        created, expires, claimed, closed, terminal = map(datetime.fromisoformat, row.split('\t'))
        check(before <= created <= claimed <= closed <= terminal <= until and expires - created == timedelta(minutes=5),
              '登记、受理或终态不在本次数据库时间窗口')
        check([datetime.fromisoformat(receipt[k]) for k in ('createdAt', 'expiresAt', 'claimedAt', 'closedAt')]
              == [created, expires, claimed, closed], '回执与数据库部署时间不符')
    print('PASS 授权与解绑各一笔，登记、五分钟到期、受理和关闭与主库逐项一致')


def verify(lab, args):
    zone, offset = args.zone, {'UTC': '+00:00', 'Asia/Shanghai': '+08:00', 'Asia/Tokyo': '+09:00'}[args.zone]
    lab.start_lab(offset)
    lab.assert_lab()
    lab.provision(args.delivery)

    def query(sql):
        return lab.query(sql, FRESH)

    def now():
        return datetime.fromisoformat(query('SELECT CURRENT_TIMESTAMP(6)'))

    def local(label, sql, since):
        raw = query(sql).split('\t')
        until = now()
        check(all(since <= datetime.fromisoformat(value) <= until for value in raw), label + ' 超出写入窗口')
        print(label, *raw)
        return raw

    session, current, utc = query('SELECT @@session.time_zone,CURRENT_TIMESTAMP(6),UTC_TIMESTAMP(6)').split('\t')
    check(session == offset and datetime.fromisoformat(current) - datetime.fromisoformat(utc)
          == timedelta(hours=int(offset[1:3])), '服务端时区与实际偏移不符')
    print('JVM', zone, 'MySQL session', session, 'NOW', current, 'UTC', utc)
    # 上海从环境取得父时区。东京、UTC 另走显式 JVM 参数；子 JVM 均清空环境。
    os.environ['TZ'] = zone
    options = [] if zone == 'Asia/Shanghai' else ['-Duser.timezone=' + zone]
    cli = [lab.java, *options, '-jar', args.tool]
    lab.query("ALTER USER 'bootstrap'@'%' REQUIRE SSL")
    probe(cli, lab.s['port'], FRESH, lab.s['bootstrap'], 'DB_CHECK_OK')
    before = now()
    batch(lab, cli, args.jar, lab.work / 'keys')
    # 回滚首次凭据 INSERT 失败的事务后，自增序号已被消费。以后续实际提交的首账户为准。
    first = int(query('SELECT first_user_id FROM user_bootstrap WHERE id=1'))
    check(first > lab.s['first_id'], '回滚后应核对实际分配的新 ID')
    lab.s['first_id'] = first
    actor = lab.s['actor']
    print('首次开户实际 ID', first, '审计主体', actor)
    local('账户创建/更新、凭据创建/更新、门闩', f"""SELECT a.create_time,a.update_time,c.create_time,c.update_time,b.closed_at
        FROM user_account a JOIN user_credential c ON c.user_id=a.id JOIN user_bootstrap b ON b.first_user_id=a.id
        WHERE a.id={first} AND b.closed_by={actor} AND a.create_by={actor} AND a.update_by={actor}
        AND c.create_by={actor} AND c.update_by={actor}""", before - timedelta(seconds=2))

    before = now()
    receipt = initialize(lab, FRESH)
    repeat = lab.initialize(FRESH)
    check(repeat.returncode == 1 and '1062' in repeat.stderr and 'COMMITTED' not in repeat.stdout, 'V002 重复拒绝')
    values = local('V002 角色创建/更新', 'SELECT create_time,update_time FROM permission_role', before)
    check(values == [receipt[-2]] * 2, 'V002 回执与原始时间一致')
    local('V002 策略创建/更新', 'SELECT MIN(create_time),MAX(update_time) FROM reference_permission_policy', before)
    audit_schema(lab, FRESH)
    comments(lab)
    for role in ('bootstrap', 'deploy'):
        lab.query(f"ALTER USER '{role}'@'%' ACCOUNT LOCK")
        check('3118' in lab.sql('SELECT 1', FRESH, role).stderr, '部署账号须已锁定')
    (lab.work / 'deployment/approval.properties').unlink()

    with start(lab, args.jar, FRESH) as (web, admin):
        actual = query("""SELECT DISTINCT v.variable_value FROM performance_schema.variables_by_thread v
            JOIN performance_schema.threads t ON t.thread_id=v.thread_id
            WHERE v.variable_name='time_zone' AND t.processlist_user='runtime'""")
        check(actual == offset, '运行池实际会话时区不符')
        stamp = web.expirations[admin.token]
        created, session_end, refresh_end = map(int, query("""SELECT s.created_at,s.expires_at,r.expires_at
            FROM auth_session s JOIN auth_refresh_token r ON r.session_id=s.id""").split('\t'))
        check(stamp.utcoffset() == timedelta(0) and stamp.timestamp() == created + 1200
              and session_end - created == 30 * 86400 and refresh_end - created == 7 * 86400, '绝对时间往返')
        print('Hikari session', actual, 'Auth 创建秒', created, 'Access 到期', stamp.isoformat(), '刷新 7 天，会话 30 天')

    before = now()
    if getattr(args, 'grant_v1', False):
        grant_times(lab, args.jar, query, before)
    else:
        business(lab, args.jar)
    local('Permission 流水首尾', 'SELECT MIN(create_time),MAX(create_time) FROM permission_audit', before)
    local('授权确认首尾', 'SELECT MIN(confirmed_at),MAX(confirmed_at) FROM reference_grant_confirmation', before)
    local('策略变更首尾', 'SELECT MIN(changed_at),MAX(changed_at) FROM reference_permission_policy_audit', before)
    check(query("""SELECT COUNT(*) FROM reference_permission_policy p JOIN
        (SELECT permission_code,MAX(changed_at) AS last_time FROM reference_permission_policy_audit
         GROUP BY permission_code) a USING(permission_code) WHERE a.last_time<>p.update_time""") == '0',
        '策略与同事务最后一笔流水时间不一致')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for item in ('delivery', 'jar', 'tool'):
        parser.add_argument(item, type=lambda path: Path(path).resolve(strict=True))
    parser.add_argument('zone', choices=('UTC', 'Asia/Shanghai', 'Asia/Tokyo'))
    parser.add_argument('--grant-v1', action='store_true', help='修正版时钟专项，旧版仍使用原业务组')
    arguments = parser.parse_args()
    os.umask(0o077)
    with tempfile.TemporaryDirectory(prefix='time01-l3-') as directory:
        instance = Lab(directory)
        try:
            verify(instance, arguments)
        finally:
            if instance.s.get('container'):
                instance.assert_lab()
                success(run(['docker', 'stop', instance.s['container']]), '回收本轮独占 MySQL')
                print('本轮独占 MySQL 已回收')
