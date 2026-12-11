"""复用 T03 隔离实例，仅在本轮创建的数据库验证首次账户向导。"""
import argparse
import json
import os
from pathlib import Path
import secrets
import shutil
import shlex
import time
import socket
import subprocess
import sys
import tempfile

from t03_http import server
from t03_mysql import Instance, LOGIN, check, read_delivery, run, success

ROOT = Path(__file__).resolve().parents[2]
TOOL = ROOT / "bootstrap-tool"
sys.path.insert(0, str(TOOL / "tests"))
from terminal import Terminal


def state(db, name):
    db.assert_container()
    return db.query("SELECT (SELECT COUNT(*) FROM user_account), (SELECT COUNT(*) FROM user_credential), "
                    "COUNT(first_user_id) FROM user_bootstrap", name)


def preflight(db, copy):
    cfg = dict(profile="local", host="127.0.0.1", port=db.s["port"], database="t03run",
               user="bootstrap", password=db.s["bootstrap"])

    def probe(expected, **updates):
        data = {**cfg, **updates}
        result = run([sys.executable, "-I", copy / "check_database.py"], cwd="/",
                     data=json.dumps(data), timeout=22)
        check(not result.stderr and data["password"] not in result.stdout, "预检诊断泄漏")
        payload = json.loads(result.stdout)
        check(payload["code"] == expected and payload["success"] == (expected == "DB_CHECK_OK")
              and result.returncode == (0 if payload["success"] else 2), "预检返回 " + payload["code"])
        print(expected, flush=True)

    plugin = db.query("SELECT plugin FROM mysql.user WHERE user='bootstrap'")
    check(plugin == "caching_sha2_password", "认证插件不符")
    print("fresh plugin=" + plugin)
    probe("DB_CHECK_OK")
    probe("DB_AUTH_FAILED", password=secrets.token_hex(16))
    probe("DB_ACCESS_DENIED", database="mysql")
    # 赋予隔离测试角色对不存在的库的读权限，区分 1049 和访问检查优先返回的 1044。
    db.query("GRANT SELECT ON bstabsent.* TO bootstrap")
    probe("DB_NOT_FOUND", database="bstabsent")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        closed = sock.getsockname()[1]
    probe("DB_CONNECTION_FAILED", port=closed, password=secrets.token_hex(20))
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        sock.listen()
        probe("DB_CONNECTION_TIMEOUT", port=sock.getsockname()[1])


def navigation(db, jar):
    """撤销预检、确认跳过、自主取消及已安装密钥保留。"""
    key_dir = db.work / "取消后 保留"
    with Terminal(["./bootstrap-tool/bootstrap.sh", "--python", sys.executable, "--jar", jar], cwd=ROOT) as t:
        for label, reply in [
                ("明确输入 Profile local", "local"), ("数据库地址", ""), ("数据库端口", str(db.s["port"])),
                ("数据库名", "t03run"), ("专用开户数据库账号", "bootstrap"), ("回车输入数据库密码", ""),
                ("（无回显）> ", db.s["bootstrap"]), ("1 检测已有", "4"), ("确认跳过", ""),
                ("1 检测已有", "4"), ("确认跳过", "yes"), ("1 本机已有", ":b"),
                ("1 检测已有", ":b"), ("回车输入数据库密码", ":b"), ("专用开户数据库账号", ":b"),
                ("数据库名", "mysql"), ("专用开户数据库账号", ""), ("回车输入数据库密码", ""),
                ("（无回显）> ", db.s["bootstrap"]), ("DB_ACCESS_DENIED", None), ("1 重输密码", "4"),
                ("数据库名", "t03run"), ("专用开户数据库账号", ""), ("回车输入数据库密码", ""),
                ("（无回显）> ", db.s["bootstrap"]), ("1 检测已有", "2"), ("密钥目录", str(key_dir)),
                ("确认调用 init", "yes"), ("1 本机已有", ":q")]:
            t.expect(label, reply)
        output = t.finish(3)
    check(output.count("DB_CHECK_OK") == 2 and db.s["bootstrap"] not in output, "预检未失效或泄漏")
    check((key_dir / "keys.properties").is_file() and state(db, "t03run") == "0\t0\t0", "取消时资源错误")
    print("PTY cancel PASS changed database rechecked, keys retained")
    print(next(line for line in output.splitlines() if "跳过 Auth 签名密钥" in line))


def wizard(db, jar):
    key_dir = db.work / "开户 密钥"
    short = secrets.token_hex(5)
    password = '  双引号"\\' + db.s["first"] + "  "
    db.s["first"] = password
    wrong = secrets.token_hex(18)
    with Terminal(["./bootstrap.sh", "--jar", jar, "--python", sys.executable], cwd=TOOL) as t:
        for label, answer in [("明确输入 Profile local", "local"), ("数据库地址", ""),
                              ("数据库端口", "65536"), ("端口范围", str(db.s["port"])),
                              ("数据库名", "t03run"), ("专用开户数据库账号", "bootstrap"),
                              ("回车输入数据库密码", ""), ("（无回显）> ", wrong),
                              ("DB_AUTH_FAILED", None), ("1 重输密码", "1"),
                              ("回车输入数据库密码", ""), ("（无回显）> ", db.s["bootstrap"]),
                              ("DB_CHECK_OK", None), ("1 检测已有", "2"), ("密钥目录", str(key_dir)),
                              ("确认调用 init", "yes"), ("1 本机已有", "1"),
                              ("确认已获得", "yes"), ("部署主体 ID", "73001"), ("审批编号", "BST-QA"),
                              ("获准登录名", LOGIN), ("显示名", r"开户 验证=:\#"),
                              ("回车开始设置", ""), ("（无回显）> ", short), ("（无回显）> ", wrong),
                              ("两次密码不一致", None), ("回车开始设置", ""), ("（无回显）> ", short),
                              ("（无回显）> ", short), ("确认执行开户", "yes"),
                              ("USER_PASSWORD_TOO_SHORT", None)]:
            t.expect(label, answer)
        check(state(db, "t03run") == "0\t0\t0", "密码拒绝改变了数据")
        t.expect("确认授权仍有效", "yes")
        t.expect("回车开始设置", "")
        t.expect("（无回显）> ", password)
        t.expect("（无回显）> ", password)
        t.expect("确认执行开户", "yes")
        t.expect("本轮临时授权已清理")
        output = t.finish(0)
    check(all(value not in output for value in (password, short, wrong, db.s["bootstrap"])), "PTY 泄漏")
    check("首次账户已创建" in output and "授权已清理" in output, "缺少提交或清理结果")
    check(state(db, "t03run") == "1\t1\t1", "首次开户终态错误")
    check(db.query("SELECT COUNT(*) FROM user_bootstrap b JOIN user_account a ON b.first_user_id=a.id "
                   "JOIN user_credential c ON c.user_id=a.id WHERE closed_by=73001 AND closed_at IS NOT NULL",
                   "t03run") == "1", "账户、凭据、门闩未绑定")
    print("PTY PASS mismatch/rejection 0/0/0 -> 1/1/1", flush=True)
    for line in output.splitlines():
        if any(s in line for s in ("【", "DB_", "USER_", "两次密码", "确认执行", "[PASS]", "正常启动")):
            print(line.replace(str(db.work), "<fixture>"))
    return key_dir


def batch(db, jar, tool, keys, key_dir):
    approval = db.work / "deployment" / "approval.properties"
    original = approval.read_bytes()
    options = [tool / "bootstrap.sh", "--non-interactive", "--confirm", "--python", sys.executable,
               "--jar", jar, "--profile", "local", "--host", "127.0.0.1", "--port", str(db.s["port"]),
               "--approval-dir", approval.parent, "--key-tool", keys]
    env = dict(os.environ, SPRING_DATASOURCE_URL="jdbc:mysql://127.0.0.1:1/wrong",
               SPRING_PROFILES_ACTIVE="invalid", JAVA_TOOL_OPTIONS="-Dbst=invalid",
               SPRING_APPLICATION_JSON='{"spring":{"datasource":{"url":"invalid"}}}')

    def invoke(expected, role="bootstrap", name="t03browser", skip=True):
        args = options + ["--database", name, "--user", role, "--keys"]
        args += ["skip"] if skip else ["check", "--key-dir", key_dir]
        result = run(args, cwd="/", env=env, data=db.s[role] + "\n" + db.s["first"] + "\n", timeout=150)
        output = result.stdout + result.stderr
        check(all(value not in output for value in (db.s[role], db.s["first"])), "非交互输出泄漏")
        check(result.returncode == expected, f"非交互期望 {expected} 实际 {result.returncode}")
        return output

    approval.chmod(0o600)
    invoke(2)
    approval.write_bytes(b"actorId=0\n")
    approval.chmod(0o400)
    invoke(2)
    approval.unlink()
    invoke(2)
    approval.write_bytes(original)
    approval.chmod(0o400)
    check(state(db, "t03browser") == "0\t0\t0", "错误审批写入")
    # fixture 仅供本轮测试。先验证缺少写权限的实际事务，再恢复原授权。
    db.query("REVOKE INSERT ON t03browser.user_credential FROM bootstrap")
    try:
        output = invoke(5)
        check("结果未知" in output and state(db, "t03browser") == "0\t0\t0", "写凭据失败未回滚")
    finally:
        db.query("GRANT INSERT ON t03browser.user_credential TO bootstrap")
    output = invoke(0)
    check("[SKIP]" in output and "正常启动前" in output and state(db, "t03browser") == "1\t1\t1", "跳过密钥失败")
    check("USER_BOOTSTRAP_CLOSED" in invoke(4, skip=False), "关闭门闩未拒绝重复开户")
    check(approval.read_bytes() == original and approval.stat().st_mode & 0o777 == 0o400, "外部批准文件改变")
    check(state(db, "t03browser") == "1\t1\t1", "重复开户改变数据")
    print("batch PASS missing/invalid/mode/rollback/SKIP/explicit key tool/closed latch/external approval", flush=True)


def linux(db, jar, wheel):
    """显式选择时才在一次性容器内安装固定驱动，复用本轮 MySQL 的回环网络。"""
    db.assert_container()
    worker = success(run(["docker", "run", "--rm", "-d", "--network", "container:" + db.s["container"],
                          "--pull=never", "python:3.12-slim", "sleep", "600"]), "Linux 验收环境")
    try:
        def inside(*cmd, data=""):
            return success(run(["docker", "exec", "-i", worker, *cmd], data=data, timeout=150), cmd[0])
        print(inside("python", "-V"), inside("bash", "--version").splitlines()[0])
        inside("python", "-m", "venv", "/venv")
        check(wheel.name == "mysql_connector_python-9.4.0-py2.py3-none-any.whl", "需要固定通用 wheel")
        success(run(["docker", "cp", wheel, worker + ":/" + wheel.name]), "复制离线 wheel")
        inside("/venv/bin/python", "-m", "pip", "--isolated", "install", "--no-deps", "--no-cache-dir",
               "--no-index", "/" + wheel.name)
        # 仅复制本地已有的 Linux JRE 和本次验收输入，不挂载个人目录。
        with subprocess.Popen(["docker", "run", "--rm", "--network", "none", "--pull=never",
                               "--entrypoint", "tar", "eclipse-temurin:17-jre", "-C", "/opt/java",
                               "-cf", "-", "openjdk"], stdout=subprocess.PIPE) as source:
            unpack = subprocess.run(["docker", "exec", "-i", worker, "tar", "-C", "/opt", "-xf", "-"],
                                    stdin=source.stdout, timeout=90)
            check(unpack.returncode == 0 and source.wait(30) == 0, "解包 Linux JRE")
        for path, target in [(jar, "/app.jar"), (TOOL, "/bootstrap-tool"),
                             (db.work / "deployment", "/deployment")]:
            success(run(["docker", "cp", path, worker + ":" + target]), "复制验收输入")
        # macOS 的 docker cp 可能保留 501。仅由测试投递方设置容器副本的实际作业所有者。
        inside("chown", "0:0", "/deployment", "/deployment/approval.properties")
        inside("chmod", "700", "/deployment")
        inside("chmod", "400", "/deployment/approval.properties")
        inside("/venv/bin/python", "-B", "-m", "unittest", "discover", "-s", "/bootstrap-tool/tests",
               "-k", "InputContract")
        result = run(["docker", "exec", "-i", worker, "/bootstrap-tool/bootstrap.sh",
                      "--non-interactive", "--confirm", "--python", "/venv/bin/python",
                      "--java", "/opt/openjdk/bin/java", "--jar", "/app.jar", "--keys", "skip",
                      "--approval-dir", "/deployment", "--profile", "local", "--host", "127.0.0.1",
                      "--port", "3306", "--database", "t03browser", "--user", "bootstrap"],
                     data=db.s["bootstrap"] + "\n" + db.s["first"] + "\n", timeout=150)
        check(all(s not in result.stderr + result.stdout for s in (db.s["first"], db.s["bootstrap"])), "Linux 泄漏")
        print(result.stderr, flush=True)
        check(result.returncode == 0 and "[SKIP]" in result.stderr and state(db, "t03browser") == "1\t1\t1",
              "Linux 未完成真实开户")
    finally:
        success(run(["docker", "stop", "-t", "1", worker]), "回收 Linux 测试容器")


def recovery(db, jar):
    """只在隔离副本通过测试代理丢弃 Java 的成功回执，核对真实事务已提交。"""
    proxy = db.work / "test-java"
    marker = db.work / "child"
    java = shlex.quote(str(Path(shutil.which(db.java)).resolve()))
    args = [TOOL / "bootstrap.sh", "--non-interactive", "--confirm", "--keys", "skip",
            "--python", sys.executable, "--java", proxy, "--jar", jar, "--profile", "local",
            "--host", "127.0.0.1", "--port", str(db.s["port"]), "--database", "t03run",
            "--user", "bootstrap", "--approval-dir", db.work / "deployment"]
    payload = (db.s["bootstrap"] + "\n" + db.s["first"] + "\n").encode()
    version = f'#!/bin/bash\nif [[ $1 == -version ]]; then exec {java} "$@"; fi\n'
    proxy.write_text(version + f'echo $$ > {shlex.quote(str(marker))}\nexec {java} "$@"\n')
    proxy.chmod(0o700)
    with subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
        proc.stdin.write(payload)
        proc.stdin.close()
        for _ in range(300):
            if marker.exists() and marker.stat().st_size:
                break
            time.sleep(.05)
        check(marker.exists(), "未观察到 Java 子进程")
        time.sleep(.25)
        proc.terminate()
        check(proc.wait(30) == 5, "中断未报告未知")
        try:
            os.kill(int(marker.read_text()), 0)
        except ProcessLookupError:
            pass
        else:
            raise RuntimeError("Java 子进程仍在")
    check(state(db, "t03run") == "0\t0\t0", "中断测试需要提交前状态")
    proxy.write_text(version + f'exec {java} "$@" >/dev/null\n')
    response = subprocess.run(args, input=payload, capture_output=True, timeout=150)
    check(response.returncode == 5 and "结果未知" in response.stderr.decode(), "丢失回执未安全停止")
    check(state(db, "t03run") == "1\t1\t1", "丢失回执未实际提交")
    print("Java interruption=5 reaped state=0/0/0 · lost receipt=5 committed=1/1/1", flush=True)


def verify(args):
    for name in list(os.environ):
        if name.startswith(("SPRING_", "REFERENCE_", "PLATFORM_")) or name in (
                "JAVA_TOOL_OPTIONS", "_JAVA_OPTIONS", "JDK_JAVA_OPTIONS"):
            del os.environ[name]
    os.umask(0o077)
    with tempfile.TemporaryDirectory(prefix="bst-verify-") as tmp:
        db = Instance(tmp)
        try:
            db.start(read_delivery(args.delivery))
            db.assert_container()
            for name in ("t03run", "t03browser"):
                db.grant_application(name)
            copy = db.work / "独立 副本" / "bootstrap-tool"
            shutil.copytree(TOOL, copy)
            preflight(db, copy)
            if args.recovery:
                recovery(db, args.jar)
                if args.linux:
                    linux(db, args.jar, args.linux)
                key_dir = db.work / "keys"
            else:
                navigation(db, args.jar)
                key_dir = wizard(db, args.jar)
                batch(db, args.jar, copy, args.key_tool, key_dir)
            db.retire_bootstrap()
            with server(db, args.jar, REFERENCE_AUTH_KEYS_DIRECTORY=str(key_dir)) as web:
                web.request("GET", "/api/auth/me", expected=401)
                web.login(LOGIN, db.s["first"])
                check(web.me()["userId"], "在线身份缺失")
                web.post("logout", token=web.token, expected=204)
                web.rejected_before_expiry(web.token)
                print("runtime PASS anonymous=401 login=200 me=200 logout=204 revoked=401")
        finally:
            if db.s.get("container"):
                db.assert_container()
                success(run(["docker", "stop", db.s["container"]]), "回收本轮 MySQL")
                print("本轮独享 MySQL 已回收")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("delivery", "jar", "key_tool"):
        parser.add_argument(field, type=lambda path: Path(path).resolve(strict=True))
    parser.add_argument("--recovery", action="store_true", help="独立实例验证中断及丢回执")
    parser.add_argument("--linux", type=Path, metavar="WHEEL", help="获准后在已有 Linux 镜像内离线安装并开户")
    args = parser.parse_args()
    if args.linux and not args.recovery:
        parser.error("--linux 需与 --recovery 同用")
    verify(args)
