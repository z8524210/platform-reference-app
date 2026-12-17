"""WP05 实库对账及回执。仅操作本批 MySQL 中新建的样本，备份和凭据不写入报告。"""
import hashlib
import re
import secrets
from pathlib import Path

from t04_mysql import APP, DB, REFERENCE, RUNTIME, Lab, check, success
from wp01_upgrade import snapshot


UPGRADE = APP / 'sql/upgrade/WP05__upgrade_user_directory.sql'
REVIEW = UPGRADE.with_name('WP05__review_user_directory.sql')
DELTA = ('permission_definition', 'permission_role_permission', 'reference_permission_policy')
TABLES = set(RUNTIME) | set(REFERENCE)
DIRECTORY = 'user:directory:read'
FULL = 'user:read'


def digest(data):
    return hashlib.sha256(data).hexdigest()


class Matrix(Lab):
    """从 WP01 交接同库及可恢复副本。各故障从同源独立库起步，不依赖清理上一组数据。"""

    def url(self, db):
        if re.fullmatch(r'wp05[a-z0-9]+', db):
            return super().url(DB).replace('/' + DB + '?', '/' + db + '?')
        return super().url(db)

    def grants(self, db):
        # 复制标准 runtime 在 WP01 中实际拥有的表级和列级授权，禁止按新装模板补权。
        lines = self.query("SHOW GRANTS FOR 'runtime'@'%'").splitlines()
        grants = [row for row in lines if f' ON {chr(96)}{db}{chr(96)}.' in row]
        check(len(grants) >= 26 and all(row.startswith('GRANT ') for row in grants), '缺少运行权限')
        return sorted(grants)

    def restore(self, db, data, runtime=False):
        self.assert_lab()
        check(re.fullmatch('wp05[a-z0-9]+', db), '未批准的恢复目标')
        self.query('CREATE DATABASE ' + db)
        success(self.sql(data, db), '独立空库恢复')
        if runtime:
            grants = [row.replace('`t04run`.', f'`{db}`.') for row in self.grants(DB)]
            self.query(';\n'.join(grants))
            check(grants == self.grants(db), '运行授权恢复不等价')
        return db

    def position(self):
        file, offset = self.query('SHOW BINARY LOG STATUS').split()[:2]
        check(re.fullmatch(r'binlog\.[0-9]+', file) and offset.isdecimal(), '提交位置缺失')
        return file, int(offset)

    def prove_single_commit(self, db, before):
        """ROW 日志逐事件核对。若轮换、不完整或有其他提交则拒绝认定可恢复。"""
        file, start = before
        end = self.position()
        check(file == end[0], '日志已轮换，应保全并另行核实')
        rows = [r.split('\t') for r in self.query(f"SHOW BINLOG EVENTS IN '{file}' FROM {start}").splitlines()]
        check([r[2] for r in rows] == ['Anonymous_Gtid', 'Query'] + ['Table_map','Write_rows'] * 3 + ['Xid']
              and rows[1][5] == 'BEGIN' and rows[-1][5].startswith('COMMIT')
              and int(rows[0][1]) == start and int(rows[-1][4]) == end[1]
              and all(rows[n*2+2][5].endswith(f'({db}.{t})') for n, t in enumerate(DELTA)),
              '预期仅含三次新增的一笔事务')
        print('COMMIT', db, file, start, '->', end[1], rows[-1][5])
        return end

    def approval(self, db):
        """合成两份独立输入。批准人与执行人仅用测试引用，生产由受控部署单和人员登记核验。"""
        return {'schema': db, 'instance': self.instance, 'database_actor': self.actor_login,
                'batch': 'LAB-' + db, 'approval': 'LAB-A24-' + db, 'executor': 'LAB-DBA',
                'actor': self.operator, 'registry_actor': self.operator,
                'disposition': 'LAB-cleared-' + db, 'unresolved': '0'}

    def register(self):
        self.assert_lab()
        data = self.query('SELECT @@server_uuid, CURRENT_USER(), @@binlog_format, @@sql_log_bin').split()
        check(data[2:] == ['ROW', '1'], '需开启行日志')
        self.instance, self.actor_login = data[:2]
        self.operator = str(400000 + secrets.randbelow(100000))
        check(int(self.operator) not in (self.s['actor'], self.s['first_id']), '部署主体必须独立')
        print('A24 LAB', self.instance, self.actor_login, 'registered actor', self.operator,
              'bootstrap actor', self.s['actor'], 'first', self.s['first_id'])

    def request(self, db, **overrides):
        # 全部值限自建夹具，不接收自由 SQL、业务参数或外部连接。
        fields = {**self.approval(db), **overrides}
        check(all(v is None or re.fullmatch(r'[0-9a-zA-Z@%._-]+', v) for v in fields.values()), '参数异常')
        return ''.join(f"SET @wp05_{k}='{v}';\n" for k, v in fields.items() if v is not None)

    def baseline(self, db):
        other = snapshot(self, db, TABLES - set(DELTA))
        current = self.query("""
            SELECT * FROM permission_definition WHERE code <> 'user:directory:read' ORDER BY id;
            SELECT rp.* FROM permission_role_permission rp
              JOIN permission_definition d ON d.id=rp.permission_id WHERE d.code <> 'user:directory:read'
              ORDER BY scope_id,role_id,permission_id;
            SELECT * FROM reference_permission_policy WHERE permission_code <> 'user:directory:read'
              ORDER BY permission_code""", db)
        return digest(other), digest(current.encode())

    def migrate(self, db, flags='10', *, lose_receipt=False):
        """执行原文件并在新连接只读复核，未知回执不触发重放。"""
        self.assert_lab()
        before = self.position()
        baseline = self.baseline(db)
        grants = self.grants(db)
        prior = self.query(REVIEW.read_text(), db)
        check(DIRECTORY not in prior and FULL in prior
              and prior.splitlines()[0].endswith('\t1\t1\t1'), '旧目录或首户系统绑定不符')
        result = self.sql(self.request(db) + UPGRADE.read_text(), db)
        if result.returncode:
            code = re.search(r'ERROR (\d+)', result.stderr)
            raise RuntimeError('增量未通过 ' + (code.group(1) if code else '未知'))
        # 在读取回执前丢弃管道输出，模拟服务端已有提交而部署方未收到回执。
        receipt = None if lose_receipt else result.stdout.strip().split('\t')
        del result
        now = self.query(REVIEW.read_text(), db)
        check(DIRECTORY in now and FULL in now
              and now.splitlines()[0].endswith('\t1\t1\t1'), '新连接复核目录或首户系统绑定不符')
        check(self.baseline(db) == baseline and self.grants(db) == grants, '旧记录或运行权限被修改')
        new = self.query("""
            SELECT d.id,d.name,d.description,d.enabled,d.create_by,d.update_by,p.create_by,p.update_by,
                   p.delegable,p.additional_sensitive,date_format(d.create_time,'%Y-%m-%dT%H:%i:%s.%f'),
                   d.update_time=d.create_time AND p.create_time=d.create_time AND p.update_time=d.create_time,
                   r.id,r.code,r.scope_id
            FROM permission_definition d JOIN reference_permission_policy p ON p.permission_code=d.code
            JOIN permission_role_permission rp ON rp.permission_id=d.id
            JOIN permission_role r ON r.id=rp.role_id
            WHERE d.code='user:directory:read'""", db).split('\t')
        check(len(new) == 15 and new[0].isdigit() and new[1:4] ==
              ['查询全局账户目录','检索全局账户的用户名、昵称、状态和编号，含停用及系统账户。','1']
              and new[4:8] == [self.operator] * 4 and ''.join(new[8:10]) == flags
              and new[11] == '1' and new[13:] == ['system-admin','0'], '归属、绑定或一次继承出错')
        check(self.query("""SELECT COUNT(*) FROM permission_definition;
              SELECT COUNT(*) FROM reference_permission_policy;
              SELECT COUNT(*) FROM permission_role_permission rp LEFT JOIN permission_definition d
                ON d.id=rp.permission_id WHERE d.id IS NULL OR d.code='user:directory:read';
              SELECT CONCAT(delegable,additional_sensitive) FROM reference_permission_policy
                WHERE permission_code='user:read'""", db).splitlines() == ['28','28','1',flags], '集合不符')
        if receipt is not None:
            expected = self.approval(db)
            check(receipt[:8] == [expected[k] for k in ('batch','approval','executor','disposition','actor',
                                                        'database_actor','instance','schema')]
                  and receipt[8].replace(' ', 'T') == new[10] and receipt[9:] ==
                  [str(self.s['first_id']),new[12],new[0],*flags,'WP05_COMMITTED'], '回执与实际提交矛盾')
        end = self.prove_single_commit(db, before)
        print('A24', db, 'confirmed' if receipt else 'receipt lost, checked by new connection',
              'time', new[10], 'role', new[12], 'permission', new[0], 'D=R', flags, 'previous data', *baseline)
        return end


def preflight(lab, backup):
    """每次都取独立基线或验证失败后库仍未改变，不使用实际客户库。"""
    db = lab.restore('wp05negative', backup)
    script = UPGRADE.read_text()
    before = snapshot(lab, db, TABLES)
    start = lab.position()
    for reason, values in [('target_or_session', {'schema': 'other'}),
                           ('target_or_session', {'instance': 'other'}),
                           ('target_or_session', {'database_actor': 'other'}),
                           ('approval', {'actor': None}), ('approval', {'registry_actor': None}),
                           ('approval', {'approval': None}), ('approval', {'executor': None}),
                           ('approval', {'batch': None}), ('approval', {'registry_actor': '123'}),
                           ('approval', {'actor': '0', 'registry_actor': '0'}),
                           ('approval', {'actor': '9223372036854775808','registry_actor': '9223372036854775808'}),
                           ('open_work', {'disposition': None}), ('open_work', {'unresolved': '1'})]:
        result = lab.sql(lab.request(db, **values) + script, db)
        check(result.returncode != 0 and 'WP05_' + reason in result.stderr, '预检未拒绝 ' + reason)
    check(start == lab.position() and before == snapshot(lab, db, TABLES), '预检具有写入副作用')
    print('A24 target/actor/approval/disposition: 13 denied, no commit')

    cases = [
        ('catalog', "DELETE FROM reference_permission_policy WHERE permission_code='user:read'"),
        ('catalog', "UPDATE permission_definition SET code='unknown:code' WHERE code='product:read'"),
        ('catalog', "UPDATE permission_definition SET code='user:directory:read' WHERE code='role:read'"),
        ('catalog', "UPDATE permission_definition SET name='查询全局账户目录' WHERE code='role:read'"),
        ('catalog', "UPDATE permission_definition SET enabled=0 WHERE code='user:read'"),
        ('system_role', "UPDATE permission_role SET enabled=0 WHERE code='system-admin'"),
        ('system_role', "DELETE FROM permission_role_permission WHERE permission_id="
                        "(SELECT id FROM permission_definition WHERE code='user:read')"),
        ('wrong_scope', "UPDATE reference_warehouse_scope SET read_mode='SPECIFIED',write_mode='NONE' "
                        "WHERE read_mode='NONE'"),
        ('permission_lock', 'DELETE FROM permission_write_lock WHERE id=1'),
        ('invalid_binding', "INSERT INTO permission_role_permission SELECT 0,r.id,d.id FROM permission_role r "
                            "JOIN permission_definition d ON d.code='user:read' WHERE r.enabled=0;"
                            "UPDATE reference_permission_policy SET delegable=0 WHERE permission_code='user:read'"),
        ('not_WP01', 'ALTER TABLE reference_permission_policy DROP CHECK ck_reference_policy_flags'),
        ('not_WP01', 'ALTER TABLE reference_warehouse_scope DROP CHECK ck_reference_scope_modes')]
    for index, (reason, change) in enumerate(cases):
        name = lab.restore('wp05problem' + str(index), backup)
        lab.query(change, name)
        baseline = snapshot(lab, name, TABLES)
        start = lab.position()
        result = lab.sql(lab.request(name) + script, name)
        check(result.returncode != 0 and 'WP05_' + reason in result.stderr, '不匹配预检项 ' + str(index))
        check(start == lab.position() and baseline == snapshot(lab, name, TABLES), '异常库出现写入')
    print('A24 structural/catalog/system/disabled-role: all', len(cases), 'denied, no commit')

    # 首户额外挂普通角色（含停用）和其他账户挂系统角色都不能通过。只读清单必须能区分方向。
    for kind, condition, counts in [
            ('active', "a.id=b.first_user_id AND r.code<>'system-admin' AND r.enabled=1", '2\t1\t1'),
            ('paused', "a.id=b.first_user_id AND r.code<>'system-admin' AND r.enabled=0", '2\t1\t1'),
            ('member', "a.id<>b.first_user_id AND r.code='system-admin'", '1\t2\t1')]:
        name = lab.restore('wp05binding' + kind, backup)
        lab.query(f"""INSERT INTO permission_subject_role
                       (scope_id, subject_id, role_id, create_time, create_by, update_time, update_by)
                       SELECT 0, a.id, r.id, NOW(6), b.first_user_id, NOW(6), b.first_user_id
                       FROM user_bootstrap b CROSS JOIN user_account a CROSS JOIN permission_role r
                       WHERE b.id=1 AND {condition} ORDER BY a.id, r.id LIMIT 1""", name)
        baseline = snapshot(lab, name, TABLES)
        start = lab.position()
        check(lab.query(REVIEW.read_text(), name).splitlines()[0].endswith('\t' + counts),
              '只读清单未报告系统绑定异常 ' + kind)
        result = lab.sql(lab.request(name) + script, name)
        check(result.returncode != 0 and 'WP05_system_role' in result.stderr, '系统角色未双向核实 ' + kind)
        check(start == lab.position() and baseline == snapshot(lab, name, TABLES), '系统绑定异常库出现写入')
    print('A24 first account extra active/disabled role, extra system member: 3 denied, no commit')

    # 前两次写入成功后产生真实 SQL 错误，必须随专用客户端断开整体回滚，不能依赖单语句回滚。
    broken = script.replace('INSERT INTO reference_permission_policy (', "INSERT INTO wp05_guard VALUES ('WP05_policy');\n"
                            'INSERT INTO reference_permission_policy (', 1)
    check(broken != script, '故障注入点失效')
    start = lab.position()
    result = lab.sql(lab.request(db) + broken, db)
    check(result.returncode != 0 and 'WP05_policy' in result.stderr and before == snapshot(lab, db, TABLES)
          and start == lab.position(), '增量异常后出现部分提交')
    print('A24 interrupted before third insert: transaction rolled back; 26 data tables unchanged')
