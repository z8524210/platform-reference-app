"""只使用本轮创建的 T04 隔离 MySQL 和测试密钥。生产 JAR 不依赖 Python、源码或虚拟环境。"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import zipfile

from t03_http import server
from t04_r02 import Browser, CONTEXT
from urllib.request import HTTPCookieProcessor
from t04_mysql import APP, DB, IMAGE, LOGIN, Lab, check, run, success, write_private
from t04_r03_sql import DML, UPGRADE, audit_schema

sys.path.insert(0, str(APP / 'bootstrap-tool/tests'))
from terminal import Terminal

OTHER = 't04matrix'
EMPTY = '0\t0\t0'
COMMITTED = '1\t1\t1'


def state(db, name=DB):
    db.assert_lab()
    return db.query("SELECT (SELECT COUNT(*) FROM user_account), (SELECT COUNT(*) FROM user_credential), "
                    "COUNT(first_user_id) FROM user_bootstrap", name)


def probe(cli, port, name, password, expected, user="bootstrap", host="127.0.0.1"):
    result = run(cli + ['--check-db', '--host', host, '--port', str(port), '--database', name, '--user', user],
                 cwd='/', data=password + '\n', timeout=22)
    check(not result.stderr and password not in result.stdout, '预检额外输出或泄漏')
    payload = json.loads(result.stdout)
    check(set(payload) == {'success', 'message', 'code'} and payload['code'] == expected
          and payload['success'] is (expected == 'DB_CHECK_OK')
          and result.returncode == (0 if payload['success'] else 2), '预检实际返回 ' + payload['code'])
    print(expected, flush=True)


def preflight(db, cli):
    db.assert_lab()
    port, password = db.s['port'], db.s['bootstrap']
    check(db.query("SELECT plugin FROM mysql.user WHERE user='bootstrap'") == 'caching_sha2_password', '认证插件')
    db.query("ALTER USER 'bootstrap'@'%' REQUIRE SSL")
    probe(cli, port, DB, password, 'DB_CHECK_OK')
    probe(cli, port, DB, secrets.token_hex(20), 'DB_AUTH_FAILED')
    # 仅允许文档专用网段的临时账号。真实回环转发来源不匹配时必须拒绝。
    limited = secrets.token_hex(24)
    db.query(f"CREATE USER 'limited'@'192.0.2.1' IDENTIFIED BY '{limited}'")
    probe(cli, port, DB, limited, 'DB_AUTH_FAILED', 'limited')
    probe(cli, port, 'mysql', password, 'DB_ACCESS_DENIED')
    db.query('GRANT SELECT ON bstabsent.* TO bootstrap')
    probe(cli, port, 'bstabsent', password, 'DB_NOT_FOUND')
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        closed = sock.getsockname()[1]
    probe(cli, closed, DB, secrets.token_hex(20), 'DB_CONNECTION_FAILED')
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        sock.listen()
        probe(cli, sock.getsockname()[1], DB, secrets.token_hex(20), 'DB_CONNECTION_TIMEOUT')


def no_tls(cli, work):
    """与正式夹具分开，按容器 ID 和随机标签核对无 TLS 实例。"""
    label = secrets.token_hex(12)
    secret = work / 'tls-root'
    password = secrets.token_hex(24)
    write_private(secret, password)
    instance = success(run(['docker', 'run', '--rm', '-d', '--pull=never', '--label', 'bj.tls=' + label,
                            '--tmpfs', '/var/lib/mysql', '-p', '127.0.0.1::3306',
                            '--mount', f'type=bind,src={secret},dst=/run/secrets/mysql-root,readonly',
                            '-e', 'MYSQL_ROOT_PASSWORD_FILE=/run/secrets/mysql-root', IMAGE,
                            '--tls-version=']), '创建 TLS 负例')
    try:
        check(success(run(['docker', 'inspect', '--format', '{{ index .Config.Labels "bj.tls" }}', instance]),
                      '核对标签') == label, '非本轮容器')
        port = success(run(['docker', 'port', instance, '3306/tcp']), '映射')
        check(port.startswith('127.0.0.1:'), '非回环')
        for _ in range(90):
            result = run(['docker', 'exec', '-i', '-e', 'MYSQL_PWD', instance, 'mysql', '-Ns', '-uroot'],
                         env={**os.environ, 'MYSQL_PWD': password},
                         data="SELECT @@port,@@tls_version,@@skip_networking;")
            if result.returncode == 0 and result.stdout.strip() == '3306\t\t0':
                break
            time.sleep(1)
        else:
            raise RuntimeError('未确认 TLS 禁用')
        for host in ('127.0.0.1', 'localhost'):
            probe(cli, int(port.split(':')[1]), DB, secrets.token_hex(20), 'DB_TLS_FAILED', host=host)
    finally:
        success(run(['docker', 'stop', instance]), '回收 TLS 负例')


def interact(t, steps):
    for label, answer in steps:
        t.expect(label, answer, timeout=35 if 'USER_' in label else 16)


def navigation(db, cli, jar):
    key_dir = db.work / '取消后 保留'
    with Terminal(cli + ['--jar', jar], cwd='/') as t:
        interact(t, [('Spring Profile [local]', ''), ('数据库地址 [127.0.0.1]', ''), ('数据库端口', ':h'), ('数据库端口', str(db.s['port'])), ('数据库名 >', DB),
                     ('开户专用账号 >', 'bootstrap'), ('数据库密码（无回显）', db.s['bootstrap']),
                     ('1 初始化或复用', '3'), ('确认跳过', ''), ('1 初始化或复用', '3'), ('确认跳过', 'yes'),
                     ('1 本机已有', ':b'), ('1 初始化或复用', ':b'),
                     ('Spring Profile [local]', 'customer-a'), ('数据库地址 [127.0.0.1]', ''), ('数据库端口', ''),
                     ('数据库名 [', 'mysql'), ('开户专用账号 [', ''), ('数据库密码（无回显）', db.s['bootstrap']),
                     ('DB_ACCESS_DENIED', None), ('1 重输密码', '4'), ('数据库名 [', DB),
                     ('数据库密码（无回显）', db.s['bootstrap']), ('1 初始化或复用', '1'),
                     ('密钥目录 >', str(key_dir)), ('确认调用 init', 'yes'), ('1 本机已有', ':q')])
        output = t.finish(3)
    check(output.count('DB_CHECK_OK') == 2 and db.s['bootstrap'] not in output, '预检未失效或泄漏')
    check((key_dir / 'keys.properties').is_file() and state(db) == EMPTY, '取消时资源错误')
    before = (key_dir / 'keys.properties').read_bytes()
    with Terminal(cli + ['--jar', jar], cwd='/') as t:
        interact(t, [('Spring Profile [local]', ''), ('数据库地址 [127.0.0.1]', ''), ('数据库端口', '65536'),
                     ('端口范围', None), ('Spring Profile [local]', ''), ('数据库地址 [127.0.0.1]', ''),
                     ('数据库端口 [65536]', str(db.s['port'])),
                     ('数据库名 >', DB), ('开户专用账号 >', 'bootstrap'), ('数据库密码（无回显）', db.s['bootstrap']),
                     ('1 初始化或复用', '1'), ('密钥目录 >', str(key_dir)), ('确认调用 init', 'yes'), ('1 本机已有', '2'),
                     ('批准目录 >', str(db.work / 'deployment')), ('首次账户密码（无回显）', ':q'),
                     ('再次输入密码（无回显）', 'a' * 1600), ('两次密码不一致', None),
                     ('首次账户密码（无回显）', db.s['first']), ('再次输入密码（无回显）', db.s['first']),
                     ('确认执行开户', '')])
        output = t.finish(3)
    check('a' * 10 not in output and db.s['first'] not in output and db.s['bootstrap'] not in output
          and state(db) == EMPTY and '正在调用应用' not in output, '回车误执行或长密码泄漏')
    check(before == (key_dir / 'keys.properties').read_bytes(), '复用不应改变已安装清单')
    print('PTY help/back, changed target, recheck, cancel, init/reuse, long secret, default cancel PASS', flush=True)


def wizard(db, cli, jar):
    key_dir = db.work / '开户 密钥'
    short, wrong = secrets.token_hex(5), secrets.token_hex(18)
    password = '  双引号"\\' + db.s['first'] + '  '
    db.s['first'] = password
    with Terminal(cli, cwd=jar.parent) as t:
        interact(t, [('应用 JAR 路径 >', '\x7f北区\t'), ('Spring Profile [local]', ''),
                     ('数据库地址 [127.0.0.1]', ''), ('数据库端口 [3306]', str(db.s['port'])),
                     ('数据库名 >', DB), ('开户专用账号 >', 'bootstrap'), ('数据库密码（无回显）', wrong),
                     ('DB_AUTH_FAILED', None), ('1 重输密码', '1'), ('数据库密码（无回显）', db.s['bootstrap']),
                     ('DB_CHECK_OK', None), ('1 初始化或复用', '1'), ('密钥目录 >', str(key_dir)),
                     ('确认调用 init', 'yes'), ('1 本机已有', '1'), ('确认已获得', 'yes'),
                     ('部署主体 ID >', str(db.s['actor'])), ('审批编号 >', 'BST-QA'), ('登录名 >', LOGIN),
                     ('显示名 >', '\x7f错误\x7f\x7f开验\x1b[D户\x1b[C证=:\\#'),
                     ('首次账户密码（无回显）', short), ('再次输入密码（无回显）', wrong),
                     ('两次密码不一致', None), ('首次账户密码（无回显）', short), ('再次输入密码（无回显）', short),
                     ('显示名「开户验证=:\\#」', None), ('确认执行开户', 'path'), ('确认执行开户', 'yes'),
                     ('USER_PASSWORD_TOO_SHORT', None)])
        check(state(db) == EMPTY, '密码拒绝改变数据')
        interact(t, [('确认授权仍有效', 'yes'), ('首次账户密码（无回显）', password),
                     ('再次输入密码（无回显）', password), ('确认执行开户', 'yes'), ('本轮临时授权已清理', None)])
        output = t.finish(0)
    check(all(value not in output for value in (password, short, wrong, db.s['bootstrap'], password[6:-2])), 'PTY 泄漏')
    check('首次账户已创建' in output and 'approvalId=BST-QA' in output, '缺少绑定回执')
    check(state(db) == COMMITTED, '首次开户终态错误')
    check(db.query("SELECT a.id,closed_by FROM user_bootstrap b JOIN user_account a ON b.first_user_id=a.id "
                   "JOIN user_credential c ON c.user_id=a.id WHERE closed_at IS NOT NULL", DB)
          == f"{db.s['first_id']}\t{db.s['actor']}", '账户、凭据、门闩未绑定')
    print('PTY Tab/中文/Backspace/方向键/密码不一致/短密码 0/0/0 → 1/1/1，已核对审批和审计主体', flush=True)
    return key_dir


def options(db, jar, schema, port=None):
    return ['--non-interactive', '--confirm', '--jar', jar, '--profile', 'local', '--host', '127.0.0.1',
            '--port', str(port or db.s['port']), '--database', schema, '--user', 'bootstrap',
            '--approval-dir', '/deployment' if port else db.work / 'deployment']


def payload(db):
    return db.s['bootstrap'] + '\n' + db.s['first'] + '\n'


def batch(db, cli, jar, key_dir):
    approval = db.work / 'deployment/approval.properties'
    original = approval.read_bytes()
    env = dict(os.environ, SPRING_DATASOURCE_URL='jdbc:mysql://127.0.0.1:1/wrong', SPRING_PROFILES_ACTIVE='invalid',
               JAVA_TOOL_OPTIONS='-Dbst=invalid', SPRING_APPLICATION_JSON='{"spring":{"datasource":{"url":"invalid"}}}')

    def invoke(skip=True):
        args = cli + options(db, jar, OTHER) + ['--keys']
        args += ['skip'] if skip else ['check', '--key-dir', key_dir]
        result = run(args, cwd='/', env=env, data=payload(db), timeout=150)
        output = result.stdout + result.stderr
        check(all(value not in output for value in (db.s['bootstrap'], db.s['first'])), '非交互输出泄漏')
        return result.returncode, output

    approval.chmod(0o600)
    check(invoke()[0] == 2, '错误权限')
    approval.write_bytes(b'actorId=0\n')
    approval.chmod(0o400)
    check(invoke()[0] == 2, '错误字段')
    approval.unlink()
    check(invoke()[0] == 2, '缺批准文件')
    approval.write_bytes(original)
    approval.chmod(0o400)
    check(state(db, OTHER) == EMPTY, '错误审批写入')
    db.query(f'REVOKE INSERT ON {OTHER}.user_credential FROM bootstrap')
    try:
        code, output = invoke()
        check(code == 5 and '结果未知' in output and state(db, OTHER) == EMPTY, '凭据写入失败未回滚')
    finally:
        db.query(f'GRANT INSERT ON {OTHER}.user_credential TO bootstrap')
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(invoke, [True, True]))
    check(sorted(code for code, _ in results) == [0, 4] and state(db, OTHER) == COMMITTED, '并发开户终态')
    check(all('[SKIP]' in text and '正常启动前' in text for _, text in results), '跳过密钥提示')
    code, text = invoke(False)
    check(code == 4 and 'USER_BOOTSTRAP_CLOSED' in text, '关闭门闩未拒绝重复开户')
    check(approval.read_bytes() == original and approval.stat().st_mode & 0o777 == 0o400, '外部批准文件改变')
    check(state(db, OTHER) == COMMITTED, '重复开户改变数据')
    print('batch invalid/missing/mode/rollback=5 0/0/0; concurrent=0+4; check & repeat=4 1/1/1 PASS', flush=True)


def runtime(db, jar, keys):
    db.assert_lab()
    check(success(db.initialize(DB), 'V001').endswith('COMMITTED'), 'V001 回执')
    success(db.sql((UPGRADE / 'V002__permission_policy_schema.sql').read_text(), DB), 'V002')
    db.query(f'GRANT SELECT, INSERT ON {DB}.reference_permission_policy TO deploy;'
             f'GRANT SELECT ON {DB}.reference_permission_policy_audit TO deploy')
    receipt = success(db.sql(DML.read_text(), DB, 'deploy'), 'V003')
    check(receipt.startswith('COMMITTED') and receipt.endswith('2\t2\t16'), 'V003 回执')
    db.query(f'GRANT UPDATE (name,description,enabled,update_time,update_by) ON {DB}.permission_definition TO runtime;'
             f'GRANT SELECT,UPDATE (delegable,additional_sensitive,update_time,update_by) ON {DB}.reference_permission_policy TO runtime;'
             f'GRANT INSERT ON {DB}.reference_permission_policy_audit TO runtime')
    audit_schema(db, DB)
    success(db.sql((UPGRADE / 'V005__document_deployment_time.sql').read_bytes(), DB), 'V005')
    for role in ('bootstrap', 'deploy'):
        db.query(f"ALTER USER '{role}'@'%' ACCOUNT LOCK")
        denied = db.sql('SELECT 1', DB, role)
        check(denied.returncode != 0 and '3118' in denied.stderr, '临时身份未锁定')
    (db.work / 'deployment/approval.properties').unlink()
    for name in ('second', 'changed', 'reset'):
        db.s[name] = secrets.token_hex(20)
    with server(db, str(jar), DB, REFERENCE_AUTH_KEYS_DIRECTORY=str(keys)) as web:
        web.request('GET', '/api/auth/me', expected=401)
        # T04 同名 CSRF Cookie 在不同路径迁移，使用能区分路径的正式 T04 测试客户。
        browser = Browser(web, LOGIN, db.s['first'])
        cookies = next(h.cookiejar for h in browser.opener.handlers if isinstance(h, HTTPCookieProcessor))
        refresh = next(c for c in cookies if c.name == 'reference_refresh')
        check(refresh.path == '/api/auth' and not refresh.secure and not refresh.domain_specified
              and refresh.has_nonstandard_attr('HttpOnly') and refresh.get_nonstandard_attr('SameSite') == 'Strict'
              and not refresh.is_expired(), '本机刷新 Cookie 属性')
        web.secret_values.add(refresh.value)
        check(str(browser.call('GET', '/api/auth/me')['userId']) == str(db.s['first_id']), '在线身份不符')
        check(len(browser.call('GET', CONTEXT)['permissions']) == 16, '初始化后权限目录不符')
        browser.call('POST', '/api/auth/logout', expect=204)
        web.rejected_before_expiry(browser.token)
    print('V001–V005, locked=3118, anonymous=401 login=200 me=200 logout=204 revoked=401 PASS', flush=True)


def recovery(db, cli, jar, tool):
    """只在测试应用副本改入口，生产 JAR 不提供延时、清理故障或回执注入开关。"""
    path = 'com/platform/bootstrap/ReceiptFixture.class'
    fixture = db.work / 'lost.jar'
    with zipfile.ZipFile(jar) as source, zipfile.ZipFile(fixture, 'w') as dest:
        for entry in source.infolist():
            content = source.read(entry)
            if entry.filename == 'META-INF/MANIFEST.MF':
                content = content.replace(b'Main-Class: org.springframework.boot.loader.launch.JarLauncher',
                                          b'Main-Class: com.platform.bootstrap.ReceiptFixture')
            dest.writestr(entry, content)
        dest.write(tool.parent / 'test-classes' / path, path)
    args = cli + options(db, fixture, DB) + ['--keys', 'skip']
    marker = db.work / 'child'
    for sig in (signal.SIGINT, signal.SIGTERM):
        with subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
            proc.stdin.write(payload(db).encode())
            proc.stdin.close()
            for _ in range(300):
                if marker.exists() and marker.stat().st_size:
                    break
                time.sleep(.05)
            check(marker.exists(), '未观察到 Java 子进程')
            proc.send_signal(sig)
            code = proc.wait(timeout=15)
            check(code == 5 and '结果未知' in proc.stderr.read().decode(), f'中断返回 {code}')
            try:
                os.kill(int(marker.read_text()), 0)
            except ProcessLookupError:
                pass
            else:
                raise RuntimeError('Java 子进程仍在')
            marker.unlink()
        check(state(db) == EMPTY, '中断测试需要提交前状态')
    response = run(args, data=payload(db), timeout=150)
    check(response.returncode == 5 and '结果未知' in response.stderr, '丢失回执未停止')
    check(state(db) == COMMITTED, '丢失回执未实际提交')
    print('INT/TERM=5 child reaped 0/0/0; lost receipt=5 committed 1/1/1 PASS', flush=True)


def linux(db, tool, jar):
    """只复制 JAR 和本轮批准副本，容器网络共享隔离库回环，不挂载个人目录。"""
    db.assert_lab()
    worker = success(run(['docker', 'run', '--rm', '-d', '--network', 'container:' + db.s['container'],
                          '--pull=never', '--entrypoint', 'sleep', 'eclipse-temurin:17-jre', '600']), 'Linux 验收环境')
    try:
        def inside(*cmd):
            return success(run(['docker', 'exec', worker, *cmd]), cmd[0])
        for path, target in [(jar, '/app.jar'), (tool, '/tool.jar'), (db.work / 'deployment', '/deployment')]:
            success(run(['docker', 'cp', path, worker + ':' + target]), '复制验收输入')
        inside('chmod', '700', '/deployment')
        inside('chmod', '400', '/deployment/approval.properties')
        cli = ['/opt/java/openjdk/bin/java', '-Duser.timezone=GMT' + db.s['offset'], '-jar', '/tool.jar']
        args = ['docker', 'exec', '-i', '-e', 'PATH=/empty', worker] + cli + options(db, '/app.jar', OTHER, 3306)
        args += ['--keys', 'skip']
        inside('chown', '12345:12345', '/deployment', '/deployment/approval.properties')
        check(run(args, data=payload(db)).returncode == 2, '非本人审批未拒绝')
        inside('chown', '0:0', '/deployment', '/deployment/approval.properties')
        with Terminal(['docker', 'exec', '-it', '-e', 'TERM=xterm-256color', worker] + cli) as t:
            interact(t, [('应用 JAR 路径 >', '/app.jar'), ('Spring Profile [local]', ''),
                         ('数据库地址 [127.0.0.1]', ''), ('数据库端口 [3306]', ''), ('数据库名 >', '测\x7f' + OTHER),
                         ('开户专用账号 >', 'bootstrap'), ('数据库密码（无回显）', db.s['bootstrap']),
                         ('DB_CHECK_OK', None), ('1 初始化或复用', ':q')])
            check(db.s['bootstrap'] not in t.finish(3), 'Linux PTY 泄漏')
        result = run(args, data=payload(db), timeout=150)
        check(all(s not in result.stderr + result.stdout for s in (db.s['first'], db.s['bootstrap'])), 'Linux 泄漏')
        check(result.returncode == 0 and '[SKIP]' in result.stderr and state(db, OTHER) == COMMITTED,
              f'Linux 实际开户返回 {result.returncode}')
        print('Linux', inside('uname', '-m'), inside('java', '--version').splitlines()[0],
              'PTY + wrong owner + isolated batch SKIP 1/1/1 PASS', flush=True)
    finally:
        success(run(['docker', 'stop', '-t', '1', worker]), '回收 Linux 测试容器')


def verify(args):
    for name in list(os.environ):
        if name.startswith(('SPRING_', 'REFERENCE_', 'PLATFORM_')) or name in (
                'JAVA_TOOL_OPTIONS', '_JAVA_OPTIONS', 'JDK_JAVA_OPTIONS'):
            del os.environ[name]
    os.umask(0o077)
    with tempfile.TemporaryDirectory(prefix='bj-verify-') as tmp:
        db = Lab(tmp)
        copy = db.work / '独立 交付'
        copy.mkdir()
        tool = shutil.copyfile(args.tool, copy / '开户 助手.jar')
        jar = shutil.copyfile(args.jar, copy / '北区 应用.jar')
        cli = [db.java, '-jar', tool]
        try:
            db.start_lab()
            db.assert_lab()
            db.provision(args.delivery)
            if args.recovery:
                recovery(db, cli, jar, args.tool)
                if args.linux:
                    linux(db, tool, jar)
                keys = db.work / 'keys'
            else:
                preflight(db, cli)
                navigation(db, cli, jar)
                keys = wizard(db, cli, jar)
                batch(db, cli, jar, keys)
            runtime(db, jar, keys)
        finally:
            if db.s.get('container'):
                db.assert_lab()
                success(run(['docker', 'stop', db.s['container']]), '回收本轮 MySQL')
                print('本轮独享 MySQL 已回收')
        if not args.recovery:
            no_tls(cli, db.work)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ('delivery', 'jar', 'tool'):
        parser.add_argument(field, type=lambda path: Path(path).resolve(strict=True))
    parser.add_argument('--recovery', action='store_true', help='独立实例验证中断及丢回执')
    parser.add_argument('--linux', action='store_true', help='使用本机已有的 Linux JRE 镜像开户')
    args = parser.parse_args()
    if args.linux and not args.recovery:
        parser.error('--linux 需与 --recovery 同用')
    verify(args)
