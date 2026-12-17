"""WP05 A27。按第一阶段随仓合成样本精确重建，复测同一管理员的查找与详情核对。"""
import argparse
import csv
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import tempfile

from t04_mysql import APP, LOGIN, Lab, check, run, success
from t04_r02 import FRESH, USERS, preview_server
from t05 import deploy


def compare(lab, args, evidence):
    lab.start_lab('+08:00')
    lab.assert_lab()
    lab.s['first_id'] = 67075
    for key in ('second', 'changed', 'reset'):
        lab.s[key] = secrets.token_hex(24)
    lab.save()
    lab.provision(args.delivery)
    deploy(lab, args)
    with (APP / 'docs/evidence/wp05/stage1/accounts.tsv').open() as source:
        rows = list(csv.reader(source, delimiter='\t'))[1:]
    check(len(rows) == 45 and rows[42][2] == 'night_043', '基准名单不符')

    with (APP / 'docs/evidence/wp05/stage1/permission-policy.tsv').open() as source:
        policy = {r[0]: r[1:] for r in list(csv.reader(source, delimiter='\t'))[1:]}
    check(len(policy) == 27 and policy['user:read'] == ['1', '0'], '基准策略不符')
    policy.update({'user:read': ['1', '1'], 'user:directory:read': ['1', '0']})

    def snapshot():
        actual = lab.query('SELECT id,username,nickname,status,eligibility_version FROM user_account ORDER BY id', FRESH)
        check([r.split('\t') for r in actual.splitlines()] == [r[1:] for r in rows], '基准名单不符')
        check(lab.query("""SELECT COUNT(*) FROM user_account WHERE id<>67075 AND avatar='sample.png'
                          AND phone IS NULL AND email IS NULL""", FRESH) == '44', '普通账户样本资料不符')
        applied = lab.query("""SELECT permission_code,delegable,additional_sensitive
                               FROM reference_permission_policy""", FRESH)
        check({r[0]: r[1:] for r in csv.reader(applied.splitlines(), delimiter='\t')} == policy, '策略差异不符')
        check(lab.query("SELECT subject_id FROM permission_subject_role", FRESH) == '67075', '角色分配不符')

    with preview_server(lab, args.jar, args.dist, evidence) as (web, admin):
        for index, uid, name, nickname, state, _ in rows[1:]:
            if index == '43':
                lab.query('ALTER TABLE user_account AUTO_INCREMENT=9007199254740993', FRESH)
            secret = secrets.token_hex(24)
            web.secret_values.add(secret)
            user = admin.call('POST', USERS, {'username': name, 'password': secret, 'profile': {'nickname': nickname, 'avatar': 'sample.png'}})
            check(user['id'] == uid, '顺序或长编号不符')
            if state == 'DISABLED':
                admin.call('PUT', f'{USERS}/{uid}/status', {'status': state}, 204)
        snapshot()
        result = subprocess.run(['node', 'tests/wp05-handoff.mjs'], cwd=APP / 'web', timeout=120,
                                env={**os.environ, 'WP05_ORIGIN': web.origin, 'WP05_EVIDENCE': str(evidence)},
                                input=json.dumps({'admin': {'username': LOGIN, 'password': lab.s['first']}}).encode())
        check(result.returncode == 0, '同岗浏览器复测失败')
        snapshot()
        print('PASS A27 同一名单、状态、资格版本、头像与角色分配，逐码策略只含两项预期差异，办理前后均核对成功')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('delivery', 'jar', 'tool', 'dist'):
        parser.add_argument(name, type=lambda p: Path(p).resolve(strict=True))
    parser.add_argument('batch')
    args = parser.parse_args()
    evidence = APP / '.local/evidence/wp05' / args.batch
    if not re.fullmatch('[a-zA-Z0-9_-]+', args.batch) or evidence.resolve() != evidence or evidence.exists():
        parser.error('需独立的新证据批次')
    os.umask(0o077)
    with tempfile.TemporaryDirectory(prefix='wp05-compare-') as work:
        lab = Lab(work)
        try:
            compare(lab, args, evidence)
        finally:
            if lab.s.get('container'):
                lab.assert_lab()
                success(run(['docker', 'stop', lab.s['container']]), '回收本轮独占 MySQL')


if __name__ == '__main__':
    main()
