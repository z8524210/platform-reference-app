"""同一隔离网络空间内的真实后端与 HTTP 驱动。只用本地镜像，服务仅监听容器内回环。"""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import tempfile
import time

from t03_http import Client
from t04_mysql import LOGIN, check, run, success
from t04_r02 import Browser


@contextmanager
def backend(lab, jar, db, port):
    lab.assert_lab()
    env = lab.env(db, 'runtime')
    env.update(SPRING_DATASOURCE_URL=lab.url(db).replace(':' + str(lab.s['port']) + '/', ':3306/'),
               REFERENCE_AUTH_KEYS_DIRECTORY='/keys', SERVER_PORT=str(port), TZ='Asia/Shanghai')
    check(env['SERVER_ADDRESS'] == '127.0.0.1', '仅限本轮回环')
    label = secrets.token_hex(16)
    cid_file = lab.work / (label + '.cid')
    command = ['docker', 'run', '--rm', '--log-driver=none', '--pull=never', '--network',
               'container:' + lab.s['container'], '--cidfile', str(cid_file), '--label', 'wp05.grant=' + label,
               '--mount', f'type=bind,src={jar},dst=/server.jar,readonly',
               '--mount', f'type=bind,src={lab.work}/keys,dst=/keys,readonly', '--entrypoint', 'java']
    for name in env:
        command.extend(['-e', name])
    command.extend(['eclipse-temurin:17-jre', '-showversion', '-jar', '/server.jar'])
    with tempfile.TemporaryFile(dir=lab.work) as log:
        proc = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                                env={**os.environ, **env})
        try:
            for _ in range(150):
                check(proc.poll() is None, '独占 Linux 后端提前退出')
                if cid_file.exists() and len(cid_file.read_text().strip()) == 64:
                    break
                time.sleep(.1)
            cid = cid_file.read_text().strip()
            check(re.fullmatch('[0-9a-f]{64}', cid), '容器标识不符')
            yield cid, log
        finally:
            if proc.poll() is None and cid_file.exists():
                cid = cid_file.read_text().strip()
                actual = success(run(['docker', 'inspect', '--format', '{{index .Config.Labels "wp05.grant"}}', cid]),
                                 '核对本轮服务')
                check(actual == label, '拒绝停止非本轮服务')
                success(run(['docker', 'stop', '--time', '30', cid]), '回收本轮服务')
            proc.wait(timeout=35)
            log.seek(0)
            output = log.read()
            check(all(lab.s[key].encode() not in output for key in ('runtime', 'first', 'bootstrap'))
                  and b'user-directory?' not in output and b'Parameters:' not in output,
                  '服务日志含敏感标记')
            version = re.search(rb'openjdk version "([\d.]+)"', output)
            check(version, '未识别运行时')
            print('Linux OpenJDK', version[1].decode())


def probe_threads(cid, log):
    # HotSpot 在 QUIT 时输出线程快照。只返回锁等待数，原文保留在匿名文件并在上下文结束时释放。
    from wp05_grant_cost import waiting_counts
    offset = os.fstat(log.fileno()).st_size
    success(run(['docker', 'kill', '--signal=QUIT', cid]), '读取本轮 HotSpot 等待状态')
    for _ in range(50):
        text = os.pread(log.fileno(), 8 * 1024 * 1024, offset).decode(errors='replace')
        if 'JNI global' in text:
            return waiting_counts(text)
        time.sleep(.05)
    raise RuntimeError('未获得本轮 HotSpot 线程状态')


def verify_linux(lab, jar, db, size, repeat):
    """库管理仍用原 Lab。驱动无 MySQL 口令或容器控制权，标准流只在进程内处理，关闭容器日志。"""
    port = 20000 + secrets.randbelow(40000)
    with backend(lab, jar, db, port) as (cid, log):
        command = ['docker', 'run', '--rm', '-i', '--log-driver=none', '--pull=never', '--network',
                   'container:' + lab.s['container'], '--mount',
                   f'type=bind,src={Path(__file__).resolve().parent},dst=/app/ops/verification,readonly',
                   'python:3.12-slim', 'python', '-Bu', '/app/ops/verification/wp05_grant_cost_linux.py']
        with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as client:
            def reply(data):
                client.stdin.write(json.dumps(data) + '\n')
                client.stdin.flush()

            reply([port, db, size, lab.s['first'], repeat])
            for line in client.stdout:
                if line.startswith('@'):
                    name, data = json.loads(line[1:])
                    if name == 'query':
                        statement, schema = data
                        check(schema in (None, db), '非本轮库')
                        reply(lab.query(statement, schema))
                    elif name == 'threads':
                        reply(probe_threads(cid, log))
                    else:
                        check(name == 'verify', '未知观察动作')
                        lab.assert_lab()
                        reply(True)
                else:
                    print(line.rstrip(), flush=True)
            check(client.wait(timeout=15) == 0, '隔离 HTTP 驱动失败')


def invoke(name, data=None):
    print('@' + json.dumps([name, data]), flush=True)
    return json.loads(input())


class Observer:
    def query(self, statement, schema=None):
        return invoke('query', [statement, schema])

    def assert_lab(self):
        check(invoke('verify'), '非本轮独占环境')


if __name__ == '__main__':
    from wp05_grant_cost import exercise
    port, db, size, password, repeat = json.loads(input())
    web = Client(port)
    for _ in range(200):
        try:
            web.csrf()
            break
        except OSError:
            time.sleep(.2)
    else:
        raise RuntimeError('未能启动 Linux 应用')
    admin, reader, writer = (Browser(web, LOGIN, password) for _ in range(3))
    exercise(Observer(), db, size, admin, reader, writer, lambda: invoke('threads'), repeat)
