"""仅在独占 Docker 网络和本轮 MySQL 内验证跨容器 TLS。证书、秘密和探针不进入交付包。"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import secrets
import tempfile
import zipfile

from bootstrap_tool import COMMITTED, EMPTY, OTHER, Terminal, interact, state
from t04_mysql import DB, Lab, check, run, success

HOST = 'mysql.customer.test'
STORE = '/private CA.jks'


def docker(*args):
    return success(run(['docker', *args]), '隔离容器操作 ' + args[0])


def configure_tls(db, ip, password):
    """给一次性 MySQL 的 tmpfs 安装测试 CA 签发的短期证书。只暴露匹配的 DNS 和 IP。"""
    db.assert_lab()
    work = db.work
    flags = ['-newkey', 'rsa:2048', '-noenc', '-sha256']
    success(run(['openssl', 'req', '-x509', *flags, '-subj', '/CN=R01 test CA', '-days', '2',
                 '-addext', 'basicConstraints=critical,CA:TRUE', '-keyout', 'ca.key', '-out', 'ca.pem'],
                cwd=work), '测试 CA')
    success(run(['openssl', 'req', *flags, '-subj', '/CN=' + HOST, '-keyout', 'server-key.pem',
                 '-out', 'request'], cwd=work), '隔离库证书申请')
    (work / 'san').write_text(f'subjectAltName=DNS:{HOST},IP:{ip}\nextendedKeyUsage=serverAuth\n')
    success(run(['openssl', 'x509', '-req', '-in', 'request', '-CA', 'ca.pem', '-CAkey', 'ca.key',
                 '-CAcreateserial', '-days', '2', '-extfile', 'san', '-out', 'server-cert.pem'],
                cwd=work), '测试服务器证书')
    success(run(['keytool', '-importcert', '-noprompt', '-storetype', 'JKS', '-keystore', 'trust.jks',
                 '-file', 'ca.pem', '-storepass:env', 'TEST_PASS'], env=dict(os.environ, TEST_PASS=password),
                cwd=work), '测试 JKS')
    container = db.s['container']
    check(db.query('SELECT @@ssl_ca,@@ssl_cert,@@ssl_key') == 'ca.pem\tserver-cert.pem\tserver-key.pem', '非预期 TLS 文件')
    for name in ('ca.pem', 'server-cert.pem', 'server-key.pem'):
        path = '/var/lib/mysql/' + name
        # 直接写入正在运行的 tmpfs，docker cp 在部分 Desktop 版本写入下层文件系统。
        result = run(['docker', 'exec', '-i', container, 'tee', path], data=(work / name).read_text())
        check(result.returncode == 0, '投递隔离库证书')
        check(docker('exec', container, 'sha256sum', path).split()[0] ==
              hashlib.sha256((work / name).read_bytes()).hexdigest(), 'TLS 文件不符')
        docker('exec', container, 'chown', 'mysql:mysql', path)
        docker('exec', container, 'chmod', '400', path)
    db.query("ALTER INSTANCE RELOAD TLS; ALTER USER 'bootstrap'@'%' REQUIRE SSL")

    handshake = run(['openssl', 's_client', '-starttls', 'mysql', '-connect',
                     '127.0.0.1:' + str(db.s['port']), '-verify_return_error', '-CAfile', work / 'ca.pem'])
    print('OpenSSL TLS:', handshake.returncode, [line for line in handshake.stderr.splitlines()
                                                if line.startswith(('depth=', 'verify error'))])
    check(handshake.returncode == 0, '独立 TLS 证书核对')


def profile_copy(jar, dest):
    """注入一个真实生效的环境标识、相互冲突的配置、启动断言和禁止导入负例。"""
    root = 'BOOT-INF/classes/'
    listener = 'com.platform.reference.iam.bootstrap.ProfileFixture'
    probe = listener.replace('.', '/') + '.class'
    with zipfile.ZipFile(jar) as source, zipfile.ZipFile(dest, 'w') as target:
        for entry in source.infolist():
            target.writestr(entry, source.read(entry))
        target.write(jar.parent / 'test-classes' / probe, root + probe)
        target.writestr(root + 'META-INF/spring.factories',
                        'org.springframework.context.ApplicationListener=' + listener + '\n')
        target.writestr(root + 'application-customer-a.yml', """
reference.fixture: selected
spring:
  main.web-application-type: servlet
  sql.init.mode: always
  flyway.enabled: true
  liquibase.enabled: true
  datasource:
    url: jdbc:mysql://127.0.0.1:1/wrong
    username: wrong
    jndi-name: java:comp/env/wrong
    hikari:
      jdbc-url: jdbc:mysql://127.0.0.1:2/other
      username: wrong
      connection-init-sql: invalid
      data-source-properties:
        sslMode: DISABLED
platform:
  auth.enabled: true
  permission.enabled: true
  user.bootstrap-enabled: false
""")
        target.writestr(root + 'schema.sql', 'INVALID SQL MUST NOT RUN')
        target.writestr(root + 'application-blocked.properties',
                        'spring.config.import=optional:file:/must-not-load.properties\n')


def exercise(db, cli, tty, password, ip, worker):
    values = (db.s['bootstrap'], password, db.s['first'])

    def safe(output):
        check(all(secret not in output for secret in values), '输出泄漏')

    def probe(host, expected, secret=None):
        cmd = cli + ['--check-db', '--host', host, '--database', DB, '--user', 'bootstrap']
        data = values[0] + '\n'
        if secret:
            cmd += ['--trust-store', STORE]
            data += secret + '\n'
        result = run(cmd, data=data)
        safe(result.stdout + result.stderr)
        if secret:
            check(secret not in result.stdout + result.stderr, '信任密码泄漏')
        actual = json.loads(result.stdout)
        check(actual['code'] == expected and actual['success'] == (expected == 'DB_CHECK_OK')
              and result.returncode == (0 if actual['success'] else 2) and not result.stderr,
              '预检预期 ' + expected + ' 实际 ' + actual['code'])
        print('远程', 'IP' if host == ip else 'DNS', expected)

    probe(HOST, 'DB_CERT_UNTRUSTED')
    probe(HOST, 'DB_TRUST_INVALID', secrets.token_hex(12))
    probe(ip, 'DB_CHECK_OK', password)
    probe(HOST, 'DB_CHECK_OK', password)
    probe('other.customer.test', 'DB_IDENTITY_FAILED', password)

    def submit(profile, jar):
        cmd = cli + ['--non-interactive', '--confirm', '--jar', jar, '--profile', profile, '--host', HOST,
                     '--database', OTHER, '--user', 'bootstrap', '--trust-store', STORE,
                     '--approval-dir', '/deployment', '--keys', 'skip']
        result = run(cmd, data='\n'.join(values) + '\n', timeout=150)
        safe(result.stdout + result.stderr)
        return result

    blocked = submit('blocked', '/fixture.jar')
    check(blocked.returncode == 5 and 'REFERENCE_BOOTSTRAP_FAILED' in blocked.stderr
          and state(db, OTHER) == EMPTY, '未拒绝配置导入或终态有变')
    check('请核对开户环境及配置来源' in blocked.stderr and 'REFERENCE_BOOTSTRAP_STAGE=' not in blocked.stderr,
          '配置拒绝未提供受控阶段指引')
    print('配置导入拒绝 5，0/0/0')

    def wizard(replace):
        with Terminal(tty + ['--jar', '/fixture.jar', '--profile', 'pre', '--host', 'other.customer.test']) as t:
            credentials = [('信任库密码（无回显）', password), ('数据库密码（无回显）', values[0]),
                           ('DB_CHECK_OK', None), ('1 初始化或复用', '3'), ('确认跳过', 'yes'), ('1 本机已有', '2')]
            account = [('首次账户密码（无回显）', values[2]), ('再次输入密码（无回显）', values[2])]
            interact(t, [('Spring Profile [pre]', ''), ('数据库地址 [other.customer.test]', ip),
                         ('数据库端口 [3306]', ''), ('数据库名 >', DB), ('开户专用账号 >', 'bootstrap'),
                         ('信任库 [JVM]', STORE), *credentials, ('批准目录 >', '/deployment'), *account,
                         ('Profile   pre', None), (ip + ':3306/' + DB, None), ('确认执行开户', ':b'),
                         ('1 本机已有', ':b'), ('1 初始化或复用', ':b'), ('Spring Profile [pre]', 'customer-a'),
                         ('数据库地址 [' + ip + ']', HOST), ('数据库端口 [3306]', ''), ('数据库名 [', ''),
                         ('开户专用账号 [', ''), ('信任库 [', ''), *credentials, ('批准目录 [', ''), *account,
                         ('Profile   customer-a', None), (HOST + ':3306/' + DB, None),
                         ('TLS VERIFY_IDENTITY · 独立 JKS', None)])
            check(t.output.count(b'DB_CHECK_OK') == 2, '修改 Profile 和 Host 后未重新预检')
            if replace:
                docker('exec', worker, 'mv', '/replacement.jks', STORE)
            t.expect('确认执行开户', 'yes')
            try:
                t.expect('信任库已变化' if replace else 'approvalId=T04-LAB', timeout=90)
            except AssertionError:
                print('子进程拒绝', [word for word in ['正在调用应用', '信任库', 'REFERENCE_BOOTSTRAP_FAILED', '结果未知']
                                  if word.encode() in t.output])
                raise
            output = t.finish(2 if replace else 0)
            safe(output)
            if replace:
                check('正在调用应用' not in output and state(db) == EMPTY, '替换信任库后启动应用')
            else:
                check('首次账户已创建' in output and state(db) == COMMITTED, '跨容器开户失败')

    wizard(True)
    print('同内容不同 inode 的信任库拒绝 2，0/0/0')
    wizard(False)
    docker('exec', worker, 'test', '-f', '/tmp/profile-ready')
    check(db.query('SELECT a.id,closed_by FROM user_bootstrap b JOIN user_account a ON b.first_user_id=a.id '
                   'JOIN user_credential c ON c.user_id=a.id WHERE closed_at IS NOT NULL', DB)
          == f"{db.s['first_id']}\t{db.s['actor']}", '真实门闩及审计绑定异常')
    check(state(db, OTHER) == EMPTY, '错误目标发生写入')
    print('customer-a 有效，非 Web，无 Auth/Permission/SQL 初始化，实际池及门闩绑定通过 1/1/1')
    result = submit('prod', '/original.jar')
    check(result.returncode == 0 and 'approvalId=T04-LAB' in result.stderr and state(db, OTHER) == COMMITTED,
          f'原始制品跨容器开户失败 {result.returncode}')
    check(submit('prod', '/original.jar').returncode == 4 and state(db, OTHER) == COMMITTED, '重复开户未拒绝')
    print('原始 JAR 跨容器非交互 prod 开户 0，重复 4，1/1/1')


def verify(args):
    os.umask(0o077)
    with tempfile.TemporaryDirectory(prefix='bjr-lab-') as temp:
        db = Lab(temp)
        network = worker = None
        try:
            db.start_lab()
            db.assert_lab()
            db.provision(args.delivery)
            network = docker('network', 'create', '--internal', 'bjr-' + secrets.token_hex(10))
            docker('network', 'connect', '--alias', HOST, '--alias', 'other.customer.test', network, db.s['container'])
            ip = docker('network', 'inspect', '--format',
                        '{{range .Containers}}{{.IPv4Address}}{{end}}', network).split('/')[0]
            password = secrets.token_hex(24)
            configure_tls(db, ip, password)
            profile_copy(args.jar, db.work / 'fixture.jar')
            worker = docker('run', '--rm', '-d', '--network', network, '--pull=never', '--entrypoint', 'sleep',
                            'eclipse-temurin:17-jre', '600')
            for path, dest in [(args.jar, '/original.jar'), (args.tool, '/tool.jar'),
                               (db.work / 'fixture.jar', '/fixture.jar'), (db.work / 'deployment', '/deployment'),
                               (db.work / 'trust.jks', STORE), (db.work / 'trust.jks', '/replacement.jks')]:
                docker('cp', path, worker + ':' + dest)
            docker('exec', worker, 'chown', '0:0', '/deployment', '/deployment/approval.properties',
                   STORE, '/replacement.jks')
            docker('exec', worker, 'chmod', '700', '/deployment')
            docker('exec', worker, 'chmod', '400', STORE, '/replacement.jks', '/deployment/approval.properties')
            java = [worker, 'java', '-Duser.timezone=GMT' + db.s['offset'], '-jar', '/tool.jar']
            exercise(db, ['docker', 'exec', '-i'] + java, ['docker', 'exec', '-it', '-e', 'TERM=xterm-256color'] + java,
                     password, ip, worker)
        finally:
            if worker:
                docker('stop', '-t', '1', worker)
            if db.s.get('container'):
                db.assert_lab()
                docker('stop', db.s['container'])
            if network:
                docker('network', 'rm', network)
            print('本轮远程验证容器及网络已回收')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ('delivery', 'jar', 'tool'):
        parser.add_argument(field, type=lambda path: Path(path).resolve(strict=True))
    verify(parser.parse_args())
