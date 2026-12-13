"""仅在 T04 独占容器核对新装目录、实际授权目标、默认策略及最小运行权限。"""
from t04_mysql import check, success

READS = {'role:read', 'permission:read', 'user:read'}
WRITES = {'user:create', 'user:update', 'user:disable', 'user:restore', 'user:reset-password'}
CORE = {'role:create', 'role:update', 'role:enable', 'role:disable', 'role:permission:manage',
        'user:role:manage', 'permission:status:manage', 'permission:policy:manage'}


def verify_initialization(lab, db, output):
    """只读核验本次提交，编码和每条策略独立与管理契约比较，不依赖自增起点和插入顺序。"""
    def query(sql):
        return lab.query(sql, db)

    actor, first = lab.s['actor'], lab.s['first_id']
    role, changed = query("""SELECT id,create_time FROM permission_role WHERE scope_id=0
        AND code='system-admin' AND enabled=1 AND name='系统管理员' AND description IS NULL""").split('\t')
    receipt = output.strip().split('\t')
    check(receipt == ['deploy@%', str(actor), db, query('SELECT @@server_uuid'), str(first), role, changed,
                      'COMMITTED'], '提交回执与实际归属不符')
    check(query("""SELECT subject_id,scope_id,role_id,membership_id,tenant_version FROM permission_subject_role""")
          == f'{first}\t0\t{role}\tNULL\tNULL', '系统角色必须只分配给真实首账户')
    counts = query("""SELECT (SELECT COUNT(*) FROM permission_definition), (SELECT COUNT(*) FROM permission_role),
        (SELECT COUNT(*) FROM permission_role_permission), (SELECT COUNT(*) FROM reference_permission_policy),
        (SELECT COUNT(*) FROM permission_audit), (SELECT COUNT(*) FROM reference_permission_policy_audit),
        (SELECT COUNT(*) FROM reference_grant_confirmation)""")
    check(counts == '16\t1\t16\t16\t0\t0\t0', '角色、目录、策略或额外记录不符')
    for table in ('permission_definition', 'permission_role', 'permission_subject_role', 'reference_permission_policy'):
        check(query(f"""SELECT COUNT(*) FROM {table} WHERE create_by<>{actor} OR update_by<>{actor}
              OR create_time<>'{changed}' OR update_time<>'{changed}'""") == '0', '审计字段不符：' + table)
    actual = query(f"""SELECT d.code, p.delegable FROM permission_definition d
        JOIN permission_role_permission rp ON rp.permission_id=d.id
        JOIN reference_permission_policy p ON p.permission_code=d.code
        WHERE rp.scope_id=0 AND rp.role_id={role} AND d.enabled=1 AND p.additional_sensitive=0
          AND CHAR_LENGTH(TRIM(d.name))>0 AND CHAR_LENGTH(TRIM(d.description))>0""")
    check(set(actual.splitlines()) == {code + '\t1' for code in READS | WRITES} | {code + '\t0' for code in CORE},
          '16 项编码、绑定与策略必须逐项匹配')
    print(db, 'V002 已提交，16 项精确授权、8+8 项策略，首账户', first, '审计主体', actor, '会话时间', changed)
    return receipt


def initialize(lab, db):
    """全新库真实开户后执行唯一 DML，并在新连接复核终态。"""
    lab.assert_lab()
    account = 'SELECT id,status,eligibility_version FROM user_account ORDER BY id; SELECT * FROM user_bootstrap'
    before = lab.query(account, db)
    receipt = verify_initialization(lab, db, success(lab.initialize(db), '执行 V002'))
    check(lab.query(account, db) == before, '开户记录或门闩变化')
    return receipt


def audit_schema(lab, db):
    """建表、开户和初始化完成后按列授权，再验证十项运行账号拒绝。"""
    lab.assert_lab()
    lab.query(f"""GRANT UPDATE (name,description,enabled,update_time,update_by) ON {db}.permission_definition TO runtime;
        GRANT SELECT,UPDATE (delegable,additional_sensitive,update_time,update_by) ON {db}.reference_permission_policy TO runtime;
        GRANT INSERT ON {db}.reference_permission_policy_audit TO runtime;
        GRANT INSERT ON {db}.reference_grant_confirmation TO runtime""")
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
    print(db, 'V001 三表及 10 项运行权限拒绝通过')
