from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


class Contracts(unittest.TestCase):
    def setUp(self):
        import runtime
        self.r = runtime

    def test_approval_roundtrip_and_protection(self):
        fields = ["1", "A.42", "qa.user", r" 张=三 : #!\x "]
        raw = self.r.encode(fields)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "approval.properties"
            path.write_bytes(raw)
            path.chmod(0o400)
            self.assertEqual(self.r.external(tmp)[0], fields)
            path.chmod(0o600)
            with self.assertRaises(ValueError):
                self.r.external(tmp)
            self.assertEqual(path.read_bytes(), raw)
        for bad in ["\nactorId=2", "a\0b", "\r", "文"*1500]:
            with self.assertRaises(ValueError):
                self.r.encode(fields[:3] + [bad])

    def test_only_correlated_success_or_exact_precommit_denial(self):
        receipt = "首次账户已创建 userId=8 approvalId=OK\n".encode()
        denial = "引导失败：请输入新密码\n错误码：USER_PASSWORD_REQUIRED\n".encode()
        for rc, out, err, want in [(0, receipt, b"", 0), (1, b"", denial, 10),
                                   (0, b"", b"", 5), (1, receipt, denial, 5),
                                   (1, b"", b"noise\n" + denial, 5), (-15, b"", denial, 5),
                                   (0, receipt.replace(b"OK", b"NO"), b"", 5),
                                   (1, b"", denial.replace(b"REQUIRED", b"FAILURE"), 5)]:
            self.assertEqual(self.r.classify(rc, out, err, "OK")[0], want)

    def test_bad_probe_receipts(self):
        for rc, output in [(0, b""), (0, b"{}"), (0, b'{"success":true,"code":"unknown"}'),
                           (1, b"{}"), (-9, b"null"), (0, b"not JSON")]:
            with self.assertRaises(ValueError):
                self.r.parse_result(rc, output)


class ProcessRecovery(unittest.TestCase):
    """故障注入只在临时副本使用测试进程，不提供生产调试开关。"""

    def setUp(self):
        import runtime
        import secrets
        import zipfile
        self.temp = tempfile.TemporaryDirectory(prefix="bst-run-")
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        self.java = self.folder / "java"
        self.jar = self.folder / "app.jar"
        self.marker = self.folder / "started"
        self.data = (secrets.token_hex(16) + "\n  " + secrets.token_hex(16) + "  \n").encode()
        self.r = runtime
        with zipfile.ZipFile(self.jar, "w") as jar:
            jar.writestr("META-INF/MANIFEST.MF", "Main-Class: org.springframework.boot.loader.launch.JarLauncher\n"
                         "Start-Class: com.platform.reference.ReferenceApplication\n")
            for name in ("org/springframework/boot/loader/launch/JarLauncher.class",
                         "BOOT-INF/classes/com/platform/reference/ReferenceApplication.class",
                         "BOOT-INF/classes/com/platform/reference/iam/bootstrap/BootstrapCommand.class"):
                jar.writestr(name, bytes.fromhex("cafebabe"))

    def command(self, body):
        self.java.write_text(f"#!{sys.executable}\n" + r"""
import sys, os, time
from pathlib import Path
p = Path(os.environ['REFERENCE_DEPLOYMENT_DIR'])
assert sys.argv[1] == '-jar' and sys.argv[3:] == ['--bootstrap-admin']
assert p.stat().st_mode & 0o777 == 0o700
assert (p/'approval.properties').stat().st_mode & 0o777 == 0o400
assert 'JAVA_TOOL_OPTIONS' not in os.environ
password = sys.stdin.buffer.read()
assert password.startswith(b'  ') and password.endswith(b'  \n')
for secret in (password.strip(), os.environ['SPRING_DATASOURCE_PASSWORD'].encode()):
    assert secret not in (p/'approval.properties').read_bytes()
    assert secret not in str(sys.argv).encode()
assert password.strip() not in str(os.environ).encode()
""" + f"Path({str(self.marker)!r}).write_text(str(p))\n" + body)
        self.java.chmod(0o700)
        return [sys.executable, "-I", "-B", self.r.__file__, "run",
                "local", "127.0.0.1", "3306", "qa", "bootstrap",
                self.java, self.r.content_id(self.java), self.jar, self.r.application(str(self.jar)),
                "", "", "1", "QA", "first", "测试"]

    def test_lost_receipt(self):
        result = subprocess.run(self.command("pass"), input=self.data, capture_output=True, timeout=5)
        self.assertEqual(result.returncode, 5)
        self.assertFalse(Path(self.marker.read_text()).exists())

    def test_cleanup_failure_keeps_unowned_file(self):
        result = subprocess.run(self.command("""(p/'other').touch()
print("首次账户已创建 userId=1 approvalId=QA")
"""), input=self.data, capture_output=True, timeout=5)
        directory = Path(self.marker.read_text())
        self.addCleanup(directory.rmdir)
        self.addCleanup((directory / "other").unlink)
        self.assertEqual(result.returncode, 6)
        self.assertIn("清理未完成", result.stderr.decode())
        self.assertFalse((directory / "approval.properties").exists())

    def test_signal_reaps_process_and_removes_approval(self):
        import time
        import signal
        for sig in (signal.SIGTERM, signal.SIGINT):
            self.marker.unlink(missing_ok=True)
            with subprocess.Popen(self.command("time.sleep(30)"), stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE) as p:
                p.stdin.write(self.data)
                p.stdin.close()
                for _ in range(100):
                    if self.marker.exists():
                        break
                    time.sleep(.02)
                self.assertTrue(self.marker.exists())
                p.send_signal(sig)
                self.assertEqual(p.wait(5), 5)
                self.assertFalse(Path(self.marker.read_text()).exists())

    def test_changed_inputs_never_start_java(self):
        for index in (11, 13):  # java 和 jar 的确认摘要
            cmd = self.command("pass")
            cmd[index] = "0" * 64
            run = subprocess.run(cmd, input=self.data, capture_output=True, timeout=5)
            self.assertEqual(run.returncode, 2)
            self.assertFalse(self.marker.exists())
        directory = self.folder / "external"
        directory.mkdir(mode=0o700)
        file = directory / "approval.properties"
        cmd = self.command("pass")
        file.write_bytes(self.r.encode(cmd[-4:]))
        file.chmod(0o400)
        cmd[-6:-4] = [directory, self.r.external(directory)[1]]
        file.chmod(0o600)
        file.write_bytes(self.r.encode(cmd[-4:-1] + ["修订后的目标"]))
        file.chmod(0o400)
        run = subprocess.run(cmd, input=self.data, capture_output=True, timeout=5)
        self.assertEqual(run.returncode, 2)
        self.assertFalse(self.marker.exists())
        self.assertTrue(file.exists())
