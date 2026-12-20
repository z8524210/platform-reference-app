"""独占工作目录和非秘密恢复记录分离。仅按本批标签、挂载、镜像及所有权回收。"""
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import time

from wh_inputs import APP, MYSQL, Lab, docker, local_engine, require, regular

ROOT = APP / '.local'
RUNS = ROOT / 'evidence/l3-verify-01'
WORK = ROOT / 'wh-private'
SHOTS = ROOT / 'evidence/wp05'


def private(path):
    require(path.resolve() == path and path.is_dir() and path.stat().st_uid == os.getuid()
            and not path.stat().st_mode & 0o077, '私有目录缺失或归属、权限异常')


def prepare():
    for path in (ROOT, ROOT / 'evidence', RUNS, WORK, SHOTS):
        path.mkdir(mode=0o700, exist_ok=True)
        private(path)


def write(path, data):
    temp = path.with_suffix('.tmp-' + secrets.token_hex(6))
    with temp.open('x') as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2)
        stream.flush()
        os.fsync(stream.fileno())
    temp.replace(path)


def pending():
    for path in RUNS.iterdir():
        private(path)
        if not regular(path / 'summary.json') or not json.loads((path / 'summary.json').read_text()).get('released'):
            return path.name if re.fullmatch('[0-9a-f]{24}', path.name) else '未知批次'


class Batch(Lab):
    def __init__(self, batch, result):
        self.output = RUNS / batch
        self.output.mkdir(mode=0o700)
        self.record = dict(batch=batch, pid=os.getpid(), phase='准备', **result)
        self.note()
        work = WORK / batch
        work.mkdir(mode=0o700)
        self.shots = SHOTS / ('l3-verify-01-' + batch)
        super().__init__(work)

    def note(self, **values):
        self.record.update(values)
        write(self.output / 'summary.json', self.record)

    def before_create(self, label):
        write(self.work / 'owner.json', dict(label=label, batch=self.output.name))
        self.note(label=label, phase='创建中')

    def save(self):
        if self.s.get('container') and 'container' not in self.record:
            self.note(container=self.s['container'], phase='MySQL 就绪检查')
        super().save()


def alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False


def release(record):
    local_engine()
    batch, label = record['batch'], record.get('label')
    require(re.fullmatch('[a-f0-9]{24}', batch), '批次号不符')
    work = WORK / batch
    private(work)
    if label:
        owner = work / 'owner.json'
        require(re.fullmatch('[a-f0-9]{24}', label) and regular(owner)
                and json.loads(owner.read_text()) == dict(label=label, batch=batch), '归属标识不一致，保留现场')
        def matching():
            return docker('ps', '-aq', '--no-trunc', '--filter', 'label=reference.t04=' + label).splitlines()
        ids = matching()
        require(len(ids) <= 1, '归属冲突，保留现场')
        if ids:
            cid, = ids
            meta, = json.loads(docker('inspect', cid))
            mounts = [m for m in meta['Mounts'] if m['Destination'] == '/run/secrets/mysql-root']
            require(meta['Id'] == cid == record.get('container', cid) and meta['Image'] == MYSQL
                    and meta['Config']['Labels']['reference.t04'] == label and meta['HostConfig']['AutoRemove']
                    and len(mounts) == 1 and not mounts[0]['RW']
                    and mounts[0]['Source'].removeprefix('/host_mnt') == str(work / 'root-pass'),
                    '标签、挂载或实际容器不匹配，保留现场')
            docker('stop', cid)
            for _ in range(20):
                if not matching():
                    break
                time.sleep(.2)
            require(not matching(), '容器仍在')
            record['removed'] = cid
        elif 'container' in record:
            require(not docker('ps', '-aq', '--filter', 'id=' + record['container']), '已登记容器归属变化')
    else:
        require(not any(work.iterdir()) and 'container' not in record, '缺归属，保留现场')
    shutil.rmtree(work)
    require(not work.exists(), '私有工作目录仍在')


def recover(batch):
    require(re.fullmatch('[a-f0-9]{24}', batch), '需要原批次号')
    output = RUNS / batch
    private(output)
    path = output / 'summary.json'
    require(regular(path), '缺批次记录')
    record = json.loads(path.read_text())
    require(record['batch'] == batch and not record.get('released') and record.get('label'), '已回收或缺归属')
    require(record['pid'] > 1 and not alive(record['pid']) and not alive(-record['pid']),
            '原进程或同组子进程仍在，禁止清理')
    require(record.get('phase') != '创建中' or docker('ps', '-aq', '--filter', 'label=reference.t04=' + record['label']),
            '创建结果未明，保留现场')
    release(record)
    record.update(passed=False, released=True, recovery='中断或回收失败后核实归属，已回收，原结果无效')
    write(path, record)
    print(batch, record['recovery'])
