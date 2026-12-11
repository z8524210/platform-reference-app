#!/usr/bin/env python3
"""AKT19：用本轮 Boot JAR、同批 SQL、独立 auth-key.sh 验证真实单实例在线轮换。"""
import argparse
import base64
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time

from t03_http import REFRESH, server
from t03_mysql import IMAGE, LOGIN, Instance, check, read_delivery, run, success


def signature(keys, token, kid):
    """单独验签以区分数学签名、当前信任和在线资格。令牌不进入命令行或日志。"""
    header, payload, proof = token.split(".")
    metadata = json.loads(base64.urlsafe_b64decode(header + "=="))
    check(metadata == {"alg": "RS256", "kid": kid, "typ": "platform-auth-at+jwt"}, "JWT 头或签发 kid 错误")
    with tempfile.NamedTemporaryFile(dir=keys.parent) as detached:
        detached.write(base64.urlsafe_b64decode(proof + "=="))
        detached.flush()
        result = subprocess.run(["openssl", "dgst", "-sha256", "-keyform", "DER", "-verify", keys / (kid + ".der"),
                                 "-signature", detached.name], input=f"{header}.{payload}".encode("ascii"),
                                capture_output=True, timeout=10)
        check(result.returncode == 0, "公钥独立验签失败")
    return json.loads(base64.urlsafe_b64decode(payload + "=="))["sid"]


def refresh(web, keys, kid, sid):
    """同一浏览器持有操作前的 Cookie。签发、刷新凭据和会话必须分别核对。"""
    previous = web.cookies[REFRESH]
    response, jar = web.post("refresh")
    web.inspect_refresh(jar)
    web.token = web.access(response)
    check(web.cookies[REFRESH] != previous, "未轮换一次性刷新凭据")
    check(signature(keys, web.token, kid) == sid, "轮换导致原会话被替换")
    check(web.me()["username"] == LOGIN, "刷新后的在线身份不符")
    return web.token


def manifest(keys, current, trusted, **until):
    """按工具的简单 Properties 子集核对完整状态，不依赖公钥顺序。"""
    lines = (keys / "keys.properties").read_text(encoding="ascii").splitlines()
    values = dict(line.split("=", 1) for line in lines)
    check(len(lines) == len(values), "清单属性重复")
    check(sorted(values.pop("trusted").split(",")) == sorted(trusted), "可信列表不符")
    check(values == {"current": current, **{"until." + k: v for k, v in until.items()}}, "签发或截止状态不符")


def invalid_snapshots(keys, web):
    """只在应急前对隔离夹具注入坏快照，核对真实验签及刷新拒绝，再恢复该夹具原件。"""
    plan = keys / "keys.properties"
    private = keys / "B.pk8"
    valid = plan.read_bytes()
    previous = web.cookies[REFRESH]
    for name, path, data in (
            ("缺少当前公钥", plan, b"current=B\ntrusted=A\n"),
            ("重复信任", plan, b"current=B\ntrusted=A,B,B\n"),
            ("错误截止时间", plan, valid + b"until.A=invalid\n"),
            ("当前密钥带截止", plan, valid + b"until.B=2099-01-01T00:00:00Z\n"),
            ("非法签发材料", private, b"invalid"),
            ("密钥不配对", private, (keys / "A.pk8").read_bytes())):
        original = keys.parent / "original"
        path.rename(original)
        try:
            path.write_bytes(data)
            path.chmod(0o400)
            web.me(expected=503)
            response, _ = web.post("refresh", expected=503)
            check(response["code"] == "AUTH_UNAVAILABLE" and web.cookies.get(REFRESH) == previous,
                  name + "未按权威故障保留刷新凭据")
        finally:
            original.replace(path)
        check(web.me()["username"] == LOGIN, name + "恢复后原会话不可用")
    print("6 种坏快照：本人查询/刷新均为 503，恢复后同一 JWT 为 200", flush=True)


def rotation(db, jar, tool):
    # T03 另有默认测试密钥。这里显式覆盖挂载位置，应用只使用本轮工具的全新目录。
    keys = db.work / "rotation"

    def change(command, kid, *options):
        result = run([tool, command, "--directory", keys, "--kid", kid, "--non-interactive", "--yes",
                      *options], cwd=db.work)
        success(result, command + " " + kid)
        check(result.stdout == (str(keys) + "\n" if "--print-path" in options else ""), command + " stdout 不符合契约")

    change("init", "A", "--print-path")
    manifest(keys, "A", ["A"])
    with server(db, jar, REFERENCE_AUTH_KEYS_DIRECTORY=str(keys)) as web:
        web.login(LOGIN, db.s["first"])
        old = web.token
        sid = signature(keys, old, "A")
        check(web.me()["username"] == LOGIN, "首次登录身份错误")
        change("prepare", "B")
        manifest(keys, "A", ["A", "B"])
        refresh(web, keys, "A", sid)
        change("activate", "B")
        manifest(keys, "B", ["A", "B"])
        second = refresh(web, keys, "B", sid)
        web.me(old)
        print("同一 JVM：init A → prepare A/A,B → activate B/A,B；旧 JWT、新 JWT 均为 200", flush=True)
        invalid_snapshots(keys, web)

        # 特意让测试截止早于 JWT 自然过期，用同一会话的新 JWT 作为对照；不调整机器时钟。
        cutoff = int(time.time()) + 20
        utc = datetime.fromtimestamp(cutoff, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        change("retire", "A", "--accept-until", utc)
        manifest(keys, "B", ["A", "B"], A=utc)
        web.me(old)
        check(time.time() < cutoff, "未在信任截止前取得过渡证据")
        time.sleep(max(0, cutoff - time.time()) + 0.05)
        web.rejected_before_expiry(old)
        web.me(second)
        change("retire", "A")
        manifest(keys, "B", ["B"])
        web.rejected_before_expiry(old)
        check(signature(keys, old, "A") == sid, "已退役的 JWT 数学签名应仍有效")
        print(f"A 截止 {utc} 前 200，截止后及清理为未知 kid 后均为 401，B 在线 200", flush=True)

        # 两个已泄漏 kid 与一个仍合法的过渡 kid 共存，确保应急没有扩大撤信范围。
        change("prepare", "C", "--bits", "2048")
        change("activate", "C")
        retained = refresh(web, keys, "C", sid)
        change("prepare", "D", "--bits", "4096")
        change("activate", "D")
        compromised = refresh(web, keys, "D", sid)
        for kid in ("B", "C"):
            change("retire", kid, "--accept-until", "2099-01-01T00:00:00Z")
        web.me(second)
        web.me(retained)
        change("emergency", "E", "--compromised-kid", "B", "--compromised-kid", "D")
        manifest(keys, "E", ["C", "E"], C="2099-01-01T00:00:00Z")
        web.rejected_before_expiry(second)
        web.rejected_before_expiry(compromised)
        web.me(retained)
        current = refresh(web, keys, "E", sid)
        print("应急移除 B、D 均 401，保留 C 为 200，原 Cookie 刷新出同会话 E，在线 200", flush=True)

        # 保存未消费的刷新凭据，注销后用全新 CSRF 再提交，避免仅验证浏览器清 Cookie。
        previous = web.cookies[REFRESH]
        _, jar_cookie = web.post("logout", token=current, expected=204)
        web.inspect_refresh(jar_cookie, cleared=True)
        web.rejected_before_expiry(current)
        check(signature(keys, current, "E") == sid, "已注销的 JWT 数学签名应仍有效")
        web.cookies[REFRESH] = previous
        response, jar_cookie = web.post("refresh", expected=401)
        web.inspect_refresh(jar_cookie, cleared=True)
        check(response["code"] == "AUTH_SESSION_REJECTED", "注销后刷新未按会话失效拒绝")
        state = db.query("SELECT COUNT(*), COUNT(revoked_at), SUM(replay_detected) FROM auth_session", "t03run")
        check(state == "1\t1\t0", "预期仅一个主动注销的会话，无重放撤销")
        print("注销 204，当前签名仍有效，在线/原刷新凭据均 401；会话/撤销/重放=1/1/0", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("jar", type=Path, help="已核验的参考应用可执行 JAR")
    parser.add_argument("delivery", type=Path, help="与本次制品核对过的 SQL 交付目录")
    parser.add_argument("tool", type=Path, help="可执行的 auth-key.sh")
    args = parser.parse_args()
    jar, tool = args.jar.resolve(strict=True), args.tool.resolve(strict=True)
    check(jar.is_file() and tool.is_file() and os.access(tool, os.X_OK), "需要正式 JAR 和可执行工具")
    scripts = read_delivery(args.delivery.resolve(strict=True))
    os.umask(0o077)
    # 不从调用终端继承应用、JVM、数据库或远程 Docker 覆盖配置。
    for key in set(os.environ) - {"HOME", "PATH", "JAVA_HOME", "LANG", "LC_ALL", "TMPDIR"}:
        del os.environ[key]
    endpoint = success(run(["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"]), "Docker 上下文")
    check(endpoint.startswith("unix:///"), "只允许本地 Docker 套接字")
    success(run(["docker", "image", "inspect", "--format", "{{.Id}}", IMAGE]), "检查本机 MySQL 镜像")
    print("JAR SHA-256", hashlib.sha256(jar.read_bytes()).hexdigest(), flush=True)
    with tempfile.TemporaryDirectory(prefix="reference-akt19-") as work:
        db = Instance(work)
        try:
            db.start(scripts)
            db.assert_container()
            db.grant_application("t03run")
            # 仅用现有非 Web 作业开一个临时账户，撤回部署授权后才启动在线实例。
            result = run([db.java, "-jar", jar, "--bootstrap-admin"], env={**os.environ, **db.env("t03run", "bootstrap")},
                         data=db.s["first"] + "\n", cwd=db.work)
            success(result, "隔离账户引导")
            check(db.s["first"] not in result.stdout + result.stderr, "引导输出含凭据")
            db.retire_bootstrap()
            rotation(db, jar, tool)
        finally:
            if db.s.get("container"):
                db.assert_container()
                success(run(["docker", "stop", db.s["container"]]), "回收本轮 MySQL")
    print("AKT19 PASS：本轮 JVM、容器、临时账户、密钥及凭据已回收")


if __name__ == "__main__":
    main()
