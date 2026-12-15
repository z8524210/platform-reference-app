#!/usr/bin/env python3
"""使用正式 JAR、真实 User API、MySQL 和回环 HTTP 验证 T03 浏览器协议；输出仅包含断言摘要。"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import http.client
from http.cookies import SimpleCookie
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import tempfile
import time
from zipfile import ZipFile

from t03_mysql import Instance, LOGIN, LOGIN2, ORIGIN, check, generate_keys, run, success

REFRESH = "reference_refresh"


class Client:
    """仅对本夹具创建的回环监听器发送请求，Cookie 和响应凭据不会写入磁盘。"""

    def __init__(self, port, origin=ORIGIN):
        self.port = port
        self.origin = origin
        self.cookies = {}
        self.token = None
        self.secret_values = set()
        self.expirations = {}

    def request(self, method, path, *, headers=None, body=None, expected=200, cookie=None):
        values = dict(headers or {})
        values["Cookie"] = "; ".join(f"{key}={value}" for key, value in (self.cookies if cookie is None else cookie).items())
        if body is not None:
            values["Content-Type"] = "application/json"
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=7)
        try:
            conn.request(method, path, body=json.dumps(body).encode() if body is not None else None, headers=values)
            resp = conn.getresponse()
            raw = resp.read()
            check(resp.status == expected, f"{method} {path.split('?')[0]} 应为 {expected}，实际 {resp.status}")
            if expected == 401 and method == "GET":
                check("Bearer" in (resp.getheader("WWW-Authenticate") or ""), "缺少 Bearer challenge")
            check("no-store" in (resp.getheader("Cache-Control") or ""), "认证响应缺少 no-store")
            jar = SimpleCookie()
            for name, value in resp.getheaders():
                if name.lower() == "set-cookie":
                    jar.load(value)
            for name, entry in jar.items():
                if entry["max-age"] == "0":
                    self.cookies.pop(name, None)
                else:
                    self.cookies[name] = entry.value
                    self.secret_values.add(entry.value)
            result = json.loads(raw) if raw else {}
            if expected >= 400:
                for forbidden in ("java.sql", "SELECT ", "jdbc:mysql", "Exception", "java.lang.", "BOOT-INF"):
                    check(forbidden not in raw.decode(), "错误响应暴露内部诊断")
            return result, jar
        finally:
            conn.close()

    def csrf(self):
        value = self.request("GET", "/api/auth/csrf")[0]["data"]["token"]
        self.secret_values.add(value)
        return value

    def post(self, op, *, token=None, headers=None, **kwargs):
        return self.request("POST", "/api/auth/" + op, headers={"Origin": self.origin, "X-XSRF-TOKEN": self.csrf(),
                    **({"Authorization": "Bearer " + token} if token else {}), **(headers or {})}, **kwargs)

    def login(self, name, password, expected=200):
        result, jar = self.post("login", body={"username": name, "password": password}, expected=expected)
        if expected == 200:
            self.token = self.access(result)
            self.inspect_refresh(jar)
        return result

    def inspect_refresh(self, jar, cleared=False):
        c = jar[REFRESH]
        check(c["httponly"] and c["samesite"] == "Strict" and c["path"] == "/api/auth" and not c["domain"]
              and bool(c["secure"]) == self.origin.startswith("https:") and int(c["max-age"]) >= 0, "刷新 Cookie 属性错误")
        check((int(c["max-age"]) == 0) == cleared, "刷新 Cookie 生存期错误")

    def access(self, result):
        obj = result["data"]
        check(set(obj) == {"accessToken", "accessExpiresAt"} and isinstance(obj["accessExpiresAt"], str),
              "成功响应暴露了多余凭据或缺少到期时间")
        self.expirations[obj["accessToken"]] = datetime.fromisoformat(obj["accessExpiresAt"].replace("Z", "+00:00"))
        self.secret_values.add(obj["accessToken"])
        return obj["accessToken"]

    def rejected_before_expiry(self, token):
        check(datetime.now(timezone.utc) < self.expirations[token], "待拒绝的旧 JWT 已自然过期，无法证明资格或撤销")
        self.me(token, expected=401)

    def me(self, token=None, expected=200, **kwargs):
        return self.request("GET", "/api/auth/me", headers={"Authorization": "Bearer " + (token or self.token), **kwargs},
                            expected=expected)[0].get("data")


class AccountJob:
    """从候选 JAR 提取它实际包含的依赖，使用独立 JVM 编译和运行受控测试入口。"""

    def __init__(self, db, jar):
        self.db = db
        self.classes = Path(tempfile.mkdtemp(prefix="fixture-", dir=db.work))
        lib = self.classes / "lib"
        lib.mkdir()
        with ZipFile(jar) as bundle:
            for name in bundle.namelist():
                if name.startswith("BOOT-INF/lib/") and name.endswith(".jar"):
                    (lib / Path(name).name).write_bytes(bundle.read(name))
        self.cp = os.pathsep.join((str(self.classes), str(lib / "*")))
        source = Path(__file__).with_name("T03AccountFixture.java")
        javac = str(Path(db.java).with_name("javac"))
        compile_job = run([javac, "--release", "17", "-encoding", "UTF-8", "-cp", self.cp, "-d", self.classes, source])
        success(compile_job, "编译受控公开 API 夹具")

    def act(self, action, target=0, *, dbname="t03run", input_password="first", replacement="second"):
        env = {**os.environ, **self.db.env(dbname, "fixture")}
        proc = run([self.db.java, "-cp", self.cp, "verification.t03.T03AccountFixture", action, str(target)], env=env,
                   cwd=self.db.work, data=self.db.s[input_password] + "\n" + self.db.s[replacement] + "\n")
        out = success(proc, "User 公开 API " + action)
        return int(re.search(r"^FIXTURE_RESULT=(\d+)$", out, re.M).group(1))


@contextmanager
def server(db, jar, dbname="t03run", *, local_fixture=False, verify_logs=None, **settings):
    """启动独立正式后端进程且只绑定随机回环端口；关闭时核查原始日志是否含测试秘密。"""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    # 重启和资格变更会运行额外 JVM。让在线失效断言与令牌自然到期各自可测。
    env = {**os.environ, **db.env(dbname, "runtime"), "SERVER_PORT": str(port),
           "PLATFORM_AUTH_ACCESS_TTL": "3m", **settings}
    client = Client(port, env["REFERENCE_AUTH_ORIGIN"])
    command = [db.java, "-jar", jar]
    if local_fixture:
        # 由命令行激活 local，来源只能取自打包的无秘密夹具。
        del env["SPRING_PROFILES_ACTIVE"], env["REFERENCE_AUTH_ORIGIN"]
        command.append("--spring.profiles.active=local")
    with tempfile.TemporaryFile(mode="w+b", dir=db.work) as log:
        proc = subprocess.Popen(command, env=env, cwd=db.work, stdin=subprocess.DEVNULL,
                                stdout=log, stderr=subprocess.STDOUT)
        try:
            for _ in range(160):
                check(proc.poll() is None, "正式 JAR 提前终止")
                try:
                    client.csrf()
                    break
                except (OSError, http.client.HTTPException):
                    time.sleep(.2)
            else:
                raise RuntimeError("候选 Web 服务器未就绪")
            yield client
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(10)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
            log.seek(0)
            logs = log.read()
            for value in [db.s[k] for k in ("first", "second", "changed", "reset", "runtime")] + list(client.secret_values):
                check(value.encode() not in logs, "实际进程日志含凭据")
            if verify_logs is not None:
                # 原始日志只存在本轮私有临时文件和内存，专项回调只输出已核实的断言摘要。
                verify_logs(logs.decode("utf-8", errors="replace"))


def verify_profiles(db, jar):
    """使用仅含回环 Origin 的 local 夹具，检查实际 Boot 配置加载及启动拒绝原因。"""
    base = {**os.environ, **db.env("t03browser", "runtime"), "SERVER_PORT": "0"}
    policy_error = "认证需要 HTTPS"
    cases = [
        ("未指定 Profile", {"SPRING_PROFILES_ACTIVE": None}, policy_error),
        ("其他 Profile 未加载 local", {"SPRING_PROFILES_ACTIVE": "qa", "REFERENCE_AUTH_ORIGIN": None},
         "Required key 'reference.auth.origin' not found"),
        ("其他 Profile 使用 HTTP", {"SPRING_PROFILES_ACTIVE": "qa"}, policy_error),
        ("local 非回环监听", {"SERVER_ADDRESS": "0.0.0.0"}, policy_error),
        ("local 非回环来源", {"REFERENCE_AUTH_ORIGIN": "http://reference.example"}, policy_error),
        ("local 来源含路径", {"REFERENCE_AUTH_ORIGIN": ORIGIN + "/path"}, "必须是浏览器序列化的完整来源"),
    ]
    for label, overrides, reason in cases:
        env = {key: value for key, value in {**base, **overrides}.items() if value is not None}
        result = run([db.java, "-jar", jar], env=env, cwd=db.work, timeout=45)
        check(result.returncode != 0 and reason in result.stdout + result.stderr, label + " 未按预期拒绝")
        print(label, "按预期拒绝", result.returncode, flush=True)
    with server(db, jar, "t03browser", local_fixture=True) as web:
        web.login(LOGIN, db.s["first"])
        check(web.me()["username"] == LOGIN, "命令行激活 local 后身份错误")
        web.post("logout", token=web.token, expected=204)
        print("local CLI + packaged Origin: login=200 me=200 logout=204", flush=True)


def check_identity(web, first, second, second_id):
    def who(token):
        return web.me(token, **{"X-User-Id": "999999"})["userId"]
    first_id = who(first)
    selected = web.request("GET", "/api/auth/me?userId=" + str(second_id), headers={"Authorization": "Bearer " + first})[0]
    check(selected["data"]["userId"] == first_id, "查询参数不得选择其他主体")
    web.request("GET", "/api/auth/me", headers={"X-User-Id": str(second_id)}, expected=401)
    with ThreadPoolExecutor(max_workers=6) as threads:
        results = list(threads.map(who, [first, second] * 4))
    check(first_id != str(second_id) and results == [first_id, str(second_id)] * 4, "不同身份串用")
    print("A14 PASS two real identities 8 interleaved Bearer requests, client identity header ignored", flush=True)


def auth_contracts(db, jar, fixture, web, second_id):
    secrets = db.s
    web.request("GET", "/api/system/status", expected=401)
    web.login("  QA.FIRST  ", secrets["first"])
    first = web.token
    check(web.me()["username"] == LOGIN, "User 归一化身份错误")
    web.request("GET", "/api/system/status", headers={"Authorization": "Bearer " + first})
    print("A10 A12 PASS anonymous=401 login=200 protected-status=200 online-me=200", flush=True)
    web.login(LOGIN2, secrets["second"])
    check_identity(web, first, web.token, second_id)
    unknown = web.login("nobody.here", secrets["reset"], expected=401)
    illegal = web.login("unusable name", secrets["reset"], expected=401)
    wrong = web.login(LOGIN, secrets["reset"], expected=401)
    check(unknown["code"] == wrong["code"] == illegal["code"], "账户错误响应不一致")
    web.login(" QA.FIRST ", secrets["reset"], expected=401)
    web.login("qa.FIRST", secrets["reset"], expected=401)
    web.login(LOGIN, secrets["first"], expected=401)
    check(db.query("SELECT COUNT(*) FROM auth_login_attempt WHERE failures>=3 AND blocked_until>UNIX_TIMESTAMP()", "t03run") == "1",
          "等价登录名应只有一个冷却计数")
    time.sleep(5.1)
    web.login(LOGIN, secrets["first"])
    print("A11 PASS unknown/illegal/wrong=401 same-code canonical-variants=one-limit correct-during-cooldown=401 after=200", flush=True)
    with server(db, jar, PLATFORM_AUTH_AUDIENCE="other-acceptance-client") as other:
        other.login(LOGIN, secrets["first"])
        web.me(other.token, expected=401)
    # 只把实际部署签发的合法凭据提交到使用其他密钥的实例；不生成任意身份或自选声明。
    with tempfile.TemporaryDirectory(dir=db.work) as keys:
        generate_keys(Path(keys))
        with server(db, jar, REFERENCE_AUTH_KEYS_DIRECTORY=keys, REFERENCE_AUTH_ORIGIN="https://reference.test") as other:
            other.login(LOGIN, secrets["first"])
            web.me(other.token, expected=401)
    web.login(LOGIN, secrets["first"])
    damaged = web.token.split(".")
    damaged[2] = ("A" if damaged[2][0] != "A" else "B") + damaged[2][1:]
    web.me(".".join(damaged), expected=401)
    with server(db, jar, PLATFORM_AUTH_ACCESS_TTL="3s") as expiring:
        expiring.login(LOGIN, secrets["first"])
        expiring.me()
        lifetime = (expiring.expirations[expiring.token] - datetime.now(timezone.utc)).total_seconds()
        time.sleep(max(0, lifetime) + 0.2)
        expiring.me(expected=401)
    with server(db, jar) as before:
        before.login(LOGIN, secrets["first"])
        persisted = before.token
    with server(db, jar) as restarted:
        check(datetime.now(timezone.utc) < before.expirations[persisted], "重启验证的令牌应仍在有效期内")
        check(restarted.me(persisted)["username"] == LOGIN, "相同部署密钥重启后的新进程应接受旧进程签发的有效会话")
    print("A13 PASS new-process-same-key=200 wrong-audience=401 wrong-key=401 damaged-signature=401 expired=401 challenge=Bearer", flush=True)

    web.login(LOGIN2, secrets["second"])
    old = web.token
    check(fixture.act("disable", second_id) == 2, "停用资格版本不符")
    web.rejected_before_expiry(old)
    web.login(LOGIN2, secrets["second"], expected=401)
    check(fixture.act("restore", second_id) == 3, "恢复资格版本不符")
    web.rejected_before_expiry(old)
    web.login(LOGIN2, secrets["second"])
    old = web.token
    check(fixture.act("change", second_id, input_password="second", replacement="changed") == 4, "自行改密版本不符")
    web.rejected_before_expiry(old)
    web.login(LOGIN2, secrets["changed"])
    old = web.token
    check(fixture.act("reset", second_id, replacement="reset") == 5, "管理重置版本不符")
    web.rejected_before_expiry(old)
    web.login(LOGIN2, secrets["reset"])
    print("A15 PASS disable/restore/change/reset eligibility=2/3/4/5 previous JWT=401 fresh login=200", flush=True)

    session_contracts(db, web)


def session_contracts(db, web):
    secrets = db.s
    web.login(LOGIN, secrets["first"])
    old = web.token
    previous = web.cookies[REFRESH]
    response, jar_cookie = web.post("refresh")
    web.inspect_refresh(jar_cookie)
    new = web.access(response)
    check(new != old and web.cookies[REFRESH] != previous, "轮换未发放新凭据")
    web.me(new)
    current_csrf = web.csrf()
    old_cookie = {**web.cookies, REFRESH: previous}
    web.request("POST", "/api/auth/refresh", headers={"Origin": web.origin, "X-XSRF-TOKEN": current_csrf},
                cookie=old_cookie, expected=401)
    web.rejected_before_expiry(new)
    check(int(db.query("SELECT COUNT(*) FROM auth_session WHERE replay_detected=1 AND revoked_at IS NOT NULL", "t03run")) >= 1,
          "重放没有标记撤销终态")
    print("A17 A18 PASS refresh=200 rotated access/cookie successor=200 consumed-cookie=401 revoked-successor=401 replay-marker=1", flush=True)

    web.login(LOGIN, secrets["first"])
    old = web.token
    for op in ("login", "refresh", "logout"):
        post_body = {"username": LOGIN, "password": secrets["first"]} if op == "login" else None
        auth = {"Authorization": "Bearer " + old}
        web.request("POST", "/api/auth/"+op, headers={"Origin": ORIGIN, **auth}, body=post_body, expected=403)
        web.post(op, token=old, headers={"X-XSRF-TOKEN": "invalid"}, body=post_body, expected=403)
        web.post(op, token=old, headers={"Origin": "https://outside.invalid"}, body=post_body, expected=403)
    revoked = int(db.query("SELECT COUNT(*) FROM auth_session WHERE revoked_at IS NOT NULL", "t03run"))
    _, cookie = web.post("logout", token=old, expected=204)
    check(int(db.query("SELECT COUNT(*) FROM auth_session WHERE revoked_at IS NOT NULL", "t03run")) == revoked + 1,
          "注销必须新增一个持久化撤销终态")
    web.inspect_refresh(cookie, cleared=True)
    web.rejected_before_expiry(old)
    print("A16 A21 PASS logout=204 cookie-cleared=true old-JWT=401 missing/mismatch/cross-origin=403x9 "
          "local/HTTPS Secure=false/true host-only HttpOnly SameSite=Strict Path=/api/auth no-store", flush=True)


def unavailable(db, web, key_dir):
    """短时撤回一个只读授权或密钥清单，安全恢复后核对同一在线令牌。"""
    for table in ("user_account", "auth_session"):
        web.login(LOGIN, db.s["first"])
        db.query(f"REVOKE SELECT ON t03run.{table} FROM runtime")
        try:
            web.me(expected=503)
        finally:
            db.query(f"GRANT SELECT ON t03run.{table} TO runtime")
        web.me()
    manifest = key_dir / "keys.properties"
    held = key_dir / "keys.offline"
    web.login(LOGIN, db.s["first"])
    manifest.rename(held)
    try:
        web.me(expected=503)
    finally:
        held.rename(manifest)
    web.me()
    print("A22 PASS online authority account/session/key unavailable=503/503/503 recovered-same-token=200", flush=True)


def main():
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=["seed-browser", "verify", "verify-profiles"])
    cli.add_argument("work", type=Path)
    cli.add_argument("jar", type=Path)
    args = cli.parse_args()
    db = Instance(args.work)
    db.assert_container()
    jar = args.jar.resolve()
    if args.action == "verify-profiles":
        verify_profiles(db, jar)
        return
    account = AccountJob(db, jar)
    if args.action == "seed-browser":
        account.act("create", dbname="t03browser")
        print("浏览器第二账户已通过真实 UserManagementService.create 创建")
        return
    bad_env = {**os.environ, **db.env("t03run", "runtime"), "PLATFORM_USER_BOOTSTRAP_ENABLED": "true",
               "SERVER_PORT": "0"}
    refused = run([db.java, "-jar", jar], env=bad_env, cwd=db.work, timeout=25)
    check(refused.returncode != 0, "Web 错开 bootstrap 必须拒绝启动")
    second_id = account.act("create")
    with tempfile.TemporaryDirectory(dir=db.work) as own_keys:
        key_dir = Path(own_keys)
        for key in (db.work / "keys").iterdir():
            shutil.copy2(key, key_dir / key.name)
        with server(db, jar, REFERENCE_AUTH_KEYS_DIRECTORY=own_keys) as web:
            web.login(LOGIN, db.s["first"])
            web.post("bootstrap-admin", token=web.token, expected=404)
            print("A09 PASS normal Web with bootstrap enabled rejected at startup; bootstrap HTTP entry absent", flush=True)
            auth_contracts(db, jar, account, web, second_id)
            unavailable(db, web, key_dir)
    # 同一候选包再用不具备旧表权限的运行账号启动，实测在线身份与受保护资源。
    with server(db, jar, dbname="t03browser") as legacy:
        legacy.login(LOGIN, db.s["first"])
        legacy.me(legacy.token)
        legacy.request("GET", "/api/system/status", headers={"Authorization": "Bearer " + legacy.token})
    for role in ("runtime", "bootstrap"):
        grants = db.query(f"SHOW GRANTS FOR '{role}'@'%'").lower()
        check(all(table not in grants for table in ("flyway_user_history", "flyway_auth_history")),
              f"{role} 仅应拥有业务表权限")
    io_counts = db.query("SELECT COALESCE(SUM(COUNT_READ),0), COALESCE(SUM(COUNT_WRITE),0) "
                         "FROM performance_schema.table_io_waits_summary_by_table "
                         "WHERE OBJECT_SCHEMA='t03browser' AND OBJECT_NAME IN ('flyway_user_history','flyway_auth_history')")
    check(io_counts == "0\t0", "遗留测试表不应发生读写")
    print("retained opaque tables: table IO read=0 write=0; runtime authenticated and protected GET=200")
    counts = db.query("SELECT (SELECT COUNT(*) FROM user_account), (SELECT COUNT(*) FROM user_credential), "
                      "(SELECT COUNT(*) FROM auth_session WHERE replay_detected=1), "
                      "(SELECT COUNT(*) FROM auth_session WHERE tenant_id IS NOT NULL)", "t03run")
    check(counts == "2\t2\t1\t0", "隔离验收库账户或会话最终统计不符")
    print("database final: accounts=2 credentials=2 replay-revoked=1 tenant-bound=0", flush=True)
    print("server.jar sha256=" + hashlib.sha256(jar.read_bytes()).hexdigest(), flush=True)


if __name__ == "__main__":
    main()
