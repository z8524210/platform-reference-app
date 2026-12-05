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

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'src/test/python'))
from fixture_packages import fixture_packages, MODULES

IMAGE = 'mysql:8.4.13'
HISTORY = ("SELECT GROUP_CONCAT(CONCAT(version, ':', type, ':', success) ORDER BY installed_rank) "
           "FROM flyway_{}_history")
USER_HISTORY = '1:SQL:1,2:SQL:1'
SCHEMAS = ('r01empty', 'r01shared', 'r01view', 'r01table', 'r01history', 'r01constraint', 'r01old',
           'r01upgrade', 'r01failure', 'r01corrupt', 'r01parallel', 'r01explicit_name', 'r01denied', 'r01userfailed', 'r01batch')


def command(args, *, env=None, data=None, cwd=None):
    return subprocess.run(args, cwd=cwd, env=env, input=data or '', capture_output=True,
                          text=True, check=False, timeout=100)


def expect(result, description, *, success=True, contains=()):
    needles = (contains,) if isinstance(contains, str) else contains
    if (result.returncode == 0) != success or any(s not in result.stdout + result.stderr for s in needles):
        # 避免展开 SQL、JDBC 配置或含密码的子进程参数。
        raise RuntimeError(f'{description} 未满足断言，退出码 {result.returncode}，预期文本 {needles}')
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
                                           'reference-r01-' + secrets.token_hex(8), '--tmpfs', '/var/lib/mysql',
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
        if which == 'previous':
            # 仅用既有测试入口构造历史 V1；Flyway.target(1) 从真正的 User 交付包读取原始 SQL。
            cp = os.pathsep.join([str(self.work / 'previous-classes'), str(self.packages['user'])])
            launch = ['-cp', cp, 'com.platform.reference.migration.PreviousUserVersion']
        else:
            launch = ['-jar', str(self.packages[which]), *args]
        result = command([*self.prefix, self.java, *launch],
                         cwd=self.work, env=env)
        if any(secret in result.stdout + result.stderr for secret in self.passwords.values()):
            raise RuntimeError('部署日志泄露凭据')
        return result

    def prepare(self):
        statements = [f"CREATE USER '{role}'@'%' IDENTIFIED BY '{self.passwords[role]}'" for role in ('migrator', 'runtime')]
        for schema in SCHEMAS:
            grant = schema.replace('_', '\\_')
            statements.extend([f'CREATE DATABASE {schema}', f"GRANT SELECT ON `{grant}`.* TO 'migrator'@'%'"])
            if schema == 'r01denied':
                continue
            for owner in ('user', *MODULES):
                statements.append(f"GRANT CREATE, INSERT, UPDATE, INDEX ON {schema}.flyway_{owner}_history TO 'migrator'@'%'")
            for table in ('user_account', 'user_credential', 'user_bootstrap'):
                statements.append(f"GRANT CREATE, ALTER, INSERT, REFERENCES ON {schema}.{table} TO 'migrator'@'%'")
            for name in MODULES:
                statements.append(f"GRANT CREATE, INSERT ON {schema}.{name}_marker TO 'migrator'@'%'")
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
        expect(self.job('initial', schema, 'first', 'baseline-0', 'R01-L3'), '已批准的 L3 测试模块共库安装')
        expect(self.job('initial', schema, 'first', 'validate'), '客户自有测试模块独立历史有效')
        self.scalar(schema, HISTORY.format('first'), '0:BASELINE:1,1:SQL:1', 'L3 测试模块专属历史')
        self.scalar(schema, HISTORY.format('user'), '0:BASELINE:1,' + USER_HISTORY, 'L3 操作后 User 历史完整')
        self.scalar(schema, 'SELECT id,content FROM customer_note', '11\tpreserve', '客户数据完整')
        expect(self.job('application', schema, 'user', 'migrate'), '空范围不得接管既有历史', success=False)
        for db, definition, table in (
                ('r01view', 'CREATE VIEW user_account AS SELECT 42 AS id', 'user_account'),
                ('r01table', 'CREATE TABLE user_credential AS SELECT 42 AS id', 'user_credential'),
                ('r01history', 'CREATE VIEW flyway_user_history AS SELECT 42 AS id', 'flyway_user_history'),
                ('r01constraint', 'CREATE TABLE customer_rule(id INT, CONSTRAINT ck_user_account_version CHECK(id>0))', 'customer_rule')):
            expect(self.sql(definition, db), '创建异主对象')
            reason = {'r01view': '命名冲突', 'r01table': '命名冲突', 'r01history': '历史表名称', 'r01constraint': '约束名称'}[db]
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
        expect(self.job('user', db, 'migrate'), '失败 User 历史阻断重试', success=False, contains='失败的 User 历史')
        self.scalar(db, HISTORY.format('user'), '1:SQL:1,2:SQL:0', '失败 User 历史未修复')
        print('PASS 真实 User V2 缺 ALTER 执行失败留下失败历史，重试未修复；共库 User 与 L3 测试模块独立历史完整', flush=True)
        print('PASS RA13 共库显式 baseline-0、原始校验和及客户行；同名表/视图/历史视图/约束、错库、缺少权限、真实 User V1 升级均拒绝', flush=True)

    def bootstrap_modules(self, schema):
        expect(self.job('initial', schema, 'migrate'), '多模块首次执行应在写入前要求显式共库批准', success=False)
        self.scalar(schema, 'SHOW TABLES', '', '全局前置检查没有开始迁移')
        expect(self.job('initial', schema, 'last', 'migrate'), '缺失依赖拒绝', success=False)
        expect(self.job('initial', schema, 'first', 'migrate'), '独立第一个模块')
        for module in MODULES[1:]:
            expect(self.job('initial', schema, module, 'migrate'), '既有共库新模块需要明确批准', success=False)
            expect(self.job('initial', schema, module, 'baseline-0', 'R01-FIXTURE'), '已批准的依赖顺序及独立基线')
        expect(self.job('initial', schema, 'validate'), '所有初始版本有效')

    def evolution(self):
        schema = 'r01batch'
        expect(self.job('initial', schema, 'baseline-0', 'R01-BATCH'), '一次明确审批完成全新多模块安装')
        for index, module in enumerate(MODULES):
            history = ('0:BASELINE:1,' if index else '') + '1:SQL:1'
            self.scalar(schema, HISTORY.format(module), history, '每模块有专属历史且实际执行 V1')
            self.scalar(schema, 'SELECT id FROM ' + module + '_marker', '1', '首次批量安装的实际数据')
        output = expect(self.job('initial', schema, 'migrate'), '一条命令后所有模块幂等')
        if output.count('执行脚本数=0') != len(MODULES):
            raise RuntimeError('批量初始化后重复执行计数有误')
        expect(self.job('initial', schema, 'baseline-0', 'R01-BATCH'), '既有库拒绝重新进行整库审批', success=False)
        print('PASS RA09/11/14 全新空库一次显式审批初始化三模块；first 普通 V1、后两个 0 基线及真实 V1；三模块复跑均为 0，既有库整批基线拒绝', flush=True)
        for schema, release in (('r01upgrade', 'next'), ('r01failure', 'failure'), ('r01corrupt', 'drift')):
            self.bootstrap_modules(schema)
            initial = {m: expect(self.sql(HISTORY.format(m), schema), '采集实际初始历史') for m in MODULES}
            old = expect(self.sql('SELECT checksum FROM flyway_first_history WHERE version=1', schema), 'V1 原始校验和')
            if release == 'drift':
                expect(self.job(release, schema, 'migrate'), '后序模块的历史冲突阻断所有写入', success=False,
                       contains='预检失败模块=middle，已完成=[]，未执行=[first, middle, last]')
                for module in MODULES:
                    self.scalar(schema, HISTORY.format(module), initial[module], '预检后各历史完整')
                self.scalar(schema, 'SELECT id FROM first_marker', '1', '前序模块尚未写入')
                # 单模块校验需要其前置能力已就绪；先真实升级 first，让 validate 的拒绝原因明确落在 middle。
                expect(self.job('next', schema, 'first', 'migrate'), '为单模块校验建立已完成的前置能力')
                expect(self.job(release, schema, 'middle', 'validate'), '只读 validate 识别原脚本 checksum 改变',
                       success=False, contains=('失败模块=middle', '校验和'))
                self.scalar(schema, HISTORY.format('middle'), initial['middle'], '校验后没有修改原历史')
                print('PASS RA13/14 后序模块真实资源校验和冲突，前序模块有 pending 时全局写入前拒绝；前置就绪后单模块 validate 明确报告 checksum 错误', flush=True)
                continue
            result = self.job(release, schema, 'migrate')
            expect(result, '运行时失败传播或合法升级', success=release == 'next')
            self.scalar(schema, HISTORY.format('first'), '1:SQL:1,2:SQL:1,3:SQL:1', '只执行新增版本')
            self.scalar(schema, 'SELECT id FROM first_marker ORDER BY id', '1\n2\n3', '真实增量行')
            self.scalar(schema, 'SELECT checksum FROM flyway_first_history WHERE version=1', old, '冻结版本校验和完整')
            if release == 'failure':
                # 失败模块的第一条 DML 是否已提交取决于 Flyway 事务边界，不承诺整批回滚。
                output = result.stdout + result.stderr
                if '执行失败模块=middle，已完成=[first]，未执行=[last]' not in output:
                    raise RuntimeError('多模块执行失败状态报告不符')
                self.scalar(schema, HISTORY.format('middle'), initial['middle'] + ',2:SQL:0', '真实失败历史')
                self.scalar(schema, HISTORY.format('last'), initial['last'], '后序 SQL 未执行')
                self.scalar(schema, 'SELECT id FROM last_marker', '1', '后序业务行不变')
                expect(self.job(release, schema, 'migrate'), '已有失败历史阻止再次写入', success=False)
                expect(self.job(release, schema, 'validate'), '已有失败历史无法通过校验', success=False)
                self.scalar(schema, HISTORY.format('middle'), initial['middle'] + ',2:SQL:0', '未自动修复失败历史')
                print('PASS RA14 first 成功到 V3，middle 真实 SQL 冲突留下 V2 失败，last 保持原 V1；重试及校验失败，历史未修复', flush=True)
            else:
                for module in MODULES[1:]:
                    self.scalar(schema, HISTORY.format(module), initial[module] + ',2:SQL:1', '独立历史的增量迁移')
                    self.scalar(schema, 'SELECT id FROM ' + module + '_marker ORDER BY id', '1\n2', '读取前序升级标记')
                expect(self.job(release, schema, 'validate'), '升级后全部通过校验')
                expect(self.job(release, schema, 'migrate'), '批量重复执行', contains='执行脚本数=0')
                print('PASS RA10/11/14 受控演进 first 1→2→3，middle/last 1→2，独立基线和原校验和保留；跨模块数据证明顺序，重复执行 0', flush=True)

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
    parser.add_argument('--deny-read', action='append', type=Path, default=[], help='macOS 沙箱实际拒读的源码或依赖目录，可重复')
    argv = sys.argv[1:]
    split = argv.index('--') if '--' in argv else len(argv)
    args = parser.parse_args(argv[:split])
    maven_args = argv[split+1:]
    with tempfile.TemporaryDirectory(prefix='reference-r01-') as tmp:
        base = Path(tmp).resolve()
        run = base / 'isolated work'
        run.mkdir()
        deliveries = {}
        for key in ('application', 'user'):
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
        expect(command([javac, '--release', '17', '-cp', str(deliveries['user']), '-d', str(helper),
                        str(ROOT / 'src/test/java/com/platform/reference/migration/PreviousUserVersion.java')]), '编译旧版本测试夹具')
        for name, jar in fixture_packages(ROOT, build, maven_args).items():
            folder = run / name
            folder.mkdir()
            deliveries[name] = Path(shutil.copy2(jar, folder / 'migration.jar'))
        try:
            fixture.start()
            fixture.prepare()
            fixture.user()
            fixture.configuration()
            fixture.shared()
            fixture.evolution()
            fixture.locks()
            fixture.grants()
        finally:
            if fixture.container_id:
                expect(command(['docker', 'stop', fixture.container_id]), '仅回收本次容器')
                print('本次临时 MySQL 实例及 tmpfs 数据卷已回收', flush=True)


if __name__ == '__main__':
    main()
