#!/usr/bin/env python3
"""真实 MySQL 8.4.13 黑盒回归。运行 python3 verify_mysql.py --help 查看构建及隔离选项。"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'src/test/python'))
from fixture_packages import fixture_packages, DEMO_DIR, DEMO_SQL, DEMO_V1

IMAGE = 'mysql:8.4.13'
HISTORY = ("SELECT GROUP_CONCAT(CONCAT(version, ':', type, ':', success) ORDER BY installed_rank) "
           "FROM flyway_{}_history")
USER_HISTORY = '1:SQL:1,2:SQL:1'
SCHEMAS = ('r01empty', 'r01shared', 'r01view', 'r01table', 'r01history', 'r01constraint', 'r01old',
           'r01parallel', 'r01explicit_name', 'r01denied', 'r01userfailed',
           'p01combo', 'p01reference', 'p01auth', 'p01column', 'p01index', 'p01check', 'p01future',
           'p01missing', 'p01notable', 'p01preflight', 'p01failure', 'p01history', 'p01alternate')


def command(args, *, env=None, data=None, cwd=None):
    return subprocess.run(args, cwd=cwd, env=env, input=data or '', capture_output=True,
                          text=True, check=False, timeout=100)


def expect(result, description, *, success=True, contains=()):
    needles = (contains,) if isinstance(contains, str) else contains
    if (result.returncode == 0) != success or any(s not in result.stdout + result.stderr for s in needles):
        # 避免展开 SQL、JDBC 配置或含密码的子进程参数。
        raise RuntimeError(f'{description} 未满足断言，退出码 {result.returncode}，预期文本 {needles}，'
                           f'作业诊断 {getattr(result, "safe_diagnostic", "")}')
    return result.stdout.strip()


class Fixture:
    """所有 SQL 仅通过本进程独享的 Docker 临时容器执行，不接受外部数据库地址。"""

    def __init__(self, work, deliveries, denied):
        self.work = work
        self.packages = deliveries
        self.denied = denied
        self.container_id = None
        self.passwords = {role: secrets.token_hex(24) for role in ('root', 'migrator', 'runtime')}
        self.java = shutil.which('java', path=(str(Path(os.environ['JAVA_HOME']) / 'bin')
                                               if 'JAVA_HOME' in os.environ else None))
        if not self.java:
            raise RuntimeError('需要 JDK 17 或更新版本')
        self.prefix = []
        self.env = {key: value for key, value in os.environ.items()
                    if key in ('LANG', 'LC_ALL', 'TMPDIR', 'JAVA_HOME', 'TZ')}
        self.env.update(HOME=str(work), PATH=str(Path(self.java).parent))

    def isolation(self):
        if not self.denied:
            return
        if platform.system() != 'Darwin':
            raise RuntimeError('--deny-read 需要 macOS sandbox-exec')
        roots = sorted({str(p.expanduser().resolve()) for p in self.denied})
        policy = self.work / 'isolation.sb'
        policy.write_text('(version 1) (allow default) (deny file-read*\n' +
                          '\n'.join('(subpath ' + json.dumps(p, ensure_ascii=False) + ')' for p in roots) + ')\n')
        self.prefix = ['/usr/bin/sandbox-exec', '-f', str(policy)]
        for path in roots:
            if not Path(path).is_dir():
                raise RuntimeError('隔离探针要求实际存在的目录')
            check = command([*self.prefix, '/bin/ls', path], env=self.env)
            if check.returncode == 0 or 'Operation not permitted' not in check.stderr:
                raise RuntimeError('隔离策略未能拒绝读取受限目录')
        print(f'PASS 同一 macOS 沙箱策略实测拒读 {len(roots)} 个已存在的源码/依赖目录', flush=True)

    def start(self):
        self.container_id = expect(command(['docker', 'run', '--rm', '-d', '--name',
                                           'reference-p01-' + secrets.token_hex(8), '--tmpfs', '/var/lib/mysql',
                                           '-p', '127.0.0.1::3306', '-e', 'MYSQL_ROOT_PASSWORD', IMAGE],
                                          env={**os.environ, 'MYSQL_ROOT_PASSWORD': self.passwords['root']}),
                                   '创建独享容器')
        address = expect(command(['docker', 'port', self.container_id, '3306/tcp']), '获取映射端口')
        self.port = int(address.rsplit(':', 1)[1])
        for _ in range(120):
            result = self.sql('SELECT VERSION()')
            if result.returncode == 0:
                if result.stdout.strip() != '8.4.13':
                    raise RuntimeError('MySQL 版本与测试基线不符')
                print('MySQL', result.stdout.strip(), '独享 tmpfs 实例', flush=True)
                return
            time.sleep(1)
        raise RuntimeError('MySQL 启动超时')

    def sql(self, statement, schema=None, role='root'):
        args = ['docker', 'exec', '-i', '-e', 'MYSQL_PWD', self.container_id, 'mysql',
                '--protocol=TCP', '-h127.0.0.1', '-u' + role, '-Ns', '--default-character-set=utf8mb4']
        if schema:
            args.append(schema)
        return command(args, env={**os.environ, 'MYSQL_PWD': self.passwords[role]}, data=statement)

    def scalar(self, schema, sql, expected, name, role='root'):
        actual = expect(self.sql(sql, schema, role), name)
        if actual != expected:
            raise RuntimeError(f'{name}，数据库终态不符（期望 {expected}，实得 {actual}）')

    def job(self, which, schema, *args, target=None, role='migrator'):
        env = self.env.copy()
        if schema:
            env.update(MIGRATION_URL=f'jdbc:mysql://127.0.0.1:{self.port}/{schema}?sslMode=DISABLED&allowPublicKeyRetrieval=true',
                       MIGRATION_SCHEMA=target or schema, MIGRATION_USERNAME=role, MIGRATION_PASSWORD=self.passwords[role])
        if which in ('old-user', 'old-auth', 'auth-v1'):
            # 平台原始入口由其未修改的 Java 源编译。类路径仅含测试启动类和已交付 JAR。
            owner = 'user' if which == 'old-user' else 'auth'
            for key, target_key in [('SCHEMA', 'SCHEMA'), ('URL', 'URL'), ('USERNAME', 'LOGIN'), ('PASSWORD', 'PASSWORD')]:
                env[owner.upper() + '_MIGRATION_' + target_key] = env['MIGRATION_' + key]
            main = {'old-user': 'example.user.UserMigration', 'old-auth': 'example.auth.AuthMigration',
                    'auth-v1': 'example.auth.AuthV1Fixture'}[which]
            cp = os.pathsep.join([str(self.work / 'previous-classes'), str(self.packages['combo'])])
            launch = ['-cp', cp, main, *args]
        elif which == 'previous':
            # 仅用既有测试入口构造历史 V1；Flyway.target(1) 从真正的 User 交付包读取原始 SQL。
            cp = os.pathsep.join([str(self.work / 'previous-classes'), str(self.packages['user'])])
            launch = ['-cp', cp, 'com.platform.reference.migration.PreviousUserVersion']
        else:
            launch = ['-jar', str(self.packages[which]), *args]
        result = command([*self.prefix, self.java, *launch],
                         cwd=self.work, env=env)
        if any(secret in result.stdout + result.stderr for secret in self.passwords.values()):
            raise RuntimeError('部署日志泄露凭据')
        # 通用入口自行清洗底层异常；只引述其不含路径、密码或连接配置的摘要。
        if which in self.packages:
            result.safe_diagnostic = ' / '.join(line for line in result.stderr.splitlines()
                                                if len(line) < 200 and '/' not in line and 'jdbc:' not in line)
        return result

    def prepare(self):
        statements = [f"CREATE USER '{role}'@'%' IDENTIFIED BY '{self.passwords[role]}'" for role in ('migrator', 'runtime')]
        for schema in SCHEMAS:
            grant = schema.replace('_', '\\_')
            statements.extend([f'CREATE DATABASE {schema}', f"GRANT SELECT ON `{grant}`.* TO 'migrator'@'%'"])
            if schema == 'r01denied':
                continue
            for owner in ('user', 'auth', 'demo_business'):
                statements.append(f"GRANT CREATE, INSERT, UPDATE, INDEX ON {schema}.flyway_{owner}_history TO 'migrator'@'%'")
            for table in ('user_account', 'user_credential', 'user_bootstrap', 'auth_session', 'auth_refresh_token',
                          'auth_login_attempt', 'auth_audit', 'demo_business_item'):
                statements.append(f"GRANT CREATE, ALTER, INSERT, REFERENCES ON {schema}.{table} TO 'migrator'@'%'")
        statements += ["SET GLOBAL log_output='TABLE'", 'SET GLOBAL general_log=ON']
        expect(self.sql(';\n'.join(statements)), '建立隔离库与直接精确授权')

    def general(self, predicate):
        return expect(self.sql('SELECT COUNT(*) FROM mysql.general_log WHERE ' + predicate), '审计数据库请求数量')

    def write_count(self):
        return self.general("user_host LIKE 'migrator[%]%' AND command_type='Query' AND "
                            "UPPER(argument) REGEXP '(^|[[:space:]])(CREATE|ALTER|DROP|RENAME|TRUNCATE|INSERT|UPDATE|DELETE|REPLACE)[[:space:]]' "
                            "AND UPPER(LTRIM(argument)) NOT LIKE 'SELECT %' AND UPPER(LTRIM(argument)) NOT LIKE 'SHOW %'")

    def connections(self):
        return self.general("command_type='Connect' AND argument LIKE 'migrator@%'")

    def user(self):
        schema = 'r01empty'
        before = self.connections()
        for op in ('migrate', 'info', 'validate'):
            expect(self.job('application', schema, op), '空清单 ' + op)
        expect(self.job('application', schema, 'user', 'migrate'), '正式包禁止跨清单', success=False)
        self.scalar(schema, 'SHOW TABLES', '', '空清单无表')
        if before != self.connections():
            raise RuntimeError('正式空清单连接了数据库')
        connections_before_info = self.connections()
        before = self.write_count()
        available = expect(self.job('user', schema, 'info'), '空库只读 info')
        if not all(v in available for v in ('当前版本=0', '已执行=[]', '待执行=[1, 2]', 'flyway_user_history')):
            raise RuntimeError('info 未报告待执行资源或历史表')
        # 本次 validate 对空库等待首次迁移的明确结果由下方检查；两种只读操作都不能建表。
        validation = self.job('user', schema, 'validate')
        expect(validation, '空库 validate 报告待执行版本', success=False, contains='待执行版本')
        self.scalar(schema, 'SHOW TABLES', '', '只读操作未隐式创建历史')
        if before != self.write_count():
            raise RuntimeError('空库只读操作出现 DDL/DML')
        if int(self.connections()) <= int(connections_before_info):
            raise RuntimeError('general_log 未捕获真实 JDBC 客户端')
        print('空库 info=0，validate=' + str(validation.returncode) + '，general_log 迁移账号写入增量=0', flush=True)
        expect(self.job('user', schema, 'migrate'), '专项空库初始化', contains='执行脚本数=2')
        if int(self.write_count()) <= int(before):
            raise RuntimeError('general_log 未捕获真实迁移写入')
        self.scalar(schema, HISTORY.format('user'), USER_HISTORY, '真实 SQL 历史完整')
        self.scalar(schema, 'SHOW TABLES', 'flyway_user_history\nuser_account\nuser_bootstrap\nuser_credential', 'User 对象清单')
        self.scalar(schema, "SELECT COUNT(*) FROM information_schema.columns WHERE table_schema=DATABASE() "
                    "AND table_name IN ('user_account','user_credential','user_bootstrap') AND column_comment<>''",
                    '22', 'V2 的列注释')
        expect(self.job('user', schema, 'user', 'migrate'), '旧入口幂等', contains='执行脚本数=0')
        # 配置可用真实 DB 执行 export，直接以 MySQL 总连接审计证明零连接。
        connections = self.connections()
        expect(self.job('user', schema, 'export', '--output', str(self.work / 'after-init')), '已初始化后导出')
        if self.connections() != connections:
            raise RuntimeError('export 与数据库建立了连接')
        writes = self.write_count()
        expect(self.job('user', schema, 'validate'), '已安装只读校验')
        info = expect(self.job('user', schema, 'info'), '已安装只读状态')
        if not all(v in info for v in ('当前版本=2', '已执行=[1, 2]', '待执行=[]', 'flyway_user_history')):
            raise RuntimeError('info 未报告已执行资源或历史表')
        if writes != self.write_count():
            raise RuntimeError('validate/info 出现写入')
        expect(self.job('user', schema, 'migrate'), '导出后迁移仍然幂等', contains='执行脚本数=0')
        expect(self.sql("GRANT SELECT ON r01empty.flyway_user_history TO 'runtime'@'%'"), '运行者仅授权历史只读')
        self.scalar(schema, 'SELECT CURRENT_USER()', 'runtime@%', '实际运行身份', 'runtime')
        self.scalar(schema, 'SELECT COUNT(*) FROM flyway_user_history WHERE success=1', '2', '运行者只读历史', 'runtime')
        for sql in ('CREATE TABLE ddl_probe(id INT)', 'ALTER TABLE user_account ADD COLUMN ddl_probe INT',
                    'DROP TABLE user_credential', 'UPDATE flyway_user_history SET success=0 WHERE 1=0',
                    'SELECT 1 FROM user_account', 'UPDATE user_bootstrap SET closed_at=NULL WHERE 1=0'):
            expect(self.sql(sql, schema, 'runtime'), '运行账号越权被拒', success=False, contains='1142')
        history = expect(self.sql("SELECT GROUP_CONCAT(checksum ORDER BY version) FROM flyway_user_history", schema), '读取冻结校验和')
        print(f'PASS RA06/09/11/12/26 正式空范围零连接，User V1/V2 执行 2→0，22 个列注释，原始 checksum={history}，export 零连接，validate/info 零写入；运行账号 6 个越权操作被拒', flush=True)

    def shared(self):
        schema = 'r01shared'
        expect(self.sql("CREATE TABLE customer_note(id INT PRIMARY KEY, content VARCHAR(32)); INSERT INTO customer_note VALUES (11,'preserve')", schema), '建立客户数据')
        expect(self.job('user', schema, 'migrate'), '共库未审批拒绝', success=False, contains='baseline-0')
        expect(self.job('user', schema, 'user', 'baseline-0', 'R01-USER'), '共库审批后的零基线', contains='执行脚本数=2')
        expect(self.job('user', schema, 'migrate'), '共库幂等', contains='执行脚本数=0')
        expect(self.job('user', schema, 'validate'), '共库历史校验')
        self.scalar(schema, HISTORY.format('user'), '0:BASELINE:1,' + USER_HISTORY, '共库真实历史')
        self.scalar(schema, "SELECT GROUP_CONCAT(checksum ORDER BY version) FROM flyway_user_history WHERE type='SQL'",
                    expect(self.sql('SELECT GROUP_CONCAT(checksum ORDER BY version) FROM flyway_user_history', 'r01empty'), '读取空库校验和'), '共库校验和一致')
        for module in ('auth', 'demo-business'):
            expect(self.job('combo', schema, module, 'baseline-0', 'P01-SHARED'), '共库中逐模块独立审批')
            expect(self.job('combo', schema, module, 'validate'), '共库独立历史校验')
        self.scalar(schema, HISTORY.format('auth'), '0:BASELINE:1,' + USER_HISTORY, 'Auth 专属历史')
        self.scalar(schema, HISTORY.format('demo_business'), '0:BASELINE:1,1:SQL:1', '客户专属历史')
        self.scalar(schema, HISTORY.format('user'), '0:BASELINE:1,' + USER_HISTORY, '其他操作后 User 历史完整')
        self.scalar(schema, 'SELECT id,content FROM customer_note', '11\tpreserve', '客户数据完整')
        expect(self.job('application', schema, 'user', 'migrate'), '空范围不得接管既有历史', success=False)
        for db, definition, table in (
                ('r01view', 'CREATE VIEW user_account AS SELECT 42 AS id', 'user_account'),
                ('r01table', 'CREATE TABLE user_credential AS SELECT 42 AS id', 'user_credential'),
                ('r01history', 'CREATE VIEW flyway_user_history AS SELECT 42 AS id', 'flyway_user_history'),
                ('r01constraint', 'CREATE TABLE customer_rule(id INT, CONSTRAINT ck_user_account_version CHECK(id>0))', 'customer_rule')):
            expect(self.sql(definition, db), '创建异主对象')
            reason = '约束' if db == 'r01constraint' else '冲突'
            expect(self.job('user', db, 'user', 'baseline-0', 'R01-CONFLICT'), '命名冲突拒绝', success=False, contains=reason)
            self.scalar(db, 'SHOW TABLES', table, '拒绝后无新表')
            if db != 'r01constraint':
                self.scalar(db, 'SELECT id FROM ' + table, '42', '原有行保留')
        expect(self.job('user', 'r01denied', 'migrate', target='r01empty'), '错误数据库拒绝', success=False, contains='不一致')
        expect(self.job('user', 'r01denied', 'migrate'), '缺少 DDL 授权拒绝', success=False)
        self.scalar('r01denied', 'SHOW TABLES', '', '未授权未写入')
        expect(self.job('previous', 'r01old'), '原始 V1 构造既有版本')
        self.scalar('r01old', HISTORY.format('user'), '1:SQL:1', '真实旧版本历史')
        expect(self.job('user', 'r01old', 'migrate'), '拒绝未审 User V1 升级', success=False, contains='存量升级')
        self.scalar('r01old', HISTORY.format('user'), '1:SQL:1', '拒绝后仍是 V1')
        self.scalar('r01old', "SELECT COUNT(*) FROM information_schema.columns WHERE table_schema=DATABASE() "
                    "AND table_name='user_account' AND column_comment<>''", '0', '未执行 V2')
        db = 'r01userfailed'
        expect(self.sql("REVOKE ALTER ON r01userfailed.user_account FROM 'migrator'@'%'"), '收紧一次性测试库权限')
        expect(self.job('user', db, 'migrate'), 'V2 真实执行发生权限错误', success=False)
        self.scalar(db, HISTORY.format('user'), '1:SQL:1,2:SQL:0', '真实 User 失败历史')
        expect(self.job('user', db, 'migrate'), '失败 User 历史阻断重试', success=False, contains='失败')
        self.scalar(db, HISTORY.format('user'), '1:SQL:1,2:SQL:0', '失败 User 历史未修复')
        print('PASS 真实 User V2 缺 ALTER 执行失败留下失败历史，重试未修复；共库 User 与 L3 测试模块独立历史完整', flush=True)
        print('PASS RA13 共库显式 baseline-0、原始校验和及客户行；同名表/视图/历史视图/约束、错库、缺少权限、真实 User V1 升级均拒绝', flush=True)

    def combination(self):
        """组合首次安装、客户模块的传递依赖和三份独立历史均从实际交付包验证。"""
        schema = 'p01combo'
        expect(self.job('combo', schema, 'demo-business', 'migrate'), '客户模块前置能力尚未安装', success=False)
        expect(self.job('combo', schema, 'migrate'), '全新多模块必须显式审批', success=False)
        self.scalar(schema, 'SHOW TABLES', '', '默认批量操作拒绝后无历史或业务表')
        result = expect(self.job('combo', schema, 'baseline-0', 'P01-COMBO'), '批准后组合首次安装')
        expected = ['user：校验通过，执行脚本数=2', 'auth：校验通过，执行脚本数=2', 'demo-business：校验通过，执行脚本数=1']
        if any(line not in result for line in expected) or [result.index(line) for line in expected] != sorted(result.index(line) for line in expected):
            raise RuntimeError('实际模块执行顺序或脚本数不符')
        self.scalar(schema, HISTORY.format('user'), USER_HISTORY, 'User 原始历史')
        self.scalar(schema, HISTORY.format('auth'), '0:BASELINE:1,' + USER_HISTORY, 'Auth 独立共库基线')
        self.scalar(schema, HISTORY.format('demo_business'), '0:BASELINE:1,1:SQL:1', '客户模块默认历史名')
        self.scalar(schema, 'SELECT id FROM demo_business_item', '1', '已执行客户原始 SQL')
        tables = ('auth_audit', 'auth_login_attempt', 'auth_refresh_token', 'auth_session', 'demo_business_item',
                  'flyway_auth_history', 'flyway_demo_business_history', 'flyway_user_history',
                  'user_account', 'user_bootstrap', 'user_credential')
        self.scalar(schema, 'SHOW TABLES', '\n'.join(tables), '真实首次组合对象清单')
        if expect(self.job('combo', schema, 'migrate'), '组合重跑').count('执行脚本数=0') != 3:
            raise RuntimeError('重复执行应为三个模块各 0')
        expect(self.job('combo', schema, 'validate'), '组合校验')
        expect(self.job('combo', schema, 'baseline-0', 'P01-COMBO'), '已初始化整库拒绝重新 baseline', success=False)
        export = self.work / 'customer-export'
        connections = self.connections()
        expect(self.job('combo', schema, 'export', '--output', str(export)), '客户模块独立导出')
        if self.connections() != connections:
            raise RuntimeError('组合 export 发生了数据库连接')
        source = ROOT / DEMO_DIR / DEMO_SQL / DEMO_V1
        if (export / '03-demo-business' / DEMO_V1).read_bytes() != source.read_bytes():
            raise RuntimeError('客户 SQL 原始内容或导出顺序错误')
        manifest = (export / 'manifest.txt').read_text()
        for token in ('demo-business', 'flyway_demo_business_history', 'org.example.customer:demo-business:0.1.0-SNAPSHOT',
                      DEMO_SQL + '/' + DEMO_V1, hashlib.sha256(source.read_bytes()).hexdigest()):
            if token not in manifest:
                raise RuntimeError('客户模块的导出来源记录不完整')
        print('PASS M04/09/10/16/18 首次 User=2、Auth=2、demo-business=1；实际 11 张表，三份独立历史，重跑 0/0/0；客户 SQL 与导出字节一致、默认历史和自定义资源路径正确，export 零连接', flush=True)

    def alternate_jdk(self, java):
        """另一受支持 JDK 执行相同最终字节，分别核验首次安装、只读校验及幂等。"""
        previous = self.java
        self.java = str(java.resolve())
        try:
            version = command([self.java, '-version'])
            expect(version, '另一 JDK 可正常运行')
            schema = 'p01alternate'
            expect(self.job('combo', schema, 'baseline-0', 'P01-JDK'), '另一 JDK 组合首次安装')
            expect(self.job('combo', schema, 'validate'), '另一 JDK 组合只读校验')
            if expect(self.job('combo', schema, 'migrate'), '另一 JDK 组合幂等').count('执行脚本数=0') != 3:
                raise RuntimeError('另一 JDK 组合重复执行计数异常')
            print('PASS 第二运行时', version.stderr.splitlines()[0], '相同候选真实 MySQL 首次安装、validate、幂等 0/0/0', flush=True)
        finally:
            self.java = previous

    def auth_upgrade(self):
        """建立真正的 V1 和业务行，分别验证正常增量及拥有相同对象名的异常结构被拒。"""
        replay = ("SELECT COUNT(*) FROM information_schema.columns WHERE table_schema=DATABASE() "
                  "AND table_name='auth_session' AND column_name='replay_detected'")
        future_check = ("SELECT COUNT(*) FROM information_schema.table_constraints WHERE constraint_schema=DATABASE() "
                        "AND constraint_name='ck_auth_session_replay'")
        defects = {
            'p01auth': None,
            'p01column': 'ALTER TABLE auth_audit MODIFY actor_user_id INT NULL',
            'p01index': 'ALTER TABLE auth_audit DROP INDEX ix_auth_audit_time, ADD INDEX ix_auth_audit_time(id,happened_at)',
            'p01check': ('ALTER TABLE auth_session DROP CHECK ck_auth_session_subject; '
                         'ALTER TABLE auth_login_attempt ADD CONSTRAINT ck_auth_session_subject CHECK (failures < 100000)'),
            'p01future': 'ALTER TABLE auth_session ADD CONSTRAINT ck_auth_session_replay CHECK (user_id>0)',
            'p01missing': 'ALTER TABLE auth_login_attempt DROP CHECK ck_auth_login_failures',
            'p01notable': 'RENAME TABLE auth_login_attempt TO customer_retained_attempt',
        }
        for schema, defect in defects.items():
            expect(self.job('auth-v1', schema), '平台原始 Auth V1 真实执行')
            self.scalar(schema, HISTORY.format('auth'), '1:SQL:1', 'V1 历史仅含原始 SQL')
            original = expect(self.sql("SELECT checksum FROM flyway_auth_history WHERE version='1'", schema), '读取实际 V1 checksum')
            expect(self.sql("INSERT INTO auth_audit (id,event,happened_at) VALUES(78,'LOGIN_FAILED',120); "
                            "INSERT INTO auth_session(id,user_id,account_version,created_at,expires_at)"
                            " VALUES('11111111-1111-1111-1111-111111111111',17,3,100,200)", schema), '创建应保留的审计及会话数据')
            self.scalar(schema, replay, '0', 'V1 尚无 V2 列')
            self.scalar(schema, future_check, '0', 'V1 尚无 V2 CHECK')
            if defect:
                expect(self.sql(defect, schema), '构造隔离数据库漂移')
                writes = self.write_count()
                expect(self.job('combo', schema, 'auth', 'migrate'), 'V1 异常在升级前拒绝', success=False, contains='预检失败模块=auth')
                if self.write_count() != writes:
                    raise RuntimeError('存在结构异常仍向数据库写入')
                self.scalar(schema, HISTORY.format('auth'), '1:SQL:1', '异常留在 V1')
                self.scalar(schema, replay, '0', '拒绝未创建 V2 列')
            else:
                expect(self.job('combo', schema, 'auth', 'migrate'), '合法 Auth 原始 V1 增量', contains='执行脚本数=1')
                self.scalar(schema, HISTORY.format('auth'), USER_HISTORY, 'V1/V2 两条 SQL 历史')
                self.scalar(schema, future_check, '1', 'V2 CHECK 已建立')
                self.scalar(schema, 'SELECT user_id,account_version,replay_detected FROM auth_session', '17\t3\t0', '原会话和新增列默认值')
                expect(self.job('combo', schema, 'auth', 'validate'), '增量完成后有效')
                print(f'PASS M11 Auth V1 实际校验和 {original}，原有 V1 库无需 V2 列/约束；仅执行 V2，保留审计、会话及校验和', flush=True)
            self.scalar(schema, "SELECT checksum FROM flyway_auth_history WHERE version='1'", original, 'V1 校验和保持原值')
            self.scalar(schema, 'SELECT id,event,happened_at FROM auth_audit', '78\tLOGIN_FAILED\t120', '客户已有数据保留')
        print('PASS M14 改列类型、同名索引改列序、约束移到另一自有表、未来版本保留名被占、缺失 CHECK、缺失业务表均在写入前拒绝，原 V1 历史与行保留', flush=True)

    def batch_guards(self):
        """前置阶段已有可识别的后序异常则零写入，真正运行时的故障则保留前序和失败历史。"""
        schema = 'p01preflight'
        expect(self.job('auth-v1', schema), '建立真实待升级 Auth')
        expect(self.job('user', schema, 'user', 'baseline-0', 'P01-FIRST'), '前序 User 已正常安装')
        expect(self.sql('CREATE VIEW demo_business_item AS SELECT 42 AS id', schema), '末模块名称被存量客户视图占用')
        before = self.write_count()
        expect(self.job('combo', schema, 'migrate'), '后序冲突在 Auth V2 写入前失败', success=False,
               contains='预检失败模块=demo-business，已完成=[]，未执行=[user, auth, demo-business]')
        if self.write_count() != before:
            raise RuntimeError('全批预检失败后发生写入')
        self.scalar(schema, HISTORY.format('auth'), '1:SQL:1', 'Auth 待升级版本仍未执行')
        self.scalar(schema, 'SELECT id FROM demo_business_item', '42', '原视图及客户数据保持')
        schema = 'p01failure'
        expect(self.sql("REVOKE ALTER ON p01failure.auth_session FROM 'migrator'@'%'"), '限制中间模块实际 DDL')
        expect(self.job('combo', schema, 'baseline-0', 'P01-FAULT'), '真实中间 SQL 权限失败', success=False,
               contains='执行失败模块=auth，已完成=[user]，未执行=[demo-business]')
        self.scalar(schema, HISTORY.format('user'), USER_HISTORY, '已完成模块历史保留')
        self.scalar(schema, HISTORY.format('auth'), '0:BASELINE:1,1:SQL:1,2:SQL:0', '真实失败 SQL 历史保留')
        self.scalar(schema, "SHOW TABLES LIKE '%demo%'", '', '后序模块历史及业务表均未执行')
        writes = self.write_count()
        expect(self.job('combo', schema, 'migrate'), '失败历史阻止重试', success=False, contains='失败')
        if self.write_count() != writes:
            raise RuntimeError('重试改写失败现场')
        schema = 'p01history'
        expect(self.job('user', schema, 'migrate'), '创建真实但不属于 Auth 的正常历史')
        expect(self.sql('RENAME TABLE flyway_user_history TO flyway_auth_history', schema), '移入另一模块真实历史')
        expect(self.job('combo', schema, 'auth', 'migrate'), '异主历史不能接管', success=False, contains='历史')
        self.scalar(schema, HISTORY.format('auth'), USER_HISTORY, '异主原始记录保留')
        self.scalar(schema, "SHOW TABLES LIKE 'auth_session'", '', '没有创建 Auth 表')
        print('PASS M14/15 全批后序冲突使 Auth V1 待升级时零写入；中间 Auth V2 真权限失败留下 0/1/失败2，User 完成、客户模块未执行、重试未修复；其他模块的真实历史拒绝接管', flush=True)

    def native_locks(self):
        """先令新版真实 info 阻塞在已持锁的 SELECT，再让两个未改动的平台原入口并行竞争。"""
        schema = 'p01combo'
        marker = 'fixture_hold_' + secrets.token_hex(12)
        prefixes = ('ref.', 'platform.auth.', 'platform.demo-business.', 'platform.user.')
        keys = [f"CONCAT('{p}', LEFT(SHA2(DATABASE(),256), {60 if p == 'ref.' else 40}))" for p in prefixes]
        owner = ''
        with ThreadPoolExecutor(max_workers=4) as pool:
            holder = pool.submit(self.sql, f"LOCK TABLES flyway_user_history WRITE; SELECT GET_LOCK('{marker}',0); SELECT SLEEP(65)", schema)
            try:
                for _ in range(50):
                    owner = expect(self.sql(f"SELECT IS_USED_LOCK('{marker}')", schema), '等待独享夹具表锁')
                    if owner.isdecimal():
                        break
                    time.sleep(.1)
                else:
                    raise RuntimeError('临时表锁未就绪')
                modern = pool.submit(self.job, 'combo', schema, 'info')
                for _ in range(100):
                    ids = expect(self.sql('SELECT ' + ','.join('IS_USED_LOCK(' + key + ')' for key in keys), schema),
                                 '检查新版全局与全部模块命名锁').split('\t')
                    if ids[0].isdecimal() and len(set(ids)) == 1:
                        break
                    time.sleep(.1)
                else:
                    raise RuntimeError('新版尚未持有全部预定模块锁')
                contenders = {name: pool.submit(self.job, 'old-' + name, schema, 'migrate') for name in ('user', 'auth')}
                for name, result in contenders.items():
                    expect(result.result(), '平台原入口与新作业真实互斥', success=False,
                           contains='Another ' + name.title() + ' migration holds the deployment lock')
                queries = expect(self.sql(f"SELECT argument FROM mysql.general_log WHERE thread_id={ids[0]} AND "
                                          "command_type IN ('Query','Execute') AND UPPER(argument) LIKE 'SELECT GET_LOCK(%' "
                                          "ORDER BY event_time"), 'MySQL 捕获该连接的实际取锁顺序').splitlines()
                observed = [prefix for query in queries for prefix in prefixes if "'" + prefix + "'" in query]
                if observed != list(prefixes):
                    raise RuntimeError('数据库记录的实际加锁顺序或命名与契约不一致')
            finally:
                if owner.isdecimal():
                    expect(self.sql('KILL CONNECTION ' + owner), '仅释放本次测试表锁')
                holder.result()
            expect(modern.result(), '新版释放表锁后正常完成只读操作')
        self.scalar(schema, 'SELECT ' + ','.join('IS_FREE_LOCK(' + key + ')' for key in keys), '1\t1\t1\t1', '所有命名锁已释放')
        print('PASS M04/13/15 真实 MySQL 同一会话获取 ref.→platform.auth.→platform.demo-business.→platform.user.；未修改的平台 User/Auth 作业同时等待并各自按原生 15 秒超时拒绝，阻塞释放后 info 完成，四把锁全部释放', flush=True)

    def customer_evolution(self, build, maven_args):
        """始终从未被故障注入的真实参考安装获得客户 V1 定义，以不同数据库作为升级目标。"""
        expect(self.job('combo', 'p01reference', 'baseline-0', 'P01-REF'), '独立可信客户参考安装')
        row = expect(self.sql('SHOW CREATE TABLE demo_business_item', 'p01reference'), '读取客户原始 V1 DDL')
        ddl = row.split('\t', 1)[1].replace('\\n', '\n')
        schema_hash = hashlib.sha256(ddl.encode()).hexdigest()
        def executor_classes(jar):
            with ZipFile(jar) as contents:
                return {entry: contents.read(entry) for entry in contents.namelist()
                        if entry.startswith('com/platform/reference/migration/') and entry.endswith('.class')}
        original = executor_classes(self.packages['combo'])
        for name, jar in fixture_packages(ROOT, build, maven_args, schema_hash).items():
            if not original or original != executor_classes(jar):
                raise RuntimeError('客户演进测试制品与候选的执行器字节码不同，请使用同一源码及编译工具链')
            print(f'客户 {name} 制品 SHA-256={hashlib.sha256(jar.read_bytes()).hexdigest()}，'
                  f'{len(original)} 份执行器类与验收候选完全一致', flush=True)
            folder = self.work / name
            folder.mkdir()
            self.packages[name] = Path(shutil.copy2(jar, folder / 'migration.jar'))
        schema = 'p01combo'
        source = expect(self.sql("SELECT checksum FROM flyway_demo_business_history WHERE version='1'", schema), '保存客户原始校验和')
        for action in ('validate', 'migrate'):
            expect(self.job('drift', schema, 'demo-business', action), '历史校验和漂移拒绝', success=False, contains='校验和')
        self.scalar(schema, HISTORY.format('demo_business'), '0:BASELINE:1,1:SQL:1', '故障后历史无变动')
        expect(self.job('next', schema, 'migrate'), '实际客户 V2/V3 自动发现及审核后升级', contains='demo-business：校验通过，执行脚本数=2')
        self.scalar(schema, HISTORY.format('demo_business'), '0:BASELINE:1,1:SQL:1,2:SQL:1,3:SQL:1', '只增加客户 V2/V3 历史')
        self.scalar(schema, 'SELECT id FROM demo_business_item ORDER BY id', '1\n2\n3', '客户真实新版本数据')
        self.scalar(schema, "SELECT checksum FROM flyway_demo_business_history WHERE version='1'", source, '原始版本校验和完整')
        print('PASS M07/16/18 客户制品仅改变脚本、描述及临时批准清单。未批准构建拒绝且不动 lock；V1 历史 checksum 漂移迫使 validate/migrate 拒绝；合法演进只执行 V2/V3，真实行 1,2,3', flush=True)

    def locks(self):
        schema = 'r01parallel'
        with ThreadPoolExecutor(max_workers=2) as pool:
            for prefix, length in [('ref.', 60), ('platform.user.', 40)]:
                key = f"CONCAT('{prefix}', LEFT(SHA2(DATABASE(), 256), {length}))"
                owner = ''
                holder = pool.submit(self.sql, f'SELECT GET_LOCK({key}, 0); SELECT SLEEP(60)', schema)
                try:
                    for _ in range(40):
                        owner = expect(self.sql(f'SELECT IS_USED_LOCK({key})', schema), '等待临时锁')
                        if owner.isdecimal():
                            break
                        time.sleep(.1)
                    else:
                        raise RuntimeError('锁夹具未就绪')
                    expect(self.job('user', schema, 'migrate'), '锁竞争超时拒绝', success=False, contains='锁')
                    self.scalar(schema, 'SHOW TABLES', '', '锁竞争后无写入')
                finally:
                    if owner.isdecimal():
                        expect(self.sql('KILL CONNECTION ' + owner), '释放测试夹具持有的锁')
                    holder.result()
            jobs = [pool.submit(self.job, 'user', schema, 'migrate') for _ in range(2)]
            counts = []
            for job in jobs:
                output = expect(job.result(), '两个并行正常迁移均能串行安全结束')
                counts.append(int(re.search(r'执行脚本数=(\d+)', output)[1]))
            if sorted(counts) != [0, 2]:
                raise RuntimeError('并发迁移脚本数不符')
        self.scalar(schema, HISTORY.format('user'), USER_HISTORY, '并发只写入一次')
        print('PASS RA14 外部会话占用目标库锁和平台 User 锁均拒绝且无写入；两次并发真实迁移结果为 0/2、历史仅含 V1/V2', flush=True)

    def grants(self):
        expect(self.job('user', 'r01explicit_name', 'migrate'), '转义授权的下划线库可用')
        expect(self.sql("CREATE DATABASE r01xscope; CREATE DATABASE r01_scope; GRANT SELECT ON `r01_scope`.* TO 'migrator'@'%'"),
               '准备通配授权')
        for schema in ('r01xscope', 'r01_scope'):
            expect(self.job('user', schema, 'info'), '拒绝通配授权', success=False, contains='直接 SELECT 授权')
        expect(self.sql("SET GLOBAL partial_revokes=ON; GRANT CREATE ON r01xscope.connection_probe TO 'migrator'@'%'"), '切换字面授权模式')
        expect(self.job('user', 'r01_scope', 'info'), '字面授权精确匹配')
        expect(self.job('user', 'r01xscope', 'info'), '相似授权拒绝', success=False, contains='直接 SELECT 授权')
        # 业务应用需要 USE 空 schema，再以无 FROM 的探针查询检测连接。同一账号尝试 DDL 验证权限边界。
        expect(self.sql("GRANT SHOW VIEW ON r01denied.* TO 'runtime'@'%'"), '授予空库运行身份 SHOW VIEW')
        self.scalar('r01denied', 'SELECT DATABASE(), CURRENT_USER(), 1', 'r01denied\truntime@%\t1', '运行用户连接指定空库', 'runtime')
        self.scalar('r01denied', 'SHOW TABLES', '', '空库运行用户无业务对象', 'runtime')
        expect(self.sql('CREATE TABLE denied(id INT)', 'r01denied', 'runtime'), '空库运行者 DDL 被拒', success=False, contains='1142')
        print('PASS RA13 精确/通配/近似授权、partial_revokes 两种模式；指定空 schema 仅授 SHOW VIEW 的运行者可 SELECT 1，无表且 CREATE 被拒', flush=True)

    def configuration(self):
        schema = 'r01empty'
        # 该目录为本次脚本新建的交付副本；真实凭据只经环境或标准输入传递。
        properties = self.packages['user'].with_name('migration.properties')
        properties.write_text('migration.schema=' + schema + '\nmigration.url=jdbc:mysql://127.0.0.1:' +
                              str(self.port) + '/' + schema + '?sslMode=DISABLED&allowPublicKeyRetrieval=true\nmigration.username=migrator\n')
        def configured(overrides):
            result = command([*self.prefix, self.java, '-jar', str(self.packages['user']), 'info'], cwd=self.work, env={**self.env, **overrides})
            if any(p in result.stdout + result.stderr for p in self.passwords.values()):
                raise RuntimeError('配置负例泄露凭据')
            return result
        try:
            expect(configured({}), '非交互缺密码', success=False, contains='缺少 MIGRATION_PASSWORD')
            expect(configured({'MIGRATION_PASSWORD': self.passwords['migrator']}), '同级外部配置及仅密码环境')
            expect(configured({'MIGRATION_PASSWORD': self.passwords['migrator'], 'MIGRATION_SCHEMA': 'r01denied'}),
                   '环境优先导致与连接目标不一致', success=False, contains='不一致')
        finally:
            properties.unlink()
        print('PASS RA03/04 只读取交付 JAR 旁的非敏感配置，环境覆盖验证错库拒绝，非交互缺密码失败；所有作业日志检查随机密码泄露', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     epilog='可在 -- 后追加构建一次性测试制品所需的 Maven 参数，如 -o -s <settings.xml> -Dmaven.repo.local=<目录>。')
    parser.add_argument('application', type=Path, help='已构建正式交付目录')
    parser.add_argument('user', type=Path, help='已构建 User 专项交付目录')
    parser.add_argument('combo', type=Path, help='包含 User、Auth 和普通客户模块的专项交付目录')
    parser.add_argument('--platform-tools', type=Path, required=True, help='平台 tools 目录，仅验证原迁移入口真实互斥时使用')
    parser.add_argument('--also-java', type=Path, help='另一受支持 JDK 的 java 文件，实测同一组合制品')
    parser.add_argument('--deny-read', action='append', type=Path, default=[], help='macOS 沙箱实际拒读的源码或依赖目录，可重复')
    argv = sys.argv[1:]
    split = argv.index('--') if '--' in argv else len(argv)
    args = parser.parse_args(argv[:split])
    maven_args = argv[split+1:]
    with tempfile.TemporaryDirectory(prefix='reference-p01-') as tmp:
        base = Path(tmp).resolve()
        run = base / 'isolated work'
        run.mkdir()
        deliveries = {}
        for key in ('application', 'user', 'combo'):
            source = getattr(args, key) / 'migration.jar'
            folder = run / key
            folder.mkdir()
            deliveries[key] = Path(shutil.copy2(source, folder / 'migration.jar'))
            print(key, 'migration.jar sha256=' + hashlib.sha256(source.read_bytes()).hexdigest(), flush=True)
        build = base / 'fixture builds'
        build.mkdir()
        fixture = Fixture(run, deliveries, [*args.deny_read, build] if args.deny_read else [])
        fixture.isolation()
        helper = run / 'previous-classes'
        helper.mkdir()
        javac = str(Path(fixture.java).with_name('javac'))
        sources = [ROOT / 'src/test/java/com/platform/reference/migration/PreviousUserVersion.java',
                   args.platform_tools / 'auth/migration/src/test/java/example/auth/AuthV1Fixture.java']
        sources += [args.platform_tools / f'{m}/migration/src/main/java/example/{m}/{m.title()}Migration.java'
                    for m in ('user', 'auth')]
        expect(command([javac, '--release', '17', '-cp', str(deliveries['combo']), '-d', str(helper),
                        *map(str, sources)]), '编译原始专项入口及历史构造夹具')
        try:
            fixture.start()
            fixture.prepare()
            fixture.user()
            fixture.configuration()
            fixture.shared()
            fixture.combination()
            if args.also_java:
                fixture.alternate_jdk(args.also_java)
            fixture.auth_upgrade()
            fixture.batch_guards()
            fixture.native_locks()
            fixture.customer_evolution(build, maven_args)
            fixture.locks()
            fixture.grants()
        finally:
            if fixture.container_id:
                expect(command(['docker', 'stop', fixture.container_id]), '仅回收本次容器')
                print('本次临时 MySQL 实例及 tmpfs 数据卷已回收', flush=True)


if __name__ == '__main__':
    main()
