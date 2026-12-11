"""向导专用的字节、文件与子进程边界。仅由 bootstrap.sh 调用。"""
import hashlib
import json
import os
from pathlib import Path
import re
import signal
import stat
import subprocess
import sys
import tempfile
import termios
import unicodedata
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import check_database as db

FIELDS = ["actorId", "approvalId", "username", "nickname"]
SAFE_ENV = {"PATH": "/usr/bin:/bin", "LANG": "en_US.UTF-8" if sys.platform == "darwin" else "C.UTF-8"}
RETRY = {
    "USER_PASSWORD_REQUIRED": "请输入新密码",
    "USER_PASSWORD_TOO_SHORT": "新密码长度不能少于15个字符",
    "USER_PASSWORD_TOO_LONG": "新密码不能超过1024字节",
    "USER_PASSWORD_INVALID_FORMAT": "新密码包含不支持的字符或无效编码",
    "USER_PASSWORD_REJECTED": "新密码不符合要求",
}
STOP = {
    "USER_BOOTSTRAP_CLOSED": "首次账户引导不可用",
    "USER_CREDENTIAL_FAILURE": "凭据服务暂时不可用",
    "USER_PASSWORD_POLICY_FAILURE": "密码校验服务暂时不可用",
    "USER_INVALID_USERNAME": "用户名格式无效",
    "USER_INVALID_PROFILE": "用户资料格式无效",
    "USER_ACCESS_DENIED": "无权执行用户操作",
    "USER_USERNAME_TAKEN": "用户名已被使用",
}
UNCERTAIN = {
    "USER_STORAGE_FAILURE": "用户服务暂时不可用",
    "REFERENCE_BOOTSTRAP_FAILED": "请核对部署授权、密码输入和数据库就绪状态",
}


def require(condition):
    if not condition:
        raise ValueError()


def content_id(path):
    path = Path(path)
    require(path.is_file() and not path.is_symlink())
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def application(path):
    require(path.endswith(".jar") and not path.endswith(("-sources.jar", "-javadoc.jar", "-original.jar")))
    with ZipFile(path) as jar:
        manifest = jar.read("META-INF/MANIFEST.MF").decode().splitlines()
        require("Main-Class: org.springframework.boot.loader.launch.JarLauncher" in manifest
                and "Start-Class: com.platform.reference.ReferenceApplication" in manifest)
        for name in ("org/springframework/boot/loader/launch/JarLauncher.class",
                     "BOOT-INF/classes/com/platform/reference/ReferenceApplication.class",
                     "BOOT-INF/classes/com/platform/reference/iam/bootstrap/BootstrapCommand.class"):
            require(jar.read(name).startswith(b"\xca\xfe\xba\xbe"))
    return content_id(path)


def encode(fields):
    require(len(fields) == 4 and re.fullmatch("[0-9]{1,19}", fields[0])
            and 0 < int(fields[0]) < 2**63
            and re.fullmatch("[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}", fields[1]))
    lines = []
    for key, value in zip(FIELDS, fields):
        require(value.strip() and all(unicodedata.category(c) not in {"Cc", "Cf", "Zl", "Zp"} for c in value))
        lines.append(key + "=" + value.replace("\\", "\\\\").replace(" ", "\\ ") + "\n")
    raw = "".join(lines).encode()
    require(len(raw) <= 4096)
    return raw


def external(directory):
    """只预览无歧义的四行子集，不重写部署方提供的 Properties。"""
    path = Path(directory)
    require(path.is_absolute())
    ds = path.lstat()
    require(stat.S_ISDIR(ds.st_mode) and ds.st_uid == os.geteuid()
            and stat.S_IMODE(ds.st_mode) in (0o500, 0o700))
    fd = os.open(path / "approval.properties", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as source:
        fs = os.fstat(fd)
        require(stat.S_ISREG(fs.st_mode) and fs.st_uid == os.geteuid()
                and stat.S_IMODE(fs.st_mode) == 0o400 and fs.st_size <= 4096)
        raw = source.read(4097)
    require(len(raw) <= 4096)
    values = {}
    for line in raw.decode().replace("\r\n", "\n").removesuffix("\n").split("\n"):
        key, sep, value = line.partition("=")
        require(sep and key in FIELDS and key not in values and not value.startswith(" "))
        require(re.fullmatch(r"(?:[^\\]|\\[\\ :=#!])*", value))
        values[key] = re.sub(r"\\(.)", r"\1", value)
    fields = [values[k] for k in FIELDS]
    encode(fields)
    return fields, hashlib.sha256(raw).hexdigest()


def terminal_line(erase, clear, eof):
    # macOS 的规范行缓冲可能在 Java 字节边界之前截掉 LF。逐字节读取，
    # 只保留删除上个 UTF-8 字符和清空本行，信号仍由终端处理。
    buf = bytearray()
    while True:
        char = sys.stdin.buffer.read(1)
        require(char and char != eof)
        if char == b"\n":
            return bytes(buf) + char
        if char == erase:
            while buf and buf.pop() & 0xc0 == 0x80:
                continue
        elif char == clear:
            buf.clear()
        else:
            buf.extend(char)
            require(len(buf) <= 4096)


def secrets_input(count, tty=False):
    if tty:
        signal.signal(signal.SIGTERM, db.deadline)
        signal.signal(signal.SIGHUP, db.deadline)
        old = termios.tcgetattr(0)
        hidden = old.copy()
        hidden[3] &= ~(termios.ECHO | termios.ECHONL | termios.ICANON)
        hidden[6] = old[6].copy()
        hidden[6][termios.VMIN] = 1
        hidden[6][termios.VTIME] = 0
        termios.tcsetattr(0, termios.TCSAFLUSH, hidden)
        print("（无回显）> ", end="", file=sys.stderr, flush=True)
    else:
        signal.signal(signal.SIGALRM, db.deadline)
        signal.alarm(10)
    try:
        if tty:
            controls = old[6]
            raw = terminal_line(controls[termios.VERASE], controls[termios.VKILL], controls[termios.VEOF])
        else:
            raw = sys.stdin.buffer.read(8200)
        lines = raw.decode().split("\n")
        require(len(lines) == count + 1 and not lines[-1])
        require(all("\0" not in s and "\r" not in s and len(s.encode()) <= 4096 for s in lines))
        return lines[:-1]
    finally:
        if tty:
            termios.tcsetattr(0, termios.TCSAFLUSH, old)
            print(file=sys.stderr)
        else:
            signal.alarm(0)


def config(args, password):
    profile, host, port, database, user = args
    require(re.fullmatch("[1-9][0-9]{0,4}", port))
    data = dict(profile=profile, host=host, port=int(port), database=database, user=user, password=password)
    db.validate(data)
    return data


def parse_result(rc, raw):
    data = json.loads(raw.decode(), object_pairs_hook=db.unique_object)
    require(isinstance(data, dict) and type(data.get("success")) is bool)
    code = data.get("code")
    require(isinstance(code, str) and code in db.MESSAGES and data == db.result(code)
            and rc == (0 if data["success"] else 2))
    return code


def preflight(args):
    try:
        data = config(args, secrets_input(1)[0])
    except (TypeError, ValueError):
        print("DB_CONFIG_INVALID", db.MESSAGES["DB_CONFIG_INVALID"], file=sys.stderr)
        return 2
    try:
        run = subprocess.run([sys.executable, "-I", "-B", HERE / "check_database.py"],
                             input=json.dumps(data).encode(), capture_output=True, timeout=18)
        code = parse_result(run.returncode, run.stdout)
    except subprocess.TimeoutExpired:
        code = "DB_CONNECTION_TIMEOUT"
    except (ValueError, OSError):
        code = "DB_CHECK_FAILED"
    print(code, db.MESSAGES[code], file=sys.stderr)
    return 0 if code == "DB_CHECK_OK" else 2


def classify(rc, out, err, approval):
    receipts = [line for line in out.splitlines() if line.startswith("首次账户已创建".encode())]
    if rc == 0 and len(receipts) == 1 and re.fullmatch(
            "首次账户已创建 userId=[1-9][0-9]* approvalId=" + re.escape(approval), receipts[0].decode()):
        return 0, "[PASS] " + receipts[0].decode()
    if rc == 1 and not receipts:
        for table, status in ((RETRY, 10), (STOP, 4), (UNCERTAIN, 5)):
            for code, text in table.items():
                if err == f"引导失败：{text}\n错误码：{code}\n".encode():
                    return status, f"[FAIL] {code} · {text}"
    return 5, "[警告] 未取得可信开户回执"


def execute(args):
    """信号只请求停止。由本进程回收 Java，清理仅限本次创建且身份未变的文件。"""
    java, java_id, jar, jar_id, directory, digest, *fields = args[5:]
    db_password, password = secrets_input(2)
    data = config(args[:5], db_password)
    require(application(jar) == jar_id and content_id(java) == java_id)
    if directory:
        require(external(directory) == (fields, digest))
    payload = encode(fields)
    child = None
    interrupted = False
    owned = ds = fs = None
    status = 2
    message = "[FAIL] 未能准备批准文件或启动 Java"

    def stop(*_):
        nonlocal interrupted
        interrupted = True
        if child is not None and child.poll() is None:
            child.terminate()

    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(sig, stop)
    try:
        if not directory:
            directory = tempfile.mkdtemp(prefix="reference-bootstrap-", dir="/tmp")
            owned = Path(directory)
            ds = owned.lstat()
            file = owned / "approval.properties"
            with file.open("xb") as output:
                fs = os.fstat(output.fileno())
                output.write(payload)
                os.fchmod(output.fileno(), 0o400)
            require(external(directory)[0] == fields)
        url = "jdbc:mysql://{host}:{port}/{database}?sslMode=REQUIRED&connectTimeout=5000".format(**data)
        env = dict(SAFE_ENV, SPRING_CONFIG_LOCATION="classpath:/", SPRING_PROFILES_ACTIVE=data["profile"],
                   SPRING_DATASOURCE_URL=url, SPRING_DATASOURCE_USERNAME=data["user"],
                   SPRING_DATASOURCE_PASSWORD=db_password, SPRING_DATASOURCE_HIKARI_JDBCURL=url,
                   SPRING_DATASOURCE_HIKARI_USERNAME=data["user"], SPRING_DATASOURCE_HIKARI_PASSWORD=db_password,
                   SPRING_SQL_INIT_MODE="never", REFERENCE_DEPLOYMENT_DIR=directory)
        if interrupted:
            raise InterruptedError()
        child = subprocess.Popen([java, "-jar", jar, "--bootstrap-admin"], env=env, cwd="/",
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        status, message = 5, "[警告] Java 中断或回执不可用"
        if interrupted:
            child.terminate()
        out, err = child.communicate(password.encode() + b"\n", timeout=120)
        status, message = classify(child.returncode, out, err, fields[1])
    except Exception:
        if child is not None:
            status, message = 5, "[警告] Java 执行或回执解析异常"
        elif interrupted:
            status, message = 3, "[取消] Java 尚未启动"
    finally:
        if child is not None and child.poll() is None:
            child.kill()
            child.wait()
        if owned is not None:
            try:
                require(ds is not None and os.path.samestat(ds, owned.lstat()))
                if fs is not None:
                    require(os.path.samestat(fs, file.lstat()))
                    file.unlink()
                owned.rmdir()
            except (OSError, ValueError):
                status = 6 if status == 0 else 5
                message += "\n[警告] 临时授权清理未完成，请核验 /tmp 下本轮 " + owned.name
            else:
                message += "\n[PASS] 本轮临时授权已清理"
    print(message, file=sys.stderr)
    return status


def main(action, *args):
    if action == "driver":
        db.driver()
    elif action == "residue":
        for path in Path("/tmp").glob("reference-bootstrap-*"):
            if path.lstat().st_uid == os.geteuid():
                print("[警告] 发现同用户的临时授权目录，请核实既往作业和门闩状态，勿盲目重跑。", file=sys.stderr)
                break
    elif action == "jar":
        print(application(*args))
    elif action == "java":
        java = str(Path(args[0]).resolve(strict=True))
        run = subprocess.run([java, "-version"], env=SAFE_ENV, capture_output=True, timeout=8)
        require(run.returncode == 0 and re.search(rb'version "(17|21)(?:\.|")', run.stderr))
        require(not any(ord(c) < 32 for c in java))
        print(java)
        print(content_id(java))
    elif action == "id":
        print(content_id(*args))
    elif action == "preview":
        fields, digest = external(*args)
        print(*fields, digest, sep="\n")
    elif action == "local":
        print(hashlib.sha256(encode(args)).hexdigest())
    elif action == "secret":
        print(secrets_input(1, True)[0], end="")
    elif action == "batch":
        print(*secrets_input(2), sep="\n", end=".")
    elif action == "probe":
        return preflight(args)
    elif action == "run":
        return execute(args)
    else:
        return 2
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(*sys.argv[1:]))
    except (Exception, KeyboardInterrupt):
        sys.exit(2)
