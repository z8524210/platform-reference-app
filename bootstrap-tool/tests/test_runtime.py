"""旧 runtime 合约迁至 ContractTest 和实库编排。这里从独立 JVM 验证终端与输入边界。"""
import os
from pathlib import Path
import secrets
import subprocess
import tempfile
import termios
import unittest
import zipfile

from terminal import Terminal
from test_tool import ENTRY, JAR


class ProcessRecovery(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='首账户 验证 ')
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        self.jar = self.folder / '客户 应用.jar'
        # 借用有效入口字节，仅供只读选择。不会执行该 JAR 或连接数据库。
        entry = 'com/platform/bootstrap/BootstrapCli.class'
        with zipfile.ZipFile(JAR) as tool, zipfile.ZipFile(self.jar, 'w') as jar:
            jar.writestr('META-INF/MANIFEST.MF', 'Manifest-Version: 1.0\nPlatform-Bootstrap-Protocol: 1\n'
                         'Main-Class: com.platform.bootstrap.BootstrapCli\n\n')
            jar.writestr(entry, tool.read(entry))
        self.approval = self.folder / 'approval.properties'
        self.approval.write_text('actorId=1\napprovalId=QA\nusername=first\nnickname=测试\n')
        self.approval.chmod(0o400)
        self.command = ENTRY + ['--non-interactive', '--confirm', '--jar', self.jar, '--approval-dir', self.folder,
                                '--port', '3306', '--database', 'qa', '--user', 'bootstrap', '--keys', 'skip']

    def test_interrupt_secret_and_editing(self):
        with Terminal(ENTRY, cwd=self.folder) as term:
            term.expect('应用 JAR 路径 >', '客户\t')
            term.expect('Spring Profile [local]', '')
            term.expect('数据库地址 [127.0.0.1]', '')
            term.expect('数据库端口 [3306]', '')
            term.expect('数据库名 >', 'qa')
            term.expect('开户专用账号 >', 'bootstrap')
            term.expect('数据库密码（无回显）')
            self.assertFalse(termios.tcgetattr(term.master)[3] & termios.ECHO)
            marker = secrets.token_hex(24)
            os.write(term.master, (marker + '\x03').encode())
            output = term.finish(3)
            self.assertTrue(marker not in output and '取消' in output)

    def test_two_lines_must_be_exact_before_preflight(self):
        first = secrets.token_hex(12).encode()
        for suffix in (b'', b'\n', b'\nx', b'\nx\nextra\n', b'\n\0\n', b'\n\xff\n', b'\n' + b'a'*4097 + b'\n'):
            result = subprocess.run(self.command, input=first + suffix, capture_output=True, timeout=6)
            self.assertTrue(result.returncode == 2 and '秘密输入' in result.stderr.decode())
            self.assertFalse(first in result.stdout + result.stderr)
        self.assertEqual(self.approval.stat().st_mode & 0o777, 0o400)

    def test_symlink_and_approval_replaced(self):
        target = self.approval.rename(self.folder / 'original')
        self.approval.symlink_to(target)
        result = subprocess.run(self.command, input=b'', capture_output=True, timeout=5)
        self.assertEqual(result.returncode, 2)
        self.assertIn('禁止链接', result.stderr.decode())
        self.assertTrue(target.exists())
