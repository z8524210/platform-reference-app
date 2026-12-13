"""用已核对标签的 T04 临时容器验证两版 V003。只在夹具里构造存量、故障及授权，不连接外部数据库。"""
import hashlib
from pathlib import Path
from typing import Optional

from t04_mysql import APP, DB, check, success

UPGRADE = APP / 'sql/upgrade'
DML = APP / 'sql/time-01/V003__init_permission_policy.sql'
ORIGINAL = '1125c5eaab814498076bbf71f634e263de86a23e575376c14cc9764463599166'


def initialize(lab, db, original: Optional[Path] = None):
    """V001 已完成。两条路径只成功提交一次 V003，旧版主体刻意与开户主体不同。"""
    lab.assert_lab()
    def query(sql):
        return lab.query(sql, db)

    def deploy(sql):
        return lab.sql(sql, db, 'deploy')

    def refused(sql, key):
        result = deploy(sql)
        check(result.returncode != 0 and key in result.stderr and 'COMMITTED' not in result.stdout, key)

    script = DML.read_text()
    actor = lab.s['actor']
    if db == DB:
        check(original is not None and hashlib.sha256(original.read_bytes()).hexdigest() == ORIGINAL, '必须是 R02 原件')
        actor += 17
        script = f'SET @upgrade_actor={actor};\n' + original.read_text()
    else:
        # 撤销一项授权、停用一项权限。保留至初始化验收后，再由夹具恢复测试基线。
        query("""UPDATE permission_definition SET enabled=0 WHERE code='user:restore';
            DELETE rp FROM permission_role_permission rp JOIN permission_definition p ON p.id=rp.permission_id
            WHERE p.code='role:update'""")
        # 受限身份先被权限检查拒绝，独立核对结构确实缺失。
        check('reference_permission_policy' not in query('SHOW TABLES'), 'V002 尚未部署')
        refused(script, '1142')

    snapshot = """SELECT id,username,status,eligibility_version FROM user_account ORDER BY id;
        SELECT * FROM permission_role ORDER BY id;
        SELECT * FROM permission_subject_role ORDER BY subject_id,role_id;
        SELECT * FROM permission_definition WHERE code NOT IN ('permission:status:manage','permission:policy:manage') ORDER BY code;
        SELECT role_id,permission_id FROM permission_role_permission JOIN permission_definition ON id=permission_id
        WHERE code NOT IN ('permission:status:manage','permission:policy:manage') ORDER BY role_id,permission_id"""
    before = query(snapshot)
    success(lab.sql((UPGRADE / 'V002__permission_policy_schema.sql').read_text(), db), '执行 V002')
    query(f'GRANT SELECT ON {db}.reference_permission_policy TO deploy;'
          f'GRANT SELECT ON {db}.reference_permission_policy_audit TO deploy')
    if db != DB:
        # 同连接预置陈旧值时，未闭合门闩仍必须拒绝。
        closed = query("SELECT DATE_FORMAT(closed_at,'%Y-%m-%d %H:%i:%s.%f') FROM user_bootstrap")
        query('UPDATE user_bootstrap SET first_user_id=NULL,closed_at=NULL,closed_by=NULL WHERE id=1')
        refused(f"SET @initialization_actor={actor},@first_user_id={lab.s['first_id']};\n" + script, 'INVALID_BOOTSTRAP')
        query(f"""UPDATE user_bootstrap SET first_user_id={lab.s['first_id']},closed_at='{closed}',closed_by={actor} WHERE id=1;
                  UPDATE permission_role SET enabled=0 WHERE code='system-admin'""")
        refused(script, 'CHECK_SYSTEM_ROLE')
        query("UPDATE permission_role SET enabled=1 WHERE code='system-admin'")
        query("""INSERT INTO reference_permission_policy VALUES ('role:read',0,1,NOW(),2,NOW(),2)""")
        refused(script, 'CHECK_T04_BASELINE')
        check(query("SELECT delegable,additional_sensitive FROM reference_permission_policy") == '0\t1', '客户策略不变')
        query("DELETE FROM reference_permission_policy WHERE permission_code='role:read'")
    refused(script, '1142')
    check(query('SELECT COUNT(*) FROM permission_definition') == '14' and query(snapshot) == before
          and query('SELECT COUNT(*) FROM reference_permission_policy') == '0'
          and query('SELECT COUNT(*) FROM permission_role_permission') == ('14' if db == DB else '13'), '末段失败整笔回滚')
    query(f'GRANT INSERT ON {db}.reference_permission_policy TO deploy')
    residual = 'CREATE TEMPORARY TABLE r02_assert (id INT); CREATE TEMPORARY TABLE r02_defaults (id INT);\n'
    receipt = success(deploy(residual + script + '\n' + residual), '提交并核对临时表清理').split('\t')
    check(receipt[0] == 'COMMITTED' and receipt[1] == query('SELECT @@server_uuid') and receipt[2] == db
          and receipt[3].startswith('deploy@') and receipt[4] == str(actor), '核验回执与动态主体')
    if db != DB:
        check(receipt[-3:] == ['2','2','16'], '实际增量')
        refused(script, 'CHECK_T04_BASELINE')
    check(query(snapshot) == before and query('SELECT COUNT(*) FROM permission_audit') == '0', '原行和审计不变')
    check(query(f'SELECT COUNT(*),SUM(delegable),SUM(additional_sensitive) FROM reference_permission_policy '
                f'WHERE create_by={actor} AND update_by={actor}') == '16\t8\t0', '默认策略与审计主体')
    check(query(f"""SELECT COUNT(*) FROM permission_definition d JOIN permission_role_permission rp ON rp.permission_id=d.id
        JOIN permission_role r ON r.id=rp.role_id AND rp.scope_id=r.scope_id WHERE r.code='system-admin' AND r.scope_id=0
        AND d.code IN ('permission:policy:manage','permission:status:manage') AND d.create_by={actor} AND d.update_by={actor}""")
          == '2', '新增定义及系统绑定')
    if db != DB:
        query("""INSERT INTO permission_role_permission(scope_id,role_id,permission_id)
            SELECT 0,r.id,p.id FROM permission_role r,permission_definition p
            WHERE r.code='system-admin' AND p.code='role:update'""")
    query(f"""GRANT UPDATE (name,description,enabled,update_time,update_by) ON {db}.permission_definition TO runtime;
        GRANT SELECT,UPDATE (delegable,additional_sensitive,update_time,update_by) ON {db}.reference_permission_policy TO runtime;
        GRANT INSERT ON {db}.reference_permission_policy_audit TO runtime""")
    print(db, 'V003', 'R02 原件' if db == DB else '零参数', 'COMMITTED', receipt[3], actor, '2/2/16，原行一致，故障回滚')


def audit_schema(lab, db):
    """已完成任一版 V003 的库均只增建一张表。"""
    lab.assert_lab()
    success(lab.sql((UPGRADE / 'V004__grant_confirmation.sql').read_text(), db), '执行 V004')
    lab.query(f'GRANT INSERT ON {db}.reference_grant_confirmation TO runtime')
    check(lab.query("""SELECT COUNT(*),COUNT(NULLIF(column_comment,'')) FROM information_schema.columns
        WHERE table_schema=database() AND table_name LIKE 'reference_%'""", db) == '27\t27', '三表列注释')
    for sql in ('UPDATE user_bootstrap SET id=id WHERE 0', 'DELETE FROM permission_definition WHERE 0',
                'UPDATE permission_definition SET code=code WHERE 0', 'DELETE FROM reference_permission_policy_audit WHERE 0',
                'UPDATE reference_permission_policy_audit SET operator_id=1 WHERE 0',
                'INSERT INTO permission_definition (code) SELECT code FROM permission_definition WHERE 0',
                'CREATE TABLE unexpected_table(id INT)', 'SELECT * FROM reference_grant_confirmation',
                'DELETE FROM reference_grant_confirmation WHERE 0', 'UPDATE reference_grant_confirmation SET id=id WHERE 0'):
        denied = lab.sql(sql, db, 'runtime')
        check(denied.returncode and any(code in denied.stderr for code in ('1142','1143')), '运行账号越界 ' + sql)
    print(db, 'V004 及 10 项运行权限拒绝通过')
