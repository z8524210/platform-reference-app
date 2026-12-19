"""UX-R3 库级授权回归。只在本进程新建的独占 MySQL 中切换 partial_revokes。"""
import argparse
from contextlib import redirect_stdout
import os
from pathlib import Path
import tempfile
import traceback

from t04_mysql import DDL, check, run, success
from t04_r03_sql import grant_operation
import ux_r3_upgrade as labels
from wp05_reliability_cost import launch
import wp05_reliability_upgrade as wp05r
from wp05_upgrade_state import Matrix, digest


def prepare(lab, scripts, base, old):
    """只搭建结构夹具。旧登记表取自冻结的建表语句，整条业务升级另由 WP05R 升级入口验证。"""
    lab.assert_lab()
    ddl = DDL.read_text()
    if old:
        marker = 'CREATE TABLE reference_grant_operation ('
        source = wp05r.ADD.read_text()
        check(ddl.count(marker) == source.count(marker) == 1, '登记表定义不唯一')
        ddl = ddl.split(marker)[0] + marker + source.split(marker)[1].split(';')[0] + ';'
    pair = base, base + '__app'
    for db in pair:
        lab.query(f'CREATE DATABASE {db}')
        for name, data in scripts:
            success(lab.sql(data, db), '平台建表 ' + name)
        success(lab.sql(ddl, db), '客户建表')
        lab.query(f'GRANT SELECT ON {db}.user_account TO runtime')
    grant_operation(lab, base, wp05r=old)
    # 以普通库实授的登记表列权限为基准，两个库只改变库级授权方式。
    source = f'`{base}`.`{labels.OP}`'
    grants = [line for line in lab.query("SHOW GRANTS FOR 'runtime'@'%'").splitlines() if source in line]
    check(len(grants) == 1, '登记表列授权不唯一')
    lab.query(grants[0].replace(source, f'`{pair[1]}`.`{labels.OP}`'))
    return pair


def lockable(lab, db, allowed):
    """两个探针库均有表级 SELECT，使用实际 LOCK TABLES 区分库级授权是否生效。"""
    result = lab.sql('LOCK TABLES user_account READ; UNLOCK TABLES;', db, 'runtime')
    if allowed:
        success(result, '应能锁定指定库')
    else:
        check(result.returncode and ('1044' in result.stderr or '1142' in result.stderr), '未拒绝锁表')


def exercise(lab, db, neighbor, phase, partial):
    lab.assert_lab()
    escaped = db.replace('_', r'\_')
    exact, wrong = (db, escaped) if partial else (escaped, db)
    inspect = labels.inspection(lab, db, phase)

    def permit(pattern, grant):
        operation = 'GRANT' if grant else 'REVOKE'
        recipient = 'TO' if grant else 'FROM'
        lab.query(f'{operation} LOCK TABLES ON `{pattern}`.* {recipient} runtime')

    labels.reject(lab, db, inspect, 'privileges')
    if '_' in db:
        permit(wrong, True)
        lockable(lab, db, not partial)
        lockable(lab, neighbor, not partial)
        labels.reject(lab, db, inspect, 'privileges')
        permit(wrong, False)
    permit(exact, True)
    actual = lab.query("""SELECT HEX(table_schema) FROM information_schema.schema_privileges
        WHERE grantee=CONCAT(QUOTE('runtime'),'@',QUOTE('%')) AND privilege_type='LOCK TABLES'""")
    check(actual == exact.encode().hex().upper(), '库级授权元数据与预期不符')
    lockable(lab, db, True)
    lockable(lab, neighbor, False)
    labels.review(lab, db, phase)
    if not partial:
        # 本库已有合规授权时，另加覆盖本库及相似库的通配授权也必须拒绝。
        for wildcard in ([db[:-1] + '%', wrong] if '_' in db else [db[:-1] + '%']):
            permit(wildcard, True)
            lockable(lab, neighbor, True)
            labels.reject(lab, db, inspect, 'privileges')
            permit(wildcard, False)
        labels.review(lab, db, phase)
    if phase == 'WP05R':
        result = lab.query(wp05r.request(lab, db) + wp05r.REVIEW.read_text(), db)
        check(result.endswith('WP05R_EMPTY_CHECKED'), '原登记表检查失败')
        receipt = lab.query(inspect + '\n' + labels.ADD.read_text(), db)
        check(receipt.endswith('UXR3_LABELS_ADDED'), '登记表增量失败')
        cols = ','.join(labels.LABELS)
        lab.query(f'GRANT SELECT ({cols}), INSERT ({cols}) ON {db}.{labels.OP} TO runtime')
    permit(exact, False)
    print('PASS', 'ON' if partial else 'OFF', phase, db, 'SCHEMA_PRIVILEGES', exact, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('delivery', type=Path, help='已核准的五份平台 V1 交付目录')
    scripts = Matrix.delivery_scripts(parser.parse_args().delivery)
    os.umask(0o077)
    print('UXR3 review sha256', digest(labels.REVIEW.read_bytes()), flush=True)
    with tempfile.TemporaryDirectory(prefix='uxr3-schema-') as work:
        lab = Matrix(work)
        try:
            launch(lab)
            with redirect_stdout(None):  # 不记录一次性实例及模拟部署主体的标识
                lab.register()
            for partial in (False, True):
                lab.assert_lab()
                lab.query('SET GLOBAL partial_revokes=' + str(int(partial)))
                check(lab.query('SELECT @@global.partial_revokes') == str(int(partial)), '模式切换失败')
                for old in (False, True):
                    base = f'uxr3{int(partial)}{int(old)}'
                    pair = prepare(lab, scripts, base, old)
                    neighbor = pair[1].replace('_', 'x')
                    lab.query(f'CREATE DATABASE {neighbor}; CREATE TABLE {neighbor}.user_account LIKE {base}.user_account;'
                              f'GRANT SELECT ON {neighbor}.user_account TO runtime')
                    for db in pair:
                        for phase in (('WP05R', 'UPGRADED') if old else ('FRESH',)):
                            exercise(lab, db, neighbor, phase, partial)
        finally:
            if lab.s.get('container'):
                lab.assert_lab()
                success(run(['docker', 'stop', lab.s['container']]), '回收独占 MySQL')
    print('PASS 新装、原登记表和增量后库级权限，独占实例已回收')


if __name__ == '__main__':
    try:
        main()
    except (Exception, KeyboardInterrupt) as error:
        # 仅打印源文件和行号，避免输出 SQL、凭据和数据库回执。
        print(type(error).__name__, [(Path(f.filename).name, f.lineno)
                                    for f in traceback.extract_tb(error.__traceback__)])
        raise SystemExit(1)
