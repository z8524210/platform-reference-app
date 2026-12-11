#!/usr/bin/env python3
"""从 stdin 读取一个 UTF-8 JSON 对象，仅对本地 MySQL 执行 SELECT 1。"""
import json
import re
import signal
import ssl
import sys
from contextlib import closing

VERSION = "9.4.0"
MESSAGES = {
    "DB_CHECK_OK": "数据库连接、认证和 SELECT 1 通过",
    "DB_CONFIG_INVALID": "请检查 local、回环地址、端口、库名、专用账号和输入格式",
    "DB_DRIVER_MISSING": "需要 mysql-connector-python==" + VERSION,
    "DB_CONNECTION_FAILED": "连接失败，请核对地址、端口和网络可达性",
    "DB_CONNECTION_TIMEOUT": "预检超时，请核对网络及数据库响应",
    "DB_AUTH_FAILED": "身份认证失败，请核对账号、密码及登录来源",
    "DB_NOT_FOUND": "目标数据库不存在，请核对库名和交付记录",
    "DB_ACCESS_DENIED": "目标库访问被拒绝，请联系 DBA 核对授权",
    "DB_TLS_FAILED": "TLS 协商失败，请核对服务端 TLS 配置",
    "DB_QUERY_FAILED": "只读查询失败或返回值不符",
    "DB_CHECK_FAILED": "预检异常，请联系维护人员核查驱动和数据库",
}


def result(code):
    return dict(success=code == "DB_CHECK_OK", code=code, message=MESSAGES[code])


def unique_object(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError()
    return data


def validate(data):
    if not isinstance(data, dict) or set(data) != {
            "profile", "host", "port", "database", "user", "password"}:
        raise ValueError()
    if (data["profile"] != "local" or data["host"] != "127.0.0.1"
            or type(data["port"]) is not int or not 1 <= data["port"] <= 65535
            or not re.fullmatch(r"[a-zA-Z0-9_]{1,64}", data["database"])
            or not re.fullmatch(r"[a-zA-Z0-9_.-]{1,32}", data["user"])
            or data["user"].lower() in {"root", "runtime", "reference_runtime"}):
        raise ValueError()
    password = data["password"]
    if (not isinstance(password, str) or not 1 <= len(password.encode()) <= 4096
            or any(c in password for c in ("\0", "\r", "\n", "${"))):
        raise ValueError()  # Spring 会解析属性占位符，拒绝可能改变凭据的输入。


def driver():
    import mysql.connector as connector
    if connector.__version__ != VERSION:
        raise ImportError()
    return connector


def probe(data):
    try:
        connector = driver()
        from mysql.connector.constants import ClientFlag
    except ImportError:
        return "DB_DRIVER_MISSING"

    class LocalTLSConnection(connector.MySQLConnection):
        # 固定版本的纯 Python 驱动默认允许协商降级。在驱动完成握手解析、
        # 发送认证数据之前检查其标志。无自定义协议、认证或证书实现。
        def _do_handshake(self):
            super()._do_handshake()
            if not self.client_flags & ClientFlag.SSL:
                raise ssl.SSLError()

    querying = False
    try:
        params = {k: v for k, v in data.items() if k != "profile"}
        with closing(LocalTLSConnection(**params, connection_timeout=5, read_timeout=5,
                                        write_timeout=5, allow_local_infile=False)) as conn:
            if not conn.is_secure:
                return "DB_TLS_FAILED"
            querying = True
            with closing(conn.cursor()) as cursor:
                cursor.execute("SELECT 1")
                if cursor.fetchall() != [(1,)]:
                    return "DB_QUERY_FAILED"
        return "DB_CHECK_OK"
    except (TimeoutError, connector.errors.ReadTimeoutError, connector.errors.WriteTimeoutError,
            connector.errors.ConnectionTimeoutError):
        return "DB_CONNECTION_TIMEOUT"
    except ssl.SSLError:
        return "DB_TLS_FAILED"
    except connector.Error as exc:
        return {1044: "DB_ACCESS_DENIED", 1045: "DB_AUTH_FAILED", 1049: "DB_NOT_FOUND",
                2002: "DB_CONNECTION_FAILED", 2003: "DB_CONNECTION_FAILED",
                2026: "DB_TLS_FAILED", 3159: "DB_TLS_FAILED"}.get(
                    exc.errno, "DB_QUERY_FAILED" if querying else "DB_CHECK_FAILED")


def deadline(*_):
    raise TimeoutError()


def main():
    signal.signal(signal.SIGALRM, deadline)
    signal.alarm(15)
    try:
        raw = sys.stdin.buffer.read(32769)
        if len(raw) > 32768:
            raise ValueError()
        data = json.loads(raw.decode(), object_pairs_hook=unique_object)
        validate(data)
    except TimeoutError:
        return "DB_CONNECTION_TIMEOUT"
    except (ValueError, TypeError, RecursionError):
        return "DB_CONFIG_INVALID"
    return probe(data)


if __name__ == "__main__":
    try:
        code = main()
    except TimeoutError:
        code = "DB_CONNECTION_TIMEOUT"
    except Exception:
        code = "DB_CHECK_FAILED"
    signal.alarm(0)
    print(json.dumps(result(code), ensure_ascii=True))
    sys.exit(0 if code == "DB_CHECK_OK" else 2)
