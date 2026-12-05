#!/usr/bin/env python3
"""在一次性目录验证交付 JAR 的配置优先级、非交互失败和真实终端隐藏输入。"""
import os
from pathlib import Path
import pty
import secrets
import select
import shutil
import subprocess
import sys
import tempfile
import time


def run(jar, extra, *args):
    """清空继承的部署配置；拒绝场景在建立任何正常数据库会话之前结束。"""
    env = {key: value for key, value in os.environ.items() if not key.startswith('MIGRATION_')}
    java = Path(env['JAVA_HOME']) / 'bin/java' if 'JAVA_HOME' in env else 'java'
    return subprocess.run([str(java), '-jar', str(jar), *args], env={**env, **extra},
                          stdin=subprocess.DEVNULL, capture_output=True, timeout=20)


def reject(result, message):
    assert result.returncode != 0 and message.encode() in result.stderr, (result.returncode, message)


def terminal_test(jar, marker):
    """由子进程取得真正的控制终端；读到口令提示后才写入哨兵，检查整个终端记录。"""
    java = str(Path(os.environ['JAVA_HOME']) / 'bin/java') if 'JAVA_HOME' in os.environ else 'java'
    child, terminal = pty.fork()
    if child == 0:
        env = {k: v for k, v in os.environ.items() if not k.startswith('MIGRATION_')}
        os.execvpe(java, [java, '-jar', str(jar), 'info'], env)
    output = bytearray()
    sent = False
    deadline = time.monotonic() + 20
    try:
        while time.monotonic() < deadline:
            if not select.select([terminal], [], [], 0.25)[0]:
                continue
            try:
                chunk = os.read(terminal, 4096)
            except OSError:
                break
            if not chunk:
                break
            output.extend(chunk)
            if not sent and '迁移账号密码'.encode() in output:
                os.write(terminal, marker + b'\n')
                sent = True
        else:
            os.kill(child, 9)
            raise RuntimeError('终端口令验证超时')
    finally:
        os.close(terminal)
        _, status = os.waitpid(child, 0)
    # 端口 1 为测试用不可用端点。完成凭据输入后驱动失败，日志只能给出受控诊断。
    assert sent and os.waitstatus_to_exitcode(status) == 1 and marker not in output
    assert '操作失败'.encode() in output


def main():
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        jar = root / 'migration.jar'
        shutil.copyfile(sys.argv[1], jar)
        marker = secrets.token_hex(24).encode()
        reject(run(jar, {}, 'info'), 'MIGRATION_SCHEMA')
        config = root / 'migration.properties'
        config.write_text('migration.schema=isolated\nmigration.url=jdbc:mysql://127.0.0.1:1/isolated'
                          '?connectTimeout=200\nmigration.username=probe\n', encoding='utf-8')
        reject(run(jar, {}, 'info'), 'MIGRATION_PASSWORD')
        reject(run(jar, {'MIGRATION_USERNAME': ''}, 'info'), 'MIGRATION_USERNAME')
        reject(run(jar, {'MIGRATION_CONFIG': str(root / 'absent')}, 'info'), '无法读取数据库配置')
        reject(run(jar, {'MIGRATION_USERNAME': 'root'}, 'info'), '专用迁移账号')
        reject(run(jar, {'MIGRATION_URL': 'jdbc:mysql://127.0.0.1:1/isolated?password=x'}, 'info'),
               '未批准的连接参数')
        result = run(jar, {}, 'user', 'migrate', marker.decode())
        reject(result, '动作或审批编号')
        assert marker not in result.stderr + result.stdout
        terminal_test(jar, marker)
        with config.open('a') as out:
            out.write('migration.password=' + marker.decode() + '\n')
        result = run(jar, {}, 'validate')
        reject(result, '不支持的键')
        assert marker not in result.stdout + result.stderr
    print('PASS 配置文件、优先级、缺失配置、禁用 root、URL 口令及命令参数拒绝')
    print('PASS 无控制终端及时退出；真实 PTY 读取口令，随机哨兵从未出现在输出中')


if __name__ == '__main__':
    main()
