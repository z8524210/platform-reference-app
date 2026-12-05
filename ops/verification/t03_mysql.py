#!/usr/bin/env python3
"""仅在自行创建的 MySQL 8.4.13 临时容器上验证正式部署和非 Web 引导。"""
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
SCHEMAS = ("t03browser", "t03run", "t03object", "t03upgrade", "t03olduser")
TABLES = ("user_account", "user_credential", "user_bootstrap", "auth_session", "auth_refresh_token",
          "auth_login_attempt", "auth_audit")
ROLES = ("migrator", "runtime", "bootstrap", "fixture")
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
        print("MySQL=8.4.13 tmpfs=true bind=loopback roles=migrator/bootstrap/runtime/fixture", flush=True)

    def provision(self):
        statements = [f"CREATE USER '{r}'@'%' IDENTIFIED BY '{self.s[r]}'" for r in ROLES]
        for db in SCHEMAS[:-1]:
            statements += [f"CREATE DATABASE {db}", f"GRANT SELECT ON {db}.* TO migrator"]
            for table in TABLES:
                statements.append(f"GRANT CREATE, ALTER, INSERT, REFERENCES ON {db}.{table} TO migrator")
            for cap in ("user", "auth"):
                table = f"flyway_{cap}_history"
                statements.append(f"GRANT CREATE, INSERT, UPDATE, INDEX ON {db}.{table} TO migrator")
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

    def migration(self, jar):
        def job(db, *args):
            return run([self.java, "-jar", jar, *args], env={**os.environ, "MIGRATION_SCHEMA": db,
                       "MIGRATION_USERNAME": "migrator", "MIGRATION_PASSWORD": self.s["migrator"],
                       "MIGRATION_URL": self.url(db)}, cwd=self.work)
        self.assert_container()
        for db in SCHEMAS[:2]:
            no_approval = job(db, "migrate")
            check(no_approval.returncode != 0 and "baseline-0" in no_approval.stderr
                  and self.query("SHOW TABLES", db) == "", "未审批首次共库安装应在写入前拒绝")
            first = success(job(db, "baseline-0", "T03-VERIFY"), "正式首装")
            repeat = success(job(db, "migrate"), "正式包重跑")
            for cap in ("user", "auth"):
                check(f"{cap}：校验通过，执行脚本数=2" in first and f"{cap}：校验通过，执行脚本数=0" in repeat,
                      "首次或再次脚本数错误")
                history = self.query(f"SELECT GROUP_CONCAT(CONCAT(version, ':', type, ':', success) "
                                     f"ORDER BY installed_rank) FROM flyway_{cap}_history", db)
                expected = ("0:BASELINE:1," if cap == "auth" else "") + "1:SQL:1,2:SQL:1"
                check(history == expected, "历史状态错误")
            success(job(db, "validate"), "迁移结构与校验和检查")
            check(set(self.query("SHOW TABLES", db).split()) == {*TABLES, "flyway_user_history", "flyway_auth_history"},
                  "正式交付表集合不一致")
            self.grant_application(db)
        db = SCHEMAS[2]
        self.query("CREATE TABLE user_account (probe INT NOT NULL)", db)
        conflict = job(db, "baseline-0", "T03-VERIFY")
        check(conflict.returncode != 0 and self.query("SHOW TABLES", db) == "user_account", "对象冲突写入了应用表")
        upgrade = SCHEMAS[3]
        previous = Path(__file__).with_name("T03PreviousAuth.java")
        success(run([self.java, "-cp", jar, previous], env={**os.environ, "MIGRATION_URL": self.url(upgrade),
                     "MIGRATION_USERNAME": "migrator", "MIGRATION_PASSWORD": self.s["migrator"]}), "安装真实 Auth V1")
        check("auth：校验通过，执行脚本数=1" in success(job(upgrade, "auth", "migrate"), "正式包升级 Auth V1"),
              "正式迁移未从 V1 升级")
        lock_name = "CONCAT('ref.', LEFT(SHA2(DATABASE(),256),60))"
        with ThreadPoolExecutor(max_workers=1) as pool:
            holder = pool.submit(self.sql, f"SELECT GET_LOCK({lock_name},0); SELECT SLEEP(25)", db)
            owner = None
            try:
                for _ in range(50):
                    current = self.query(f"SELECT IS_USED_LOCK({lock_name})", db)
                    if current.isdigit():
                        owner = current
                        break
                    time.sleep(.1)
                check(owner is not None, "测试部署锁未持有")
                blocked = job(db, "info")
                check(blocked.returncode != 0 and "未取得目标库部署锁" in blocked.stderr, "锁竞争应超时拒绝")
            finally:
                if owner is not None:
                    self.query("KILL CONNECTION " + owner, db)
                holder.result()
        print("A03 PASS schemas=2 user=1:SQL,2:SQL auth=0:BASELINE,1:SQL,2:SQL tables=9 first=2+2 repeat=0+0 validate=0")
        print("A04 PASS missing-approval=denied untouched=true occupied-name=denied untouched=true lock-contended=denied auth-v1-to-v2=1")
        print("migration.jar sha256=" + hashlib.sha256(jar.read_bytes()).hexdigest(), flush=True)

    def migration_guards(self, jar):
        """验证保护的是模块保留名、实际模块锁及未批准的历史起点。"""
        self.assert_container()

        def environment(db):
            return {**os.environ, "MIGRATION_URL": self.url(db), "MIGRATION_SCHEMA": db,
                    "MIGRATION_USERNAME": "migrator", "MIGRATION_PASSWORD": self.s["migrator"]}

        def job(db, *args):
            return run([self.java, "-jar", jar, *args], env=environment(db), cwd=self.work)

        collision = job("t03object", "user", "baseline-0", "T03-VERIFY")
        check(collision.returncode != 0 and "user" in collision.stderr
              and self.query("SHOW TABLES", "t03object") == "user_account", "模块保留名冲突不得被零基线接管")
        old = "t03olduser"
        self.query(f"CREATE DATABASE {old}; GRANT SELECT ON {old}.* TO migrator")
        self.query(f"GRANT CREATE,INSERT,UPDATE,INDEX ON {old}.flyway_user_history TO migrator")
        for table in TABLES[:3]:
            self.query(f"GRANT CREATE,ALTER,INSERT,REFERENCES ON {old}.{table} TO migrator")
        source = Path(__file__).resolve().parent.parent / "migration/src/test/java/com/platform/reference/migration/PreviousUserVersion.java"
        success(run([self.java, "-cp", jar, source], env=environment(old)), "安装未获升级授权的真实 User V1")
        unsupported = job(old, "user", "migrate")
        check(unsupported.returncode != 0 and "升级来源未列入" in unsupported.stderr and
              self.query("SELECT GROUP_CONCAT(version ORDER BY installed_rank) FROM flyway_user_history", old) == "1",
              "User V1 不得隐式升级")

        schema = "t03run"
        marker = "t03_" + self.s["label"]
        locks = ["CONCAT('ref.',LEFT(SHA2(DATABASE(),256),60))",
                 "CONCAT('platform.auth.',LEFT(SHA2(DATABASE(),256),40))",
                 "CONCAT('platform.user.',LEFT(SHA2(DATABASE(),256),40))"]
        observed = "SELECT " + ",".join("IS_USED_LOCK(" + key + ")" for key in locks)
        with ThreadPoolExecutor(max_workers=2) as pool:
            holder = pool.submit(self.sql, f"LOCK TABLES flyway_user_history WRITE; SELECT GET_LOCK('{marker}',0); SELECT SLEEP(35)", schema)
            owner = None
            try:
                for _ in range(50):
                    current = self.query(f"SELECT IS_USED_LOCK('{marker}')", schema)
                    if current.isdigit():
                        owner = current
                        break
                    time.sleep(.1)
                check(owner is not None, "未取得测试表锁")
                inspected = pool.submit(job, schema, "info")
                for _ in range(70):
                    owners = self.query(observed, schema).split()
                    if len(owners) == 3 and all(x.isdigit() for x in owners) and len(set(owners)) == 1:
                        break
                    time.sleep(.1)
                else:
                    raise RuntimeError("未观察到同一正式作业会话持有三把锁")
            finally:
                if owner is not None:
                    self.query("KILL CONNECTION " + owner, schema)
                holder.result()
            success(inspected.result(), "释放测试表锁后的正式 info")
        check(self.query(observed, schema).split() == ["NULL"] * 3, "部署锁未全部释放")
        print("A04 PASS module-owned collision=denied unchanged; User V1=denied history=V1; same-connection ref/auth/user locks=3 released=3")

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

        for db in SCHEMAS[:2]:
            check(state(db) == "0\t0\t0", "引导验收需要新迁移的空账户库")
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
        for db in SCHEMAS[:2]:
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
    parser.add_argument("action", choices=["start", "migrate", "migration-guards", "bootstrap", "stop"])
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
    if args.action == "migrate":
        db.migration(args.jar.resolve())
    elif args.action == "migration-guards":
        db.migration_guards(args.jar.resolve())
    else:
        db.bootstrap(args.jar.resolve())


if __name__ == "__main__":
    main()
