"""仅在 T04 独占容器核对新装目录、实际授权目标、默认策略及最小运行权限。"""
import re

from t04_mysql import INIT, check, success

READS = {'role:read', 'permission:read', 'user:directory:read', 'user:read', 'product:read',
         'warehouse:read', 'organization:read'}
USER_WRITES = {'user:create', 'user:update', 'user:disable', 'user:restore', 'user:reset-password'}
WRITES = USER_WRITES | {'product:create', 'product:update', 'product:status',
                       'warehouse:create', 'warehouse:update', 'warehouse:status'}
CORE = {'role:create', 'role:update', 'role:enable', 'role:disable', 'role:permission:manage',
        'user:role:manage', 'permission:status:manage', 'permission:policy:manage',
        'organization:manage', 'warehouse:scope:manage'}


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
    check(counts == '28\t1\t28\t28\t0\t0\t0', '角色、目录、策略或额外记录不符')
    check(query('SELECT subject_id,read_mode,write_mode,version FROM reference_warehouse_scope')
          == f'{first}\tALL\tALL\t1', '首账户必须显式全仓查看、全仓维护')
    # 同一提交后的只读计数共用一次客户端调用。逐表断言，缺行或多行也失败。
    empty = ('reference_product', 'reference_warehouse', 'reference_warehouse_scope_item',
             'organization_unit', 'organization_position', 'organization_assignment', 'audit_event')
    audited = ('permission_definition', 'permission_role', 'permission_subject_role', 'reference_permission_policy',
               'reference_warehouse_scope')
    checks = [f'SELECT COUNT(*) FROM {table}' for table in empty]
    checks.extend(f"""SELECT COUNT(*) FROM {table} WHERE create_by<>{actor} OR update_by<>{actor}
              OR create_time<>'{changed}' OR update_time<>'{changed}'""" for table in audited)
    for table, count in zip(empty + audited, query(';\n'.join(checks)).splitlines(), strict=True):
        check(count == '0', ('不得预置业务数据：' if table in empty else '审计字段不符：') + table)
    # 展示文案逐码对照新装原件。资格分类和策略值另按管理契约判定，不从 INSERT 反推。
    labels = re.findall(r"^\s*\('([^']+)', '([^']+)', '([^']+)', 1, @changed_at,",
                        INIT.read_text(encoding='utf-8'), re.MULTILINE)
    check(len(labels) == 28 and {row[0] for row in labels} == READS | WRITES | CORE,
          '新装原件的权限定义与管理契约不符')
    actual = query(f"""SELECT d.code,d.name,d.description,p.delegable,p.additional_sensitive
        FROM permission_definition d
        JOIN permission_role_permission rp ON rp.permission_id=d.id
        JOIN reference_permission_policy p ON p.permission_code=d.code
        WHERE rp.scope_id=0 AND rp.role_id={role} AND d.enabled=1
          AND CHAR_LENGTH(TRIM(d.name))>0 AND CHAR_LENGTH(TRIM(d.description))>0""")
    expected = [f"{code}\t{name}\t{description}\t{int(code not in CORE)}\t{int(code == 'user:read')}"
                for code, name, description in labels]
    check(sorted(actual.splitlines()) == sorted(expected), '28 项文案、启用、绑定、委派及附加敏感必须逐码匹配')
    print(db, 'V002 已提交，28 项精确授权、18+10 项策略，仅完整读取附加敏感，显式 ALL/ALL，首账户',
          first, '审计主体', actor, '会话时间', changed)
    return receipt


def initialize(lab, db):
    """全新库真实开户后执行唯一 DML，并在新连接复核终态。"""
    lab.assert_lab()
    account = 'SELECT id,status,eligibility_version FROM user_account ORDER BY id; SELECT * FROM user_bootstrap'
    before = lab.query(account, db)
    receipt = verify_initialization(lab, db, success(lab.initialize(db), '执行 V002'))
    check(lab.query(account, db) == before, '开户记录或门闩变化')
    return receipt


def grant_operation(lab, db, *, wp05r=False):
    """旧版仅用原列。新版额外可读和首次写入登记名称、编码，只能更新受理和关闭时间。"""
    lab.assert_lab()
    check(re.fullmatch(r'[a-z0-9]+', db), '临时库名非法')
    labels = '' if wp05r else ',role_name,role_code,permission_name,permission_code'
    lab.query(f"""GRANT SELECT (row_seq,operation_id,slot,scope_id,family,key1,key2,actor_id,registration_key,
        action,expected,confirmation_type,parameter_hash,confirmation_hash,predecessor,result,created_at,
        claimed_at,closed_at,expires_at,active{labels}),
        INSERT (operation_id,slot,scope_id,family,key1,key2,actor_id,registration_key,
        protocol,action,expected,confirmation_type,parameter_hash,confirmation_hash,predecessor,result,reason,basis_hash{labels}),
        UPDATE (claimed_at,closed_at) ON {db}.reference_grant_operation TO runtime""")


def audit_schema(lab, db, *, legacy=False, wp05r=False):
    """建表、开户和初始化完成后按职责授权，验证运行账号不能删除主数据、修改审计或越权任职。"""
    lab.assert_lab()
    lab.query(f"""GRANT UPDATE (name,description,enabled,update_time,update_by) ON {db}.permission_definition TO runtime;
        GRANT SELECT,UPDATE (delegable,additional_sensitive,update_time,update_by) ON {db}.reference_permission_policy TO runtime;
        GRANT INSERT ON {db}.reference_permission_policy_audit TO runtime;
        GRANT INSERT ON {db}.reference_grant_confirmation TO runtime;
        GRANT SELECT,INSERT,UPDATE (name,description,enabled,version,update_time,update_by)
            ON {db}.reference_product TO runtime;
        GRANT SELECT,INSERT,UPDATE (name,organization_id,address,description,enabled,version,update_time,update_by)
            ON {db}.reference_warehouse TO runtime;
        GRANT SELECT,INSERT,UPDATE (read_mode,write_mode,version,update_time,update_by)
            ON {db}.reference_warehouse_scope TO runtime;
        GRANT SELECT,INSERT,DELETE ON {db}.reference_warehouse_scope_item TO runtime""")
    if not legacy:
        check(lab.query('SELECT COUNT(*) FROM reference_grant_operation', db) == '0', '不允许初始办理记录')
        grant_operation(lab, db, wp05r=wp05r)
    expected = '7\t61\t61' if legacy else ('8\t85\t85' if wp05r else '8\t89\t89')
    check(lab.query("""SELECT COUNT(DISTINCT table_name),COUNT(*),COUNT(NULLIF(column_comment,'')) FROM information_schema.columns
        WHERE table_schema=database() AND table_name LIKE 'reference_%'""", db) == expected, '自有表列注释')
    forbidden = ('UPDATE user_bootstrap SET id=id WHERE 0', 'DELETE FROM permission_definition WHERE 0',
                'UPDATE permission_definition SET code=code WHERE 0', 'DELETE FROM reference_permission_policy_audit WHERE 0',
                'UPDATE reference_permission_policy_audit SET operator_id=1 WHERE 0',
                'INSERT INTO permission_definition (code) SELECT code FROM permission_definition WHERE 0',
                'CREATE TABLE unexpected_table(id INT)', 'SELECT * FROM reference_grant_confirmation',
                'DELETE FROM reference_grant_confirmation WHERE 0', 'UPDATE reference_grant_confirmation SET id=id WHERE 0',
                'DELETE FROM reference_product WHERE 0', 'DELETE FROM reference_warehouse WHERE 0',
                'UPDATE reference_product SET code=code WHERE 0', 'UPDATE reference_product SET unit=unit WHERE 0',
                'UPDATE reference_warehouse SET code=code WHERE 0',
                'UPDATE reference_warehouse_scope SET subject_id=subject_id WHERE 0',
                'UPDATE reference_warehouse_scope_item SET can_write=1 WHERE 0',
                'DELETE FROM reference_warehouse_scope WHERE 0', 'UPDATE audit_event SET id=id WHERE 0',
                'DELETE FROM audit_event WHERE 0', 'UPDATE organization_assignment SET id=id WHERE 0',
                'UPDATE organization_position SET id=id WHERE 0', 'DELETE FROM organization_unit WHERE 0')
    if not legacy:
        forbidden += ('SELECT protocol FROM reference_grant_operation WHERE 0',
                      'SELECT reason FROM reference_grant_operation WHERE 0',
                      'SELECT basis_hash FROM reference_grant_operation WHERE 0',
                      'DELETE FROM reference_grant_operation WHERE 0',
                      'UPDATE reference_grant_operation SET result=NULL WHERE 0',
                      'UPDATE reference_grant_operation SET parameter_hash=NULL WHERE 0',
                      'INSERT INTO reference_grant_operation (row_seq) SELECT row_seq FROM reference_grant_operation WHERE 0')
        if not wp05r:
            forbidden += tuple(f'UPDATE reference_grant_operation SET {column}=NULL WHERE 0'
                               for column in ('role_name', 'role_code', 'permission_name', 'permission_code'))
    for sql in forbidden:
        denied = lab.sql(sql, db, 'runtime')
        check(denied.returncode and any(code in denied.stderr for code in ('1142','1143')), '运行账号越界 ' + sql)
    print(db, f'V001 {expected.split()[0]} 表及 {len(forbidden)} 项运行权限拒绝通过')
