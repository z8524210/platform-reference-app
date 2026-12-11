"""仅依赖标准库。真实数据库与应用的断言见 ops/verification。"""
import json
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

from terminal import Terminal

TOOL = Path(__file__).resolve().parents[1]
ENTRY = TOOL / "bootstrap.sh"
CHECK = TOOL / "check_database.py"


class InputContract(unittest.TestCase):
    def test_invalid_config_never_connects_or_echoes(self):
        marker = ' "测\\试' + secrets.token_hex(12) + ' '
        config = dict(profile="local", host="127.0.0.1", port=3306,
                      database="qa", user="bootstrap", password=marker)
        for change in [dict(port=True), dict(port=65536), dict(host="localhost"),
                       dict(profile="prod"), dict(database="qa?x=y"), dict(user="root"),
                       dict(password="a\0b"), dict(sql="DELETE"), dict(port=0)]:
            result = subprocess.run([sys.executable, "-I", CHECK], capture_output=True,
                                    input=json.dumps({**config, **change}).encode(), timeout=5)
            self.assertTrue(result.returncode == 2 and not result.stderr)
            self.assertNotIn(marker.encode(), result.stdout)
            self.assertEqual(json.loads(result.stdout)["code"], "DB_CONFIG_INVALID")

    def test_help_and_no_tty(self):
        self.assertTrue(ENTRY.is_file())
        for cwd in (TOOL, TOOL.parent):
            help_text = subprocess.check_output([ENTRY, "--help"], cwd=cwd)
            self.assertIn("首次账户", help_text.decode())
            for args in ([], ["--unknown"], ["--non-interactive", "--confirm"]):
                run = subprocess.run([ENTRY, *args], cwd=cwd, input=b"", capture_output=True, timeout=5)
                self.assertEqual(run.returncode, 2)


class Wizard(unittest.TestCase):
    def test_missing_python_back_help_cancel(self):
        with Terminal([ENTRY, "--python", "/missing/python"]) as term:
            term.expect("解释器路径", ":h")
            term.expect("解释器路径", ":b")
            term.expect("解释器路径", ":q")
            self.assertIn("取消", term.finish(3))

    def test_copy_and_unusable_jar(self):
        with tempfile.TemporaryDirectory(prefix="工具 副本 ") as tmp:
            copy = Path(tmp) / "bootstrap-tool"
            shutil.copytree(TOOL, copy)
            jar = Path(tmp) / "sources.jar"
            with zipfile.ZipFile(jar, "w") as fake:
                fake.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
            with Terminal([copy / "bootstrap.sh", "--python", sys.executable, "--jar", jar],
                          cwd="/") as term:
                term.expect("应用 JAR 路径", ":q")
                self.assertNotIn("数据库密码", term.finish(3))

    def test_secret_bytes_and_terminal_limit(self):
        for value in (":q", '  中"\\ ' + secrets.token_hex(8), "a" * 1600):
            with Terminal([sys.executable, "-I", "-B", TOOL / "runtime.py", "secret"]) as term:
                term.expect("（无回显）> ", value)
                output = term.finish(0)
                self.assertTrue(output.endswith(value) and output.count(value) == 1)

    def test_invalid_batch_input(self):
        for raw in (b"one\n", b"one\ntwo", b"one\n\0two\n", b"one\ntwo\nthree\n", b"\xff\ntwo\n"):
            result = subprocess.run([sys.executable, "-I", "-B", TOOL / "runtime.py", "batch"],
                                    input=raw, capture_output=True, timeout=3)
            self.assertEqual((result.returncode, result.stdout, result.stderr), (2, b"", b""))
