"""标准库 PTY 驱动，逐个提示同步，永不把输入或完整缓冲写到失败信息。"""
import errno
import fcntl
import struct
import termios
import os
import pty
import select
import subprocess
import time


class Terminal:
    def __init__(self, args, **options):
        self.master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 40, 120, 0, 0))
        self.before = termios.tcgetattr(slave)[3]
        options.setdefault("env", {**os.environ, "TERM": "xterm-256color"})
        self.proc = subprocess.Popen(args, stdin=slave, stdout=slave, stderr=slave, **options)
        os.close(slave)
        self.output = b""
        self.position = 0

    def expect(self, label, reply=None, timeout=60):
        end = time.monotonic() + timeout
        marker = label.encode()
        while marker not in self.output[self.position:]:
            if not self.read(max(0, end - time.monotonic())):
                raise AssertionError(f"未观察到 {label}，进程状态 {self.proc.poll()}")
        self.position = self.output.index(marker, self.position) + len(marker)
        if reply is not None:
            os.write(self.master, (reply + "\n").encode())

    def read(self, timeout):
        if not select.select([self.master], [], [], timeout)[0]:
            return False
        try:
            data = os.read(self.master, 8192)
        except OSError as exc:
            if exc.errno != errno.EIO:
                raise
            return False
        self.output += data
        return bool(data)

    def finish(self, expected):
        while self.read(2):
            pass
        if self.proc.wait(timeout=10) != expected:
            raise AssertionError(f"退出码 {self.proc.returncode}，期望 {expected}")
        mask = termios.ECHO | termios.ICANON | termios.ISIG
        if (termios.tcgetattr(self.master)[3] ^ self.before) & mask:
            raise AssertionError("退出后未恢复回显、规范输入或信号")
        return self.output.decode().replace("\r", "")

    def __enter__(self):
        return self

    def __exit__(self, *_):
        if self.proc.poll() is None:
            self.proc.terminate()
            self.proc.wait(timeout=10)
        os.close(self.master)
