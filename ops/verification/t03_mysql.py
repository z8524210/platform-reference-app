#!/usr/bin/env python3
"""仅在自行创建的 MySQL 8.4.13 临时容器上验证非 Web 引导。开户前由测试部署方备妥含真实历史的两套隔离库。"""
import argparse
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

    def sql(self, statement, schema=None):
        args = ["docker", "exec", "-i", "-e", "MYSQL_PWD", self.s["container"], "mysql",
                "--protocol=TCP", "-h127.0.0.1", "-uroot", "-Ns", "--default-character-set=utf8mb4"]
        if schema:
            args.append(schema)
        return run(args, data=statement, env={**os.environ, "MYSQL_PWD": self.s["root"]})

    def query(self, statement, schema=None):
        return success(self.sql(statement, schema), "隔离库终态核查")

    def start(self):
        check(not self.s, "临时目录已初始化")
        self.s = {key: secrets.token_hex(24) for key in (*ROLES, "root", "first", "second", "changed", "reset")}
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
        self.provision()
        print("MySQL=8.4.13 tmpfs=true bind=loopback roles=bootstrap/runtime/fixture", flush=True)

    def provision(self):
        statements = [f"CREATE USER '{r}'@'%' IDENTIFIED BY '{self.s[r]}'" for r in ROLES]
        statements.extend(f"CREATE DATABASE {db}" for db in SCHEMAS)
        self.query(";\n".join(statements))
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
        for cap in ("user", "auth"):
            table = f"flyway_{cap}_history"
            roles = ("runtime", "bootstrap", "fixture") if cap == "user" else ("runtime",)
            for role in roles:
                statements.append(f"GRANT SELECT ON {db}.{table} TO {role}")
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
            input_line = (password or self.s["first"]) + "\n"
            if discard_receipt:
                return subprocess.run(args, env=env, cwd=self.work, text=True, input=input_line, timeout=90,
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            result = run(args, env=env, cwd=self.work, data=input_line)
            for secret in (password or self.s["first"], self.s["bootstrap"]):
                check(secret not in result.stdout + result.stderr, "引导日志包含凭据")
            return result

        def state(db):
            return self.query("SELECT (SELECT COUNT(*) FROM user_account), (SELECT COUNT(*) FROM user_credential), "
                              "COUNT(first_user_id) FROM user_bootstrap", db)

        for db in SCHEMAS:
            check(state(db) == "0\t0\t0", "引导验收需要新迁移的空账户库")
            self.grant_application(db)
        db = "t03run"
        bad = boot(db, REFERENCE_DEPLOYMENT_DIR=str(self.work / "absent"))
        check(bad.returncode != 0 and state(db) == "0\t0\t0", "无批准挂载必须拒绝")
        # 0400 是部署文件契约，只有内容正确的可写审批文件也须在接触数据库前拒绝。
        approval = self.work / "deployment" / "approval.properties"
        approval.chmod(0o600)
        try:
            check(boot(db).returncode != 0 and state(db) == "0\t0\t0", "批准文件可写必须拒绝")
        finally:
            approval.chmod(0o400)
        bad_role = boot(db, SPRING_DATASOURCE_USERNAME="runtime", SPRING_DATASOURCE_PASSWORD=self.s["runtime"])
        check(bad_role.returncode != 0 and state(db) == "0\t0\t0", "运行账号不得写首次账户")
        check(boot(db, "short").returncode != 0 and state(db) == "0\t0\t0", "密码策略拒绝后不得留下记录")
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


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["start", "bootstrap", "stop"])
    parser.add_argument("work", nargs="?", type=Path)
    parser.add_argument("jar", nargs="?", type=Path)
    args = parser.parse_args()
    if args.action == "start":
        work = Path(tempfile.mkdtemp(prefix="reference-t03-mysql-"))
        print("受保护临时目录", work, flush=True)
        Instance(work).start()
        return
    check(args.work is not None, "需要 start 创建的临时目录")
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
