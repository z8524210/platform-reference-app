#!/usr/bin/env python3
"""使用参考应用的 SQL 交付包初始化本脚本自建的临时 MySQL，验证开户与运行分权。"""
import argparse
import csv
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shlex
import shutil
import subprocess
import tempfile
import time

IMAGE = "mysql:8.4.13"
SCHEMAS = ("t03browser", "t03run")
TABLES = ("user_account", "user_credential", "user_bootstrap", "auth_session", "auth_refresh_token",
          "auth_login_attempt", "auth_audit")
ROLES = ("runtime", "bootstrap", "fixture")
LOGIN = "qa.first"
LOGIN2 = "qa.second"
ORIGIN = "http://127.0.0.1:5173"


def run(args, *, env=None, data="", timeout=90, cwd=None):
    """保留子进程输出供断言，失败时只报告不含敏感值的操作名和退出码。"""
    return subprocess.run(args, input=data, capture_output=True, text=True, timeout=timeout, cwd=cwd, env=env)


def check(condition, message):
    if not condition:
        raise RuntimeError(message)


def success(result, label):
    check(result.returncode == 0, f"{label} 退出码 {result.returncode}")
    return result.stdout.strip()


def write_private(path, data, mode=0o600):
    path.write_text(data, encoding="utf-8")
    path.chmod(mode)


def shell_env(path, values):
    write_private(path, "".join(f"export {key}={shlex.quote(value)}\n" for key, value in values.items()))


def generate_keys(keys):
    """签发所需的两个 DER 文件和只读清单只存在于拥有者私有的测试目录。"""
    # 临时 PEM 仅用于转换，生产包从未包含私钥。
    pem = keys / "transient.pem"
    success(run(["openssl", "genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:2048", "-out", pem]), "生成 RSA")
    success(run(["openssl", "pkcs8", "-topk8", "-nocrypt", "-in", pem, "-outform", "DER", "-out", keys / "qa.pk8"]), "转换私钥")
    success(run(["openssl", "pkey", "-in", pem, "-pubout", "-outform", "DER", "-out", keys / "qa.der"]), "导出公钥")
    pem.unlink()
    write_private(keys / "keys.properties", "current=qa\ntrusted=qa\n", 0o400)
    for key in keys.iterdir():
        key.chmod(0o400)


class Instance:
    """状态和全部凭据仅在拥有者专用的临时目录或进程内，运维 SQL 走私有容器。"""

    def __init__(self, work):
        self.work = Path(work).resolve()
        check(self.work.is_dir() and self.work.stat().st_uid == os.getuid()
              and self.work.stat().st_mode & 0o077 == 0, "需要拥有者私有目录")
        self.state = self.work / "instance.json"
        self.s = json.loads(self.state.read_text()) if self.state.exists() else {}
        self.java = str(Path(os.environ["JAVA_HOME"]) / "bin/java") if "JAVA_HOME" in os.environ else "java"

    def save(self):
        write_private(self.state, json.dumps(self.s))

    def sql(self, statement, schema=None, role="root"):
        args = ["docker", "exec", "-i", "-e", "MYSQL_PWD", self.s["container"], "mysql",
                "--protocol=TCP", "-h127.0.0.1", "-u" + role, "-Ns", "--default-character-set=utf8mb4"]
        if schema:
            args.append(schema)
        password = {**os.environ, "MYSQL_PWD": self.s[role]}
        if isinstance(statement, bytes):
            return subprocess.run(args, input=statement, capture_output=True, env=password, timeout=90)
        return run(args, data=statement, env=password)

    def query(self, statement, schema=None):
        return success(self.sql(statement, schema), "隔离库终态核查")

    def start(self, scripts):
        check(not self.s, "临时目录已初始化")
        self.s = {key: secrets.token_hex(24) for key in (*ROLES, "deploy", "root", "first", "second", "changed", "reset")}
        self.s["label"] = secrets.token_hex(12)
        secret = self.work / "root-pass"
        write_private(secret, self.s["root"])
        self.s["container"] = success(run(["docker", "run", "--rm", "-d", "--label",
              "reference.t03=" + self.s["label"], "--tmpfs", "/var/lib/mysql", "-p", "127.0.0.1::3306",
              "--mount", f"type=bind,src={secret},dst=/run/secrets/mysql-root,readonly",
              "-e", "MYSQL_ROOT_PASSWORD_FILE=/run/secrets/mysql-root", IMAGE]), "启动独享 MySQL 容器")
        self.save()
        mapping = success(run(["docker", "port", self.s["container"], "3306/tcp"]), "读取回环端口")
        check(re.fullmatch(r"127\.0\.0\.1:\d+", mapping), "数据库未绑定回环端口")
        self.s["port"] = int(mapping.split(":")[1])
        self.save()
        for _ in range(90):
            probe = self.sql("SELECT VERSION()")
            if probe.returncode == 0 and probe.stdout.strip() == "8.4.13":
                break
            time.sleep(1)
        else:
            raise RuntimeError("MySQL 8.4.13 就绪失败")
        self.provision(scripts)
        print("MySQL=8.4.13 tmpfs=true bind=loopback roles=bootstrap/runtime/fixture", flush=True)

    def provision(self, scripts):
        statements = [f"CREATE USER '{r}'@'%' IDENTIFIED BY '{self.s[r]}'" for r in (*ROLES, "deploy")]
        statements.extend(f"CREATE DATABASE {db}" for db in SCHEMAS)
        self.query(";\n".join(statements))
        for schema in SCHEMAS:
            self.query(f"GRANT SELECT, INSERT, CREATE, ALTER, INDEX, REFERENCES ON {schema}.* TO deploy")
            for filename, data in scripts:
                success(self.sql(data, schema, "deploy"), f"{schema} 执行 {filename}")
            tables = set(self.query("SHOW TABLES", schema).splitlines())
            check(tables == set(TABLES), f"{schema} 新库应只有已选能力的七张业务表")
            print(f"{schema}: exported SQL={len(scripts)} tables={len(tables)} history tables=0", flush=True)
        # 只在第二个测试库放置不透明的遗留表。没有迁移行，业务账号没有访问权限。
        for table in ("flyway_user_history", "flyway_auth_history"):
            self.query(f"CREATE TABLE {table} (archive_marker INT PRIMARY KEY)", "t03browser")
        print("t03browser: two unreadable legacy table names retained; migration rows=0", flush=True)
        self.query("ALTER USER 'deploy'@'%' ACCOUNT LOCK")
        dep = self.work / "deployment"
        dep.mkdir(mode=0o700)
        write_private(dep / "approval.properties", f"actorId=73001\napprovalId=T03-VERIFY\nusername={LOGIN}\nnickname=验收账户\n", 0o400)
        keys = self.work / "keys"
        keys.mkdir(mode=0o700)
        generate_keys(keys)
        shell_env(self.work / "browser-server.env", self.env("t03browser", "runtime"))
        # 浏览器测试单独读取输入；不继承服务端的数据库口令和密钥配置。
        write_private(self.work / "browser-input.json", json.dumps({LOGIN: self.s["first"], LOGIN2: self.s["second"]}))

    def grant_application(self, db):
        statements = []
        for table in TABLES[:3]:
            statements.append(f"GRANT SELECT ON {db}.{table} TO runtime")
            bootstrap_rights = "SELECT, UPDATE" if table == "user_bootstrap" else "SELECT, INSERT"
            fixture_rights = "SELECT, UPDATE" if table == "user_bootstrap" else "SELECT, INSERT, UPDATE"
            statements.append(f"GRANT {bootstrap_rights} ON {db}.{table} TO bootstrap")
            statements.append(f"GRANT {fixture_rights} ON {db}.{table} TO fixture")
        for table, rights in zip(TABLES[3:], ("SELECT,INSERT,UPDATE", "SELECT,INSERT,UPDATE",
                                             "SELECT,INSERT,UPDATE,DELETE", "SELECT,INSERT")):
            statements.append(f"GRANT {rights} ON {db}.{table} TO runtime")
        self.query(";\n".join(statements))

    def url(self, db):
        check(db in SCHEMAS, "未知隔离库")
        return f"jdbc:mysql://127.0.0.1:{self.s['port']}/{db}?sslMode=DISABLED&allowPublicKeyRetrieval=true"

    def env(self, db, role):
        values = dict(SPRING_DATASOURCE_URL=self.url(db), SPRING_DATASOURCE_USERNAME=role,
                      SPRING_DATASOURCE_PASSWORD=self.s[role], SPRING_PROFILES_ACTIVE="local",
                      SERVER_ADDRESS="127.0.0.1", REFERENCE_AUTH_KEYS_DIRECTORY=str(self.work / "keys"),
                      REFERENCE_AUTH_ORIGIN=ORIGIN, PLATFORM_AUTH_ISSUER="reference-t03",
                      PLATFORM_AUTH_AUDIENCE="reference-t03-browser", PLATFORM_AUTH_FAILURE_LIMIT="3",
                      PLATFORM_AUTH_COOLDOWN="3s", PLATFORM_AUTH_FAILURE_WINDOW="5s",
                      PLATFORM_AUTH_ACCESS_TTL="10s")
        if role == "bootstrap":
            values["REFERENCE_DEPLOYMENT_DIR"] = str(self.work / "deployment")
        return values

    def assert_container(self):
        label = success(run(["docker", "inspect", "--format", '{{ index .Config.Labels "reference.t03" }}',
                             self.s["container"]]), "核对夹具容器标签")
        check(label == self.s["label"] and bool(re.fullmatch(r"[0-9a-f]{24}", label)), "拒绝操作非本轮容器")

    def bootstrap(self, jar):
        self.assert_container()
        def boot(db, password=None, *, discard_receipt=False, **extra):
            args = [self.java, "-jar", jar, "--bootstrap-admin"]
            env = {**os.environ, **self.env(db, "bootstrap"), **extra}
            # 传递原始字节，便于验证 Java 管道不会把非法 UTF-8 静默替换成另一个密码。
            secret = self.s["first"].encode() if password is None else password
            input_line = secret + b"\n"
            if discard_receipt:
                return subprocess.run(args, env=env, cwd=self.work, input=input_line, timeout=90,
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            result = subprocess.run(args, env=env, cwd=self.work, input=input_line, timeout=90, capture_output=True)
            for sensitive in (secret, self.s["first"].encode(), self.s["bootstrap"].encode(), self.s["runtime"].encode()):
                check(not sensitive or sensitive not in result.stdout + result.stderr, "引导日志包含凭据")
            return result

        def state(db):
            return self.query("SELECT (SELECT COUNT(*) FROM user_account), (SELECT COUNT(*) FROM user_credential), "
                              "COUNT(first_user_id) FROM user_bootstrap", db)

        for db in SCHEMAS:
            check(state(db) == "0\t0\t0", "引导验收需要新迁移的空账户库")
            self.grant_application(db)
            for role in ("runtime", "bootstrap"):
                denied = self.sql("CREATE TABLE t03_privilege_probe (id INT)", db, role)
                check(denied.returncode != 0 and "1142" in denied.stderr, f"{role} 应无 DDL 权限")
        db = "t03run"
        bad = boot(db, REFERENCE_DEPLOYMENT_DIR=str(self.work / "absent"))
        check(bad.returncode != 0 and state(db) == "0\t0\t0", "无批准挂载必须拒绝")
        check(bad.returncode == 1 and bad.stderr.decode().splitlines() == [
            "引导失败：请核对部署授权、密码输入和数据库就绪状态", "错误码：REFERENCE_BOOTSTRAP_FAILED"
        ], "未知引导故障应仅输出固定安全提示和编码")
        # 0400 是部署文件契约，只有内容正确的可写审批文件也须在接触数据库前拒绝。
        approval = self.work / "deployment" / "approval.properties"
        approval.chmod(0o600)
        try:
            check(boot(db).returncode != 0 and state(db) == "0\t0\t0", "批准文件可写必须拒绝")
        finally:
            approval.chmod(0o400)
        bad_role = boot(db, SPRING_DATASOURCE_USERNAME="runtime", SPRING_DATASOURCE_PASSWORD=self.s["runtime"])
        check(bad_role.returncode != 0 and state(db) == "0\t0\t0", "运行账号不得写首次账户")
        marker = secrets.token_hex(6).encode()
        for password, code, message in (
                (marker, "USER_PASSWORD_TOO_SHORT", "新密码长度不能少于15个字符"),
                (b"", "USER_PASSWORD_REQUIRED", "请输入新密码"),
                (marker + b"a" * 1013, "USER_PASSWORD_TOO_LONG", "新密码不能超过1024字节"),
                (marker + b"\xc3(" + marker, "USER_PASSWORD_INVALID_FORMAT", "新密码包含不支持的字符或无效编码")):
            rejected = boot(db, password)
            check(rejected.returncode == 1 and state(db) == "0\t0\t0", "密码拒绝后不得写入账户、凭据或门闩")
            check(marker not in rejected.stdout + rejected.stderr and
                  rejected.stderr.decode().splitlines() == ["引导失败：" + message, "错误码：" + code],
                  "首次开户反馈缺失、泄漏输入或错误码不符")
        print("Bootstrap CLI PASS required/short/overlong/malformed UTF-8: safe stderr, exit=1, state=0/0/0")
        self.query(f"REVOKE INSERT ON {db}.user_credential FROM bootstrap")
        try:
            failed = boot(db)
            check(failed.returncode != 0 and state(db) == "0\t0\t0", "写凭据失败时账户、凭据和门闩应一起回滚")
        finally:
            self.query(f"GRANT INSERT ON {db}.user_credential TO bootstrap")
        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs = list(pool.map(boot, (db, db)))
        check(sorted(x.returncode == 0 for x in jobs) == [False, True] and state(db) == "1\t1\t1",
              "并发引导应恰好成功一次")
        check(boot(db).returncode != 0 and state(db) == "1\t1\t1", "重跑改变了门闩终态")
        # 部署方只取得进程结束、主动丢弃首次成功回执；使用独立只读核对确认终态后再验证重复调用。
        check(boot("t03browser", discard_receipt=True).returncode == 0, "浏览器首次账户引导失败")
        check(state("t03browser") == "1\t1\t1" and boot("t03browser").returncode != 0, "回执不可用时核对门闩与账户终态")
        for db in SCHEMAS:
            binding = self.query("SELECT COUNT(*) FROM user_bootstrap b JOIN user_account a ON a.id=b.first_user_id "
                                 "JOIN user_credential c ON c.user_id=a.id WHERE b.closed_by=73001 AND b.closed_at IS NOT NULL", db)
            check(binding == "1", "已关闭门闩、审批主体、账户及凭据必须互相吻合")
        self.retire_bootstrap()
        print("A06 PASS official CLI stdin policy-denial=nonzero approved=0 no-approval=nonzero writable-approval=denied web-db-role=denied")
        print("A07 PASS concurrent=1/2 succeeded repeat=nonzero accounts/credentials/closed-latch=1/1/1")
        print("A08 PASS credential-insert-denied=nonzero rolled-back=0/0/0 lost-ack-checked=1/1/1")
        print("server.jar sha256=" + hashlib.sha256(jar.read_bytes()).hexdigest(), flush=True)

    def retire_bootstrap(self):
        """引导完成后撤回本次部署批准并验证开户角色已无法建立新的数据库连接。"""
        self.assert_container()
        self.query("ALTER USER 'bootstrap'@'%' ACCOUNT LOCK")
        denied = run(["docker", "exec", "-i", "-e", "MYSQL_PWD", self.s["container"], "mysql",
                      "--protocol=TCP", "-h127.0.0.1", "-ubootstrap", "-Ns"], data="SELECT 1",
                     env={**os.environ, "MYSQL_PWD": self.s["bootstrap"]})
        check(denied.returncode != 0 and "3118" in denied.stderr, "开户角色锁定后仍可建立连接")
        (self.work / "deployment" / "approval.properties").unlink()
        print("A09 PASS deployment database account locked=MySQL-3118 approval withdrawn")


def read_delivery(directory):
    """仅复验 T03 旧版两模块交付。现行五模块 install 清单由 t04_mysql.Lab 核验。"""
    header = "order\tmodule\tversion\tsource\tresource\toutput\tsha256"
    metadata, records = (directory / "manifest.txt").read_text().split(header + "\n")
    check("application=com.platform.reference:reference-server:0.1.0-SNAPSHOT" in metadata.splitlines()
          and "modules=user,auth" in metadata.splitlines(), "需要参考应用的 User/Auth SQL 交付")
    rows = list(csv.DictReader([header, *records.splitlines()], delimiter="\t"))
    scripts, checksums = [], []
    expected = [("user", "1"), ("user", "2"), ("auth", "1"), ("auth", "2")]
    check([(row["module"], row["version"]) for row in rows] == expected, "T03 历史样本需要旧版 User/Auth 各 V1/V2")
    for index, row in enumerate(rows, 1):
        module = row["module"]
        resource = row["resource"]
        name = Path(resource).name
        check(row["order"] == str(index) and re.fullmatch(r"V" + row["version"] + r"__[a-z0-9_]+\.sql", name)
              and resource == f"db/platform/{module}/{name}"
              and row["source"] == f"com.platform:capability-{module}-starter:0.2.0-SNAPSHOT", "SQL 清单来源错误")
        relative = f"{'01' if module == 'user' else '02'}-{module}/{name}"
        check(row["output"] == relative, "SQL 清单路径错误")
        data = (directory / relative).read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        check(digest == row["sha256"], "SQL 原件摘要不符：" + relative)
        scripts.append((relative, data))
        checksums.append(f"{digest}  {relative}")
    check((directory / "checksums.sha256").read_text().splitlines() == checksums, "SHA-256 文件与清单不符")
    return scripts


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["start", "bootstrap", "stop"])
    parser.add_argument("work", type=Path, help="start 时传入本轮 SQL 交付目录，其他操作传入 start 创建的私有目录")
    parser.add_argument("jar", nargs="?", type=Path)
    args = parser.parse_args()
    if args.action == "start":
        scripts = read_delivery(args.work.resolve())
        work = Path(tempfile.mkdtemp(prefix="reference-t03-mysql-"))
        print("受保护临时目录", work, flush=True)
        db = Instance(work)
        try:
            db.start(scripts)
        except BaseException:
            if db.s.get("container"):
                db.assert_container()
                success(run(["docker", "stop", db.s["container"]]), "回收未完成初始化的临时容器")
            shutil.rmtree(work)
            raise
        return
    db = Instance(args.work)
    if args.action == "stop":
        db.assert_container()
        success(run(["docker", "stop", db.s["container"]]), "回收临时容器")
        check(db.work.name.startswith("reference-t03-mysql-") and db.work.parent == Path(tempfile.gettempdir()).resolve(),
              "拒绝回收非本夹具临时目录")
        shutil.rmtree(db.work)
        print("本轮独享容器及临时凭据已回收")
        return
    check(args.jar is not None and args.jar.is_file(), "需要构建完成的候选 JAR")
    db.bootstrap(args.jar.resolve())


if __name__ == "__main__":
    main()
