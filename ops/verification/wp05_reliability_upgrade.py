"""WP05R 和 UX-R3 新装、逐跳升级及保留活动登记的实库验证。只操作本批临时 MySQL。"""
import argparse
from contextlib import contextmanager
from io import BytesIO
import os
from pathlib import Path
import re
import tempfile
from zipfile import ZipFile

import wp01_upgrade as wp01
import wp05_auth
import ux_r3_upgrade as labels
from bootstrap_tool import options, payload
from t04_mysql import APP, CURRENT_REFERENCE, DB, DDL, INIT, LOGIN, RUNTIME, WP05R_BASE, WP05R_DDL, check, run, success
from t04_r02 import ROLES, start
from t04_r03_sql import audit_schema, grant_operation, initialize
from wp01_upgrade import snapshot
from wp05_reliability_client import GrantBrowser
from wp05_upgrade_state import Matrix, TABLES, UPGRADE, digest

OP = 'reference_grant_operation'
ADD = APP / 'sql/upgrade/WP05R__upgrade_grant_operation.sql'
REVIEW = ADD.with_name('WP05R__review_grant_operation.sql')
PREVIOUS = WP05R_BASE / '.local/ux-r2-20261218/backend21'


def approved(folder, expected):
    """验证本次使用的历史文件属于批准的清单批次。"""
    index = folder / 'inventory.sha256'
    check(digest(index.read_bytes()) == expected, '历史清单不匹配')
    rows = {name: sha for sha, name in (line.split(maxsplit=1) for line in index.read_text().splitlines())}

    def verify(name):
        path = folder / name
        check(digest(path.read_bytes()) == rows[name], '历史原件不匹配 ' + name)
        return path

    return verify


def library_contents(data):
    """逐条比对内容，仅排除 ZIP 打包元数据和 Maven 写入 pom.properties 的构建日期注释。"""
    with ZipFile(BytesIO(data)) as jar:
        result = {}
        for entry in jar.infolist():
            if entry.is_dir():
                continue
            name, content = entry.filename, jar.read(entry)
            check(name not in result, '平台归档存在重复条目')
            if re.fullmatch(r'META-INF/maven/com\.platform/[^/]+/pom\.properties', name):
                content = re.sub(rb'(?m)^#[A-Z][a-z]{2} [A-Z][a-z]{2} \d{2} \d{2}:\d{2}:\d{2} [A-Z]+ \d{4}$',
                                 b'#build-date', content, count=1)
            result[name] = digest(content)
        return result


def packaged(folder):
    with ZipFile(folder / 'server.jar') as jar:
        libs = [p for p in jar.namelist() if p.startswith('BOOT-INF/lib/') and p.endswith('.jar')]
        contents = {Path(p).name: jar.read(p) for p in libs}
        check(len(contents) == len(libs), '应用包存在重复依赖')
        return contents


def candidate(new, repository, delivery):
    """核对消费实包、对应仓库和旧版。限定仅 Permission 两件可改变内容，五份 SQL 不变。"""
    origin, current = packaged(PREVIOUS), packaged(new)
    check(origin.keys() == current.keys(), '本轮依赖集合变化')
    changed = {'capability-permission-api', 'capability-permission-starter'}
    verified = set()
    for name, data in current.items():
        if not name.endswith('-0.2.0-SNAPSHOT.jar'):
            check(origin[name] == data, '本轮外部依赖变化 ' + name)
            continue
        module = name.removesuffix('-0.2.0-SNAPSHOT.jar')
        artifact = repository / 'com/platform' / module / '0.2.0-SNAPSHOT' / name
        check(artifact.read_bytes() == data, '服务包与本批仓库不同 ' + name)
        check((library_contents(origin[name]) != library_contents(data)) == (module in changed),
              '平台变动范围不符 ' + name)
        verified.add(module)
    check(len(verified) == 20 and changed <= verified, '本轮平台件数或模块不符')
    for output, data in Matrix.delivery_scripts(delivery):
        parent, file = output.split('/')
        module = parent.split('-', 1)[1]
        with ZipFile(BytesIO(current[f'capability-{module}-starter-0.2.0-SNAPSHOT.jar'])) as jar:
            check(jar.read(f'db/platform/{module}/{file}') == data, '服务包内平台 V1 不符 ' + module)
    print('UXR3', *(digest((new / file).read_bytes()) for file in ('server.jar', 'tool.jar')),
          '20 matched repository; 18 unchanged archives; 2 Permission changes; 5 identical V1')


def inputs(archive, old, new, repository):
    """封存旧发行物分别匹配原仓库。旧 V001、V002 和逐跳升级脚本以原件校验。"""
    from wp05_manual import verify
    index = WP05R_BASE / 'docs/evidence/ux-r2/manual.sha256'
    check(digest(index.read_bytes()) == 'b3a67975d627b9ede79349d1fbc8c3e9a4d2f45306aa3f01e303819562ccae99'
          and index.read_bytes() == (APP / index.relative_to(WP05R_BASE)).read_bytes(), '对照清单不符')
    verify(WP05R_BASE.parent, index)
    verify(WP05R_BASE, PREVIOUS / 'inputs.sha256')
    stage1 = approved(archive / 'stage1-20261217-001',
                      'c654a0570549423ee19a8651c7361bdf4d01bda6f7d9a0461ced76bb7e82526b')
    stage4 = approved(archive / 'stage4-20261217-001',
                      'cdcbd2cbb0e93e428e85724f0919dd4ff976315b3c729c8eea88ea2f76f08e7e')
    for path in (wp01.UPGRADE, wp01.REVIEW):
        check(path.read_bytes() == stage1('upgrade/wp01-r01/sql/upgrade/' + path.name).read_bytes(), '第一跳错批')
    early = stage1('upgrade/old/server/target/reference-server-0.1.0-SNAPSHOT.jar')
    dual = stage1('upgrade/verify21/server/target/' + early.name)
    delivery = stage4('jdk21/baseline/checksums.sha256').parent
    for name, data in Matrix.delivery_scripts(delivery):
        check(stage4('jdk21/baseline/' + name).read_bytes() == data, '平台 V1 错批')
    prior = stage4('sql/initialization/' + DDL.name)
    check(DDL.read_bytes().startswith(prior.read_bytes()) and
          INIT.read_bytes() == stage4('sql/initialization/' + INIT.name).read_bytes(), '原七表或 V002 变更')
    for path, expected in ((WP05R_DDL, 'f3e2b137d29cce4212e5a7cde460b48497e078a0cc01cee69d363d9c95c2c1a9'),
                           (ADD, '0351c09dc9fc82d9b250ad87b96a8c928de8b846486f7ed59cd7c5cdb2778a63'),
                           (REVIEW, '285cb4fdb988db17d02cb2ce3444332df840fab7351b450d4e622833e7d2396f')):
        check(digest(path.read_bytes()) == expected, 'WP05R 原件变更 ' + path.name)
    check(WP05R_DDL.read_text().split('CREATE TABLE ' + OP)[1].strip() in ADD.read_text(), 'WP05R 增量与新装不符')
    for version, folder, root, sha in [
            ('PRE', old, archive / 'stage2-20261217-002',
             '5c4f2582ac33084d75d8133d88030b04ed0884558287a1cb9c4ca093aa08a724'),
            ('WP05R', PREVIOUS, archive / 'reliability-stage2-20261217-001',
             'ceb774bfd2d1a63d0fa6132b23737026fe2410a2dd2bd68af54bc20189f9f63f')]:
        stage2 = approved(root, sha)
        expected = {p.name: digest(stage2(p.relative_to(root).as_posix()).read_bytes())
                    for p in (root / 'jdk21/repository/com/platform').rglob('*.jar')}
        actual = {name: digest(data) for name, data in packaged(folder).items() if name.endswith('-0.2.0-SNAPSHOT.jar')}
        check(len(actual) == 20 and all(expected.get(key) == value for key, value in actual.items()), 'L2 平台错批')
        print(version, *(digest((folder / file).read_bytes()) for file in ('server.jar', 'tool.jar')),
              '20 matched JDK21 platform dependencies')
    candidate(new, repository, delivery)
    for path in (early, dual, wp01.UPGRADE, UPGRADE, prior, WP05R_DDL, DDL, INIT, ADD, REVIEW, labels.ADD, labels.REVIEW):
        print(path.name, digest(path.read_bytes()))
    return delivery, early, dual, prior


@contextmanager
def isolated():
    """各条路径分别从一次性空实例开始。即使失败也只回收经标签确认的本批实例。"""
    with tempfile.TemporaryDirectory(prefix='wp05r-upgrade-') as directory:
        lab = Matrix(directory)
        try:
            lab.start_lab('+08:00')
            lab.register()
            yield lab
        finally:
            if lab.s.get('container'):
                lab.assert_lab()
                success(run(['docker', 'stop', lab.s['container']]), '回收隔离实例')
                print('WP05R isolated instance stopped')


def install(lab, folder, delivery, ddl):
    """原版与本次新装各自使用配套开户工具。原七表升级前不允许预授登记权限。"""
    lab.provision(delivery, ddl=ddl)
    lab.query("ALTER USER 'bootstrap'@'%' REQUIRE SSL")
    args = [lab.java, '-jar', folder / 'tool.jar'] + options(lab, folder / 'server.jar', DB)
    result = run(args + ['--keys', 'check', '--key-dir', lab.work / 'keys'],
                 cwd=lab.work, data=payload(lab), timeout=120)
    check(all(lab.s[k] not in result.stdout + result.stderr for k in ('bootstrap', 'first')), '工具输出包含凭据')
    success(result, '匹配的 Java 工具开户')
    initialize(lab, DB)
    audit_schema(lab, DB, legacy=ddl not in (DDL, WP05R_DDL), wp05r=ddl == WP05R_DDL)
    for role in ('bootstrap', 'deploy'):
        lab.query(f"ALTER USER '{role}'@'%' ACCOUNT LOCK")
        check('3118' in lab.sql('SELECT 1', DB, role).stderr, '未锁定专用账户')


def contract(lab, db):
    """比较全部 DDL 和授权。排除自增下一值、独立库名及同一授权列顺序，逐列再查字符集。"""
    names = sorted(set(RUNTIME) | set(CURRENT_REFERENCE))
    check(sorted(lab.query('SHOW TABLES', db).splitlines()) == names, '表清单不符')
    rows = lab.query(';\n'.join('SHOW CREATE TABLE ' + name for name in names), db)
    ddl = re.sub(r' AUTO_INCREMENT=\d+', '', rows)
    # 8.4 的 mysqldump 恢复时会把继承的 utf8mb4_0900_bin 展开为显式字符集。仅消除该冗余字样。
    ddl = ddl.replace(' CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_bin', ' COLLATE utf8mb4_0900_bin')
    ddl += '\n' + lab.query("""SELECT table_name,column_name,character_set_name,collation_name
        FROM information_schema.columns WHERE table_schema=DATABASE() ORDER BY table_name,ordinal_position""", db)
    grants = '\n'.join(lab.grants(db)).replace(chr(96) + db + chr(96) + '.', 'db.')
    grants = re.sub(r'\(([^()]+)\)', lambda match: '(' + ','.join(sorted(
        name.strip() for name in match.group(1).split(','))) + ')', grants)
    return ddl, grants


def fingerprints(pair):
    return [digest(item.encode()) for item in pair]


def request(lab, db, **values):
    return lab.request(db, runtime_user='runtime', runtime_host='%', **values).replace('@wp05_', '@wp05r_')


def reject(lab, db, sql, reason):
    result = lab.sql(sql, db)
    check(result.returncode != 0 and 'WP05R_' + reason in result.stderr, '未拦截 ' + reason)


def review(lab, db, *, wp05r=False):
    """仅接受直接授权且首用前表为空的标准样本，另有完整 SHOW GRANTS 和建表基线对照。"""
    if not wp05r:
        labels.review(lab, db)
        return contract(lab, db)
    result = lab.sql(request(lab, db) + REVIEW.read_text(), db)
    check(result.returncode == 0 and result.stdout.strip().endswith('WP05R_EMPTY_CHECKED'), '运行授权或表结构不符')
    return contract(lab, db)


def migrate(lab, db, expected):
    lab.assert_lab()
    before = snapshot(lab, db, TABLES)
    grants = lab.grants(db)
    position = lab.position()
    script = request(lab, db) + ADD.read_text()
    receipt = success(lab.sql(script, db), 'WP05R 一次增量').split('\t')
    fields = lab.approval(db)
    check(receipt == [fields[k] for k in ('batch', 'approval', 'executor', 'disposition', 'actor',
                                         'database_actor', 'instance', 'schema')] + ['WP05R_TABLE_CREATED'],
          '建表回执不一致')
    check(lab.grants(db) == grants and lab.position() != position, '授权提前或没有 DDL 提交依据')
    reject(lab, db, request(lab, db) + REVIEW.read_text(), 'privileges')
    grant_operation(lab, db, wp05r=True)
    current = review(lab, db, wp05r=True)
    previous, latest = expected
    for kind, actual, wanted in zip(('DDL', '授权'), current, previous):
        if actual != wanted:
            for line in sorted(set(actual.splitlines()) ^ set(wanted.splitlines())):
                print(kind, '差异', line.split('\t')[0] if kind == 'DDL' else '运行授权', digest(line.encode()))
            raise RuntimeError('27 表' + kind + '与新装不一致')
    end = lab.position()
    reject(lab, db, script, 'not_standard')
    check(lab.position() == end and snapshot(lab, db, TABLES) == before and
          [item for item in lab.grants(db) if OP not in item] == grants, '原数据、授权变化或重复升级副作用')
    print('WP05R', db, *position, '->', *end, '26 preserved', digest(before), '27 table DDL and grants',
          *fingerprints(current))
    labels.migrate(lab, db, 0)
    check(review(lab, db) == latest, '追加登记列后与新装定义或列授权不一致')


def live(lab, folder, db, *, paired=False, wp05r=False):
    """实际服务验证登记、受理、提交、本人查证及反向收回。旧调用不重放。"""
    with start(lab, folder / 'server.jar', db) as (web, _):
        admin = GrantBrowser(web, LOGIN, lab.s['first'])
        catalog = admin.catalog()
        check(len(catalog) == 28, '新包授权集合异常')
        key = catalog['product:read']['id']
        rid = admin.role('upgrade-proof', [key])
        check(admin.call('DELETE', f'{ROLES}/{rid}/permissions/{key}'), '反向收回失败')
        check(lab.query(f"""SELECT COUNT(*),COUNT(claimed_at),COUNT(closed_at),COUNT(active),
                  SUM(IF(result='CHANGED',1,0)) FROM {OP}""", db) == '4\t2\t2\t0\t2', '终态与登记不一致')
        if wp05r:
            reject(lab, db, request(lab, db) + REVIEW.read_text(), 'in_use')
        else:
            labels.reject(lab, db, labels.inspection(lab, db), 'ledger')
            labels.history(admin, catalog['product:read']['name'])
        if paired:
            wp05_auth.upgraded(lab, web, admin, db)
    print('WP05R', db, 'real JAR grant/withdraw 2xCHANGED, receipts checked, empty-only gate closed')


def invalid(lab, db):
    """在已经断言实办完成的本批临时库执行，验证运行身份不能篡改结果、参数、时间或复用活动键。"""
    lab.assert_lab()
    for sql, code in [
        (f'DELETE FROM {OP} WHERE 0', '1142'),
        (f'UPDATE {OP} SET result=NULL WHERE 0', '1143'),
        (f'UPDATE {OP} SET parameter_hash=NULL WHERE 0', '1143'),
        (f'UPDATE {OP} SET closed_at=CURRENT_TIMESTAMP(6) WHERE slot="T"', '3819'),
        (f'UPDATE {OP} SET claimed_at=expires_at WHERE slot="R"', '3819'),
    ]:
        result = lab.sql(sql, db, 'runtime')
        check(result.returncode and code in result.stderr, '未拒绝运行越界 ' + code)
    insert = f"""INSERT INTO {OP} (operation_id,slot,scope_id,family,key1,key2,actor_id,registration_key,protocol,
              action,expected,confirmation_type,parameter_hash,confirmation_hash,predecessor)
              VALUES (RANDOM_BYTES(16),'R',0,'ROLE_STATUS',987654,0,71,RANDOM_BYTES(16),'grant-v1',
              'DISABLE_ROLE',0,'NONE',RANDOM_BYTES(32),NULL,UNHEX(REPEAT('0',32)))"""
    before = snapshot(lab, db, [OP])
    cases = [
        (insert.replace('DISABLE_ROLE', 'ENABLE_ROLE'), '3819', 'ck_grant_direction'),
        (insert + ';' + insert.replace("REPEAT('0',32)", "REPEAT('1',32)"), '1062', 'uk_grant_active'),
        (insert + ';' + f"UPDATE {OP} SET closed_at=CURRENT_TIMESTAMP(6) WHERE active=1;" + insert,
         '1062', 'uk_grant_predecessor'),
    ]
    for sql, code, name in cases:
        result = lab.sql('START TRANSACTION;' + sql, db, 'runtime')
        check(result.returncode and code in result.stderr and name in result.stderr, '预期拒绝 ' + name)
    check(before == snapshot(lab, db, [OP]), '拒绝后登记或终态变化')
    print('WP05R 8 SQL rejects: 3 privileges, 3 CHECK, 2 unique; ledger unchanged')


def direct(lab, db, old, new, expected):
    """在已交付 WP05 实办样本上额外验证审批、部分升级、备份恢复和权限异常。"""
    with start(lab, old / 'server.jar', db) as (_, admin):
        admin.role('prior-proof', [admin.catalog()['product:read']['id']])
    backup = snapshot(lab, db)
    rows = snapshot(lab, db, TABLES)
    start_at = lab.position()
    for reason, values in [('target_or_session', {'instance': 'wrong'}),
                           ('approval', {'approval': None}), ('open_work', {'unresolved': '1'})]:
        reject(lab, db, request(lab, db, **values) + ADD.read_text(), reason)
    check(start_at == lab.position() and rows == snapshot(lab, db, TABLES), '预检失败有持久变化')
    partial = lab.restore('wp05partial', backup, runtime=True)
    lab.query(f'CREATE TABLE {OP} (id INT)', partial)
    reject(lab, partial, request(lab, partial) + ADD.read_text(), 'not_standard')
    reject(lab, partial, request(lab, partial) + REVIEW.read_text(), 'table')
    restored = lab.restore('wp05restored', backup, runtime=True)
    check(rows == snapshot(lab, restored, TABLES), '备份试恢复失败')
    migrate(lab, db, expected)
    # 只在隔离的恢复副本使用与备份一致的旧服务，不对已开启业务的原实例降版。
    with start(lab, old / 'server.jar', restored) as (_, admin):
        check(len(admin.catalog()) == 28, '恢复实例旧包启动异常')
    check(rows != snapshot(lab, restored, TABLES), '首次登录已有写入，不能再允许自动恢复')
    live(lab, new, db)
    invalid(lab, db)
    print('WP05R PRE: approval, target, open work, partial DDL denied; offline backup restore matched; '
          'old service login written only to isolated restore, no downgrade')


def historical(lab, delivery, early, dual, old, new, expected):
    """由 T05 实际制品、原两跳 SQL 和相应旧版服务建立真实存量，覆盖策略继承四组合。"""
    wp01.install_t05(lab, delivery, early)
    data = wp01.employees(lab, early)
    wp01.upgrade(lab, data[0])
    wp01.verify_application(lab, dual, *data)
    reject(lab, DB, request(lab, DB) + ADD.read_text(), 'catalog')
    backup = snapshot(lab, DB)
    # 先从原库恢复三份客户组合。最后才升级 1/0 原库，使实际升级链不断开，也不向旧副本补授新表权限。
    for flags in ('00', '01', '11', '10'):
        db = DB
        if flags != '10':
            db = lab.restore('wp05flags' + flags, backup, runtime=True)
            lab.query(f"""UPDATE reference_permission_policy SET delegable={flags[0]},additional_sensitive={flags[1]}
                         WHERE permission_code='user:read'""", db)
        lab.migrate(db, flags)
        with start(lab, old / 'server.jar', db) as (_, admin):
            check(len(admin.catalog()) == 28, '原 WP05 升级后旧包实查异常')
        migrate(lab, db, expected)
        check(lab.query("""SELECT CONCAT(delegable,additional_sensitive) FROM reference_permission_policy
                         WHERE permission_code IN ('user:read','user:directory:read')""", db).splitlines()
              == [flags, flags], '继承策略变化')
        live(lab, new, db, paired=flags == '10')
    print('WP05R T05 -> WP01 -> WP05 -> WP05R, four inheritance fixtures and real HTTP checks passed')


def fresh(lab, folder, delivery, *, wp05r=False):
    """原版与本批分别建立新装基线，均拒绝缺列、额外授权、整表读取和不完整索引。"""
    install(lab, folder, delivery, WP05R_DDL if wp05r else DDL)
    expected = review(lab, DB, wp05r=wp05r)
    version = 'WP05R' if wp05r else 'UXR3'
    print(version, 'FRESH reference DDL and grants', *fingerprints(expected))
    inspect = request(lab, DB) + REVIEW.read_text() if wp05r else labels.inspection(lab, DB)
    deny = reject if wp05r else labels.reject
    check(any(row.startswith('GRANT LOCK TABLES ON ') for row in lab.grants(DB)), '缺少专库锁定权限')
    lab.query(f'REVOKE SELECT (expires_at) ON {DB}.{OP} FROM runtime')
    deny(lab, DB, inspect, 'privileges')
    lab.query(f'GRANT SELECT (expires_at,reason) ON {DB}.{OP} TO runtime')
    deny(lab, DB, inspect, 'privileges')
    lab.query(f'REVOKE SELECT (reason) ON {DB}.{OP} FROM runtime')
    lab.query(f'GRANT SELECT ON {DB}.{OP} TO runtime')
    deny(lab, DB, inspect, 'privileges')
    lab.query(f'REVOKE SELECT ON {DB}.{OP} FROM runtime')
    grant_operation(lab, DB, wp05r=wp05r)
    check(review(lab, DB, wp05r=wp05r) == expected, '恢复列读取授权失败')
    lab.query(f'GRANT DELETE ON {DB}.{OP} TO runtime')
    deny(lab, DB, inspect, 'privileges')
    lab.query(f'REVOKE DELETE ON {DB}.{OP} FROM runtime')
    if not wp05r:
        labels.invalid(lab, DB)
    check(review(lab, DB, wp05r=wp05r) == expected, '恢复最小授权失败')
    live(lab, folder, DB, wp05r=wp05r)
    lab.query(f'ALTER TABLE {OP} DROP INDEX idx_grant_expiry', DB)
    deny(lab, DB, inspect, 'indexes')
    print(version, '21/18/2' if wp05r else '25/22/2', 'missing, extra, table privileges and missing index denied')
    return expected


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path, help='本地受限 WP05 归档根目录')
    parser.add_argument('previous', type=Path, help='专项第三阶段入口的 server.jar 与 tool.jar 目录')
    parser.add_argument('candidate', type=Path, help='本次候选 server.jar 与 tool.jar 目录')
    parser.add_argument('--repository', type=Path, required=True, help='本批 JDK 21 平台制品仓库')
    args = parser.parse_args()
    os.umask(0o077)
    os.environ['TZ'] = 'Asia/Shanghai'
    old, new = args.previous.resolve(), args.candidate.resolve()
    delivery, early, dual, prior = inputs(args.archive.resolve(), old, new, args.repository.resolve())
    with isolated() as lab:
        latest = fresh(lab, new, delivery)
    with isolated() as lab:
        previous = fresh(lab, PREVIOUS, delivery, wp05r=True)
    expected = previous, latest
    with isolated() as lab:
        install(lab, PREVIOUS, delivery, WP05R_DDL)
        labels.populated(lab, PREVIOUS, new, contract, expected)
    with isolated() as lab:
        install(lab, old, delivery, prior)
        direct(lab, DB, old, new, expected)
    with isolated() as lab:
        historical(lab, delivery, early, dual, old, new, expected)
    print('UXR3 PASS fresh, deployed WP05R with pending and claimed, WP05 and historical chain')


if __name__ == '__main__':
    main()
