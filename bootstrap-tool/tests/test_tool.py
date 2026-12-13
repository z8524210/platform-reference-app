"""只依赖标准库和已构建的 Java 工具。测试输出不得包含秘密或终端原始缓冲。"""
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import tempfile
import unittest
import zipfile

from terminal import Terminal

TOOL = Path(__file__).resolve().parents[1]
JAR = TOOL / 'target/bootstrap-tool.jar'
ENTRY = ['java', '-jar', JAR]
CHECK = ENTRY + ['--check-db', '--database', 'qa', '--user', 'bootstrap', '--port', '3306']


class InputContract(unittest.TestCase):
    def test_invalid_config_never_connects_or_echoes(self):
        marker = ' "测\\试' + secrets.token_hex(12) + ' '
        for option, value in [('--port', 'true'), ('--port', '65536'), ('--port', '0'), ('--host', 'localhost?sslMode=DISABLED'),
                              ('--profile', 'prod,local'), ('--database', 'qa?x=y'), ('--user', 'root'), ('--sql', 'extra')]:
            args = list(CHECK)
            if option in args:
                args[args.index(option) + 1] = value
            else:
                args.extend([option, value])
            result = subprocess.run(args, capture_output=True, input=(marker + '\n').encode(), timeout=5)
            self.assertTrue(result.returncode == 2 and not result.stderr)
            self.assertNotIn(marker.encode(), result.stdout)
            self.assertEqual(json.loads(result.stdout)['code'], 'DB_CONFIG_INVALID')

    def test_help_and_no_tty(self):
        for cwd in (TOOL, TOOL.parent):
            help_text = subprocess.check_output(ENTRY + ['--help'], cwd=cwd).decode()
            for label in ('首次账户', '快速开始', '命令参数', '独立数据库预检', '非交互开户',
                          '向导操作', '退出状态', '安全注意事项', '--trust-store', 'VERIFY_IDENTITY'):
                self.assertIn(label, help_text)
            self.assertNotIn('\x1b', help_text)
            for code in '023456':
                self.assertRegex(help_text, rf'(?m)^  {code}  ')
            for args in ([], ['--unknown'], ['--non-interactive', '--confirm'], ['--python', 'x'],
                         ['--key-tool', 'x'], ['--java', 'x'], ['--jar', 'x', '--jar', 'y']):
                run = subprocess.run(ENTRY + args, cwd=cwd, input=b'', capture_output=True, timeout=5)
                self.assertEqual(run.returncode, 2)

    def test_invalid_pipe_and_timeout(self):
        for raw in (b'', b'one', b'one\n\0two\n', b'one\ntwo\n', b'\xff\n', b'a' * 4097 + b'\n',
                    b'a\0b\n', b'one\r\n', b'$' + b'{nested}\n'):
            result = subprocess.run(CHECK, capture_output=True, input=raw, timeout=5)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(json.loads(result.stdout)['code'], 'DB_CONFIG_INVALID')
        with subprocess.Popen(CHECK, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as child:
            child.stdin.write((secrets.token_hex(16) + '\n').encode())
            child.stdin.flush()
            self.assertEqual(child.wait(timeout=15), 2)
            self.assertIn('超时', json.loads(child.stdout.read())['message'])
        with tempfile.TemporaryFile() as ordinary:
            result = subprocess.run(CHECK, stdin=ordinary, capture_output=True, timeout=5)
            self.assertIn('管道', json.loads(result.stdout)['message'])


class Wizard(unittest.TestCase):
    def test_help_back_and_cancel(self):
        with Terminal(ENTRY) as term:
            for answer in (':h', ':b', ':q'):
                term.expect('应用 JAR 路径 >', answer)
            self.assertIn('取消', term.finish(3))

    def test_title_before_optional_probes(self):
        # 比较不同宿主环境标识的 PTY 字节；不等同于实际终端模拟器渲染。
        for program in ('Apple_Terminal', 'JetBrains-JediTerm', ''):
            env = dict(os.environ, TERM='xterm-256color', TERM_PROGRAM=program)
            with Terminal(ENTRY, env=env) as term:
                term.expect('应用 JAR 路径 >', ':q')
                output = term.finish(3)
                self.assertNotIn('$', output.partition('首次账户初始化')[0])
                self.assertIn('首次账户初始化', output)

    def test_copy_and_unusable_jar(self):
        with tempfile.TemporaryDirectory(prefix='工具 副本 ') as tmp:
            copy = shutil.copyfile(JAR, Path(tmp) / 'tool.jar')
            jar = Path(tmp) / 'customer.jar'
            with zipfile.ZipFile(jar, 'w') as fake:
                fake.writestr('META-INF/MANIFEST.MF', 'Manifest-Version: 1.0\nMain-Class: Example\n')
            with Terminal(['java', '-jar', copy, '--jar', jar], cwd='/') as term:
                term.expect('缺少开户协议')
                term.expect('应用 JAR 路径', ':q')
                self.assertNotIn('数据库密码', term.finish(3))

    def test_unsafe_terminal_rejected(self):
        with Terminal(ENTRY, env={**os.environ, 'TERM': 'dumb'}) as term:
            self.assertIn('安全输入', term.finish(2))
        with Terminal(CHECK) as term:
            self.assertIn('管道', term.finish(2))

    def test_runtime_closure(self):
        with zipfile.ZipFile(JAR) as jar:
            self.assertIsNone(jar.testzip())
            self.assertNotIn('org/springframework/', ''.join(jar.namelist()))
            self.assertIn('com/mysql/cj/jdbc/Driver.class', jar.namelist())
            self.assertIn('org/jline/reader/LineReader.class', jar.namelist())
            self.assertIn('META-INF/LICENSE-JLine.txt', jar.namelist())
            self.assertIn('LICENSE', jar.namelist())
            self.assertEqual([n for n in jar.namelist() if n.endswith('.sh')], ['auth-key.sh'])
            self.assertFalse(any(n.endswith(('.py', '.pem', '.pk8', '.key', 'approval.properties',
                                             'ReceiptFixture.class', 'CustomerEntry.class')) for n in jar.namelist()))
