#!/usr/bin/env python3
"""仅在本工具创建的临时 MySQL 容器内验证当前新装基线。工作目录与所有凭据限本人读取。"""
import argparse
import csv
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import tempfile
import time

from t03_mysql import Instance, check, generate_keys, run, shell_env, success, write_private

APP = Path(__file__).resolve().parents[2]
DDL = APP / 'sql/initialization/V001__create_reference_tables.sql'
# 仅供旧版实包的升级验证。新装、人工核验和其他业务夹具始终用当前 V001。
WP05R_BASE = APP / '.local/ux-r3-20261219/baseline' / APP.name
WP05R_DDL = WP05R_BASE / DDL.relative_to(APP)
INIT = APP / 'sql/initialization/V002__init_system_permissions.sql'
MODULES = ('user', 'auth', 'permission', 'organization', 'audit')
REFERENCE = ('reference_permission_policy', 'reference_permission_policy_audit', 'reference_grant_confirmation',
             'reference_product', 'reference_warehouse', 'reference_warehouse_scope', 'reference_warehouse_scope_item')
# T05、WP01 和原 WP05 恢复演练仍使用上面的七表集合及各自封存的 DDL。
CURRENT_REFERENCE = (*REFERENCE, 'reference_grant_operation')
IMAGE = 'mysql:8.4.13'
DB = 't04run'
LOGIN = 'qa.first'
PERMISSION = ('permission_definition', 'permission_role', 'permission_role_permission',
              'permission_subject_role', 'permission_audit', 'permission_write_lock')
RUNTIME = {
    'user_account': 'SELECT, INSERT, UPDATE', 'user_credential': 'SELECT, INSERT, UPDATE',
    'user_bootstrap': 'SELECT', 'auth_session': 'SELECT, INSERT, UPDATE',
    'auth_refresh_token': 'SELECT, INSERT, UPDATE', 'auth_login_attempt': 'SELECT, INSERT, UPDATE, DELETE',
    'auth_audit': 'SELECT, INSERT', 'permission_definition': 'SELECT',
    'permission_role': 'SELECT, INSERT, UPDATE', 'permission_role_permission': 'SELECT, INSERT, DELETE',
    'permission_subject_role': 'SELECT, INSERT, DELETE', 'permission_write_lock': 'SELECT',
    'permission_audit': 'INSERT, SELECT',
    'organization_unit': 'SELECT, INSERT, UPDATE', 'organization_write_lock': 'SELECT, INSERT',
    'organization_position': 'SELECT', 'organization_assignment': 'SELECT',
    'organization_audit': 'SELECT, INSERT', 'audit_event': 'SELECT, INSERT',
}


class Lab(Instance):
    # 重启、兼容、实库 IT 和规模对照保留双库。独立业务批次可只建自己的新装库。
    schemas = (DB, 't04matrix')

    def before_create(self, label):
        """需跨进程恢复的调用方可在创建前持久化非秘密归属。失败时不创建容器。"""

    def sql(self, statement, schema=None, role='root'):
        args = ['docker', 'exec', '-i', '-e', 'MYSQL_PWD', self.s['container'], 'mysql',
                '--batch', '--skip-force', '--skip-reconnect', '--skip-column-names',
                '--protocol=TCP', '-h127.0.0.1', '--default-character-set=utf8mb4', '-u' + role]
        if schema:
            args.append(schema)
        return subprocess.run(args, input=statement, text=isinstance(statement, str), capture_output=True,
                              env={**os.environ, 'MYSQL_PWD': self.s[role]}, timeout=90)

    def start_lab(self, offset=None):
        """只在新建容器的服务端指定测试偏移，应用连接保持原生默认行为。"""
        if offset is None:
            # 原有开户、管理验证在宿主 JVM 上运行。给临时实例选择同一时刻的本地偏移。
            local = datetime.now().astimezone().strftime('%z')
            check(re.fullmatch(r'[+-][0-9]{4}', local), '需要分钟精度的本地偏移')
            offset = local[:3] + ':' + local[3:]
        else:
            check(offset in ('+00:00', '+08:00', '+09:00'), '仅允许预定验证时区')
        check(not self.s, '创建验收实例需要新的工作目录')
        self.s = {key: secrets.token_hex(24) for key in ('root', 'runtime', 'bootstrap', 'deploy', 'first')}
        self.s['offset'] = offset
        self.s['label'] = secrets.token_hex(12)
        self.before_create(self.s['label'])
        self.s['first_id'] = 2000 + secrets.randbelow(100000)
        self.s['actor'] = 200000 + secrets.randbelow(100000)
        secret = self.work / 'root-pass'
        write_private(secret, self.s['root'])
        self.s['container'] = success(run(['docker', 'run', '--rm', '-d', '--pull=never',
            '--label', 'reference.t04=' + self.s['label'], '--tmpfs', '/var/lib/mysql',
            '-p', '127.0.0.1::3306', '--mount', f'type=bind,src={secret},dst=/run/secrets/mysql-root,readonly',
            '-e', 'MYSQL_ROOT_PASSWORD_FILE=/run/secrets/mysql-root', IMAGE,
            '--default-time-zone=' + offset]), '创建隔离 MySQL 容器')
        self.save()
        mapping = success(run(['docker', 'port', self.s['container'], '3306/tcp']), '读取映射端口')
        check(re.fullmatch(r'127\.0\.0\.1:\d+', mapping), '需要仅回环监听')
        self.s['port'] = int(mapping.split(':')[1])
        self.save()
        for _ in range(90):
            result = self.sql('SELECT VERSION()')
            if result.returncode == 0 and result.stdout.strip() == '8.4.13':
                break
            time.sleep(1)
        else:
            raise RuntimeError('目标版本 MySQL 尚未就绪')
        check(self.query('SELECT @@session.time_zone') == offset, '隔离库会话偏移与启动选项不一致')
        print('MySQL 初始会话', offset)
        for role in ('runtime', 'bootstrap', 'deploy'):
            self.query(f"CREATE USER '{role}'@'%' IDENTIFIED BY '{self.s[role]}'")
        (self.work / 'keys').mkdir(mode=0o700)
        generate_keys(self.work / 'keys')
        approval = self.work / 'deployment'
        approval.mkdir(mode=0o700)
        write_private(approval / 'approval.properties',
                      f"actorId={self.s['actor']}\napprovalId=T04-LAB\nusername={LOGIN}\nnickname=验收账户\n", 0o400)
        write_private(self.work / 'browser-input.json', json.dumps({'username': LOGIN, 'password': self.s['first']}))
        for role in ('runtime', 'bootstrap'):
            env = self.env(self.schemas[0], role)
            shell_env(self.work / (role + '.env'), env)
        print(f'MySQL 8.4.13 ready. loopback port={self.s["port"]}', flush=True)

    def assert_lab(self):
        label = success(run(['docker', 'inspect', '--format', '{{ index .Config.Labels "reference.t04" }}',
                             self.s['container']]), '核对独占容器标签')
        check(label == self.s['label'] and re.fullmatch('[0-9a-f]{24}', label), '拒绝操作外部实例')

    def url(self, db):
        check(db in {DB, 't04matrix'}, '未知的测试库')
        return f"jdbc:mysql://127.0.0.1:{self.s['port']}/{db}?sslMode=DISABLED&allowPublicKeyRetrieval=true"

    def env(self, db, role):
        values = super().env(db, role)
        values.update(PLATFORM_AUTH_ACCESS_TTL='20m', PLATFORM_AUTH_ISSUER='reference-t04',
                      PLATFORM_AUTH_AUDIENCE='reference-t04-browser')
        return values

    @staticmethod
    def delivery_scripts(delivery):
        header = "order\tmodule\tversion\tsource\tresource\toutput\tsha256"
        meta, data = (delivery / 'manifest.txt').read_text().split(header + '\n')
        check('application=com.platform.reference:reference-server:0.1.0-SNAPSHOT' in meta.splitlines()
              and 'modules=' + ','.join(MODULES) in meta.splitlines(), '需要 L3 当前实际装配')
        rows = list(csv.DictReader([header, *data.splitlines()], delimiter='\t'))
        check([r['module'] for r in rows] == list(MODULES), '交付清单应为实际装配的五项能力，各一份完整 SQL')
        modes = [line for line in meta.splitlines() if line.startswith('mode=')]
        # 无模式的旧清单仅供配套历史夹具按原文件名、原版本和摘要复验。
        legacy = not modes
        check(legacy or modes == ['mode=install'], '新装需要 --mode install，不能将 full 或 upgrade 当成新装')
        scripts = []
        for i, row in enumerate(rows, 1):
            module = row['module']
            source = f"com.platform:capability-{module}-starter:0.2.0-SNAPSHOT"
            name = Path(row['resource']).name
            if legacy:
                check(row['version'] == '1' and re.fullmatch(r'V1__[a-z0-9_]+[.]sql', name), '旧版完整脚本不符')
            else:
                version = row['version']
                check(re.fullmatch(r'0|[1-9][0-9]*', version) and name == f'{module}_latest_V{version}.sql'
                      and f'{module}.target=V{version}' in meta.splitlines(), '模块完整 SQL 与版本不符')
            check(row['order'] == str(i) and row['source'] == source and
                  row['resource'] == f'db/platform/{module}/{name}' and
                  row['output'] == f"{i:02d}-{module}/{name}",
                  'SQL 来源或路径不符')
            data = (delivery / row['output']).read_bytes()
            check(hashlib.sha256(data).hexdigest() == row['sha256'], 'SQL 完整性不符')
            scripts.append((row['output'], data))
        expected_hashes = [f"{row['sha256']}  {row['output']}" for row in rows]
        if not legacy:
            target = (delivery / 'db-version.properties').read_bytes()
            check(target == ''.join(f"{r['module']}=V{r['version']}\n" for r in rows).encode(),
                  '目标版本清单与本次新装不符')
            expected_hashes.append(f"{hashlib.sha256(target).hexdigest()}  db-version.properties")
        check((delivery / 'checksums.sha256').read_text().splitlines() == expected_hashes,
              '清单与 checksums.sha256 不符')
        return scripts

    def provision(self, delivery, *, ddl=DDL):
        scripts = self.delivery_scripts(delivery)
        expected = CURRENT_REFERENCE if ddl in (DDL, WP05R_DDL) else REFERENCE
        for db in self.schemas:
            self.query(f'CREATE DATABASE {db}')
            for file, data in scripts:
                success(self.sql(data, db), '部署 ' + file)
            check(set(self.query('SHOW TABLES', db).splitlines()) == set(RUNTIME), '表清单不符')
            self.query(f"ALTER TABLE user_account AUTO_INCREMENT={self.s['first_id']}", db)
            success(self.sql(ddl.read_bytes(), db), '部署参考应用自有表')
            check(set(self.query('SHOW TABLES', db).splitlines()) == set(RUNTIME) | set(expected), 'L3 表清单不符')
            # 仅合并同库、同身份、无中间观察的授权。mysql --skip-force 首错即停，禁止重放。
            self.query(';\n'.join(initial_grants(db)) + ';')
        print(f'{self.schemas} 各部署五份能力完整 SQL 和参考应用 V001，分别含 19 张平台表、{len(expected)} 张应用表。')

    def boot(self, jar, db):
        values = self.env(db, 'bootstrap')
        result = subprocess.run([self.java, '-jar', str(jar.resolve()), '--bootstrap-admin'],
                                cwd=self.work, env={**os.environ, **values},
                                input=self.s['first']+'\n', text=True, capture_output=True, timeout=90)
        success(result, '正式制品首次开户')
        check(self.query('SELECT first_user_id,closed_by FROM user_bootstrap WHERE id=1', db)
              == f"{self.s['first_id']}\t{self.s['actor']}", '开户实际 ID 或主体不符')
        print(f"{db}: bootstrap jar sha256={hashlib.sha256(jar.read_bytes()).hexdigest()}, "
              f"first id={self.s['first_id']}, actor={self.s['actor']}")

    def initialize(self, db):
        return self.sql(INIT.read_text(), db, 'deploy')


def initial_grants(db):
    yield f'GRANT SELECT, INSERT ON {db}.reference_permission_policy TO deploy'
    yield f'GRANT SELECT, INSERT ON {db}.reference_warehouse_scope TO deploy'
    yield f'GRANT SELECT (user_id, deleted) ON {db}.user_credential TO deploy'
    yield f'GRANT SELECT (id, status, eligibility_version, deleted) ON {db}.user_account TO deploy'
    for table in ('user_bootstrap', 'permission_write_lock'):
        yield f'GRANT SELECT ON {db}.{table} TO deploy'
    yield f'GRANT UPDATE (id) ON {db}.permission_write_lock TO deploy'
    # 目录查询带 FOR UPDATE。使用数据库级锁表权限避免授予目录定义写权限。
    yield f'GRANT LOCK TABLES ON {db}.* TO runtime'
    for table in PERMISSION[:4]:
        yield f'GRANT SELECT, INSERT ON {db}.{table} TO deploy'
    for table in ('user_account', 'user_credential'):
        yield f'GRANT SELECT, INSERT ON {db}.{table} TO bootstrap'
    yield f'GRANT SELECT, UPDATE ON {db}.user_bootstrap TO bootstrap'
    for table, rights in RUNTIME.items():
        yield f'GRANT {rights} ON {db}.{table} TO runtime'


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('start', 'provision', 'matrix', 'bootstrap', 'initialize', 'stop'),
                        help='创建实例、部署结构、验证矩阵、正式开户、首次授予权限或回收本次实例')
    parser.add_argument('work', nargs='?', type=Path)
    parser.add_argument('input', nargs='?', type=Path)
    args = parser.parse_args()
    if args.action != 'start' and args.work is None:
        parser.error('请提供 start 输出的私有临时目录')
    if args.action in ('provision', 'matrix', 'bootstrap') and args.input is None:
        parser.error('provision 需要 SQL 交付目录，matrix/ bootstrap 需要 server JAR')
    if args.action == 'start':
        work = Path(tempfile.mkdtemp(prefix='reference-t04-mysql-'))
        print('private work:', work, flush=True)
        Lab(work).start_lab()
        return
    lab = Lab(args.work)
    lab.assert_lab()
    if args.action == 'stop':
        check(lab.work.parent == Path(tempfile.gettempdir()).resolve()
              and lab.work.name.startswith('reference-t04-mysql-'), '拒绝清理非本轮临时目录')
        success(run(['docker', 'stop', lab.s['container']]), '停止本轮独占容器')
        shutil.rmtree(lab.work)
        print('本轮独占容器及私有测试输入已清理')
        return
    if args.action == 'provision':
        lab.provision(args.input.resolve())
    if args.action == 'bootstrap':
        lab.boot(args.input, DB)
    if args.action == 'initialize':
        from t04_r03_sql import initialize, audit_schema
        initialize(lab, DB)
        audit_schema(lab, DB)
        for role in ('bootstrap', 'deploy'):
            lab.query(f"ALTER USER '{role}'@'%' ACCOUNT LOCK")
            denied = lab.sql('SELECT 1', DB, role)
            check(denied.returncode != 0 and '3118' in denied.stderr, '部署专用账号应已锁定')
        (lab.work / 'deployment' / 'approval.properties').unlink()
        print('bootstrap and deploy accounts locked (3118); temporary approval removed')
    if args.action == 'matrix':
        from t04_mysql_matrix import verify
        verify(lab, args.input)


if __name__ == '__main__':
    main()
