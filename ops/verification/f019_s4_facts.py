"""S3a 与 S4 数据分布对照。只在本进程已核实的独占 MySQL 样本库初始化，所有记录为合成数据。"""
from datetime import date, timedelta
import re
from urllib.parse import urlencode

import f019_cost_mixed as mixed
import role02_cost as bench
from t04_mysql import check
from t04_r02 import FRESH
from wp05_grant_cost import connections
from wp05_reliability_client import OPS, request
from wp05_reliability_http import counts


SEARCH = OPS + '/search?'


BOUNDARIES = (0, 1, 19, 20, 21, 40, 41, 99, 100, 101, 499, 500, 501, 999, 1000, 1001, 1023, 1024, 1025, 2048, 2049, 10000, 10001)


def fixture(lab, kind, number):
    """一万量级等时旧行，排序独立于人员编号。保护关系与可见性均取配置事实。"""
    lab.assert_lab()
    check(lab.s["first_id"] == 12344 and FRESH == "t04matrix" and counts(lab)[3:] == (0, 0), "需要本次原始新库")
    check(kind in {"same", "both", "dense", "one", "tail", "cycle101", "cycle127", "all", "sparse", "distinct", "calendar"}
          and number in {1, 19, 20, 21, 40, 41, 99, 100, 101, 500, 999, 1000, 1001, 1024, 1025, 10000, 10001}, "未登记样本")
    # 无关成员排在候选之前，按关系索引正序时必须穿过无关成员才能确定不受保护。
    members = {"dense": 10000, "one": 1, "tail": 101, "cycle101": 101, "cycle127": 127, "all": number}.get(kind, 0)
    ordinary = 21 if kind in {"one", "tail", "cycle101", "cycle127", "all"} else 0
    extra = 100 if kind == "tail" else 0
    rows = number + ordinary + extra
    subject = {
        "same": "330001", "both": "330000+n", "dense": "330001",
        "distinct": "330000+n", "sparse": "330001", "calendar": "330001",
        "one": "300001", "all": "300000+n-21",
        "tail": f"IF(n > {rows-100},300000+n-{rows-100},300101)",
        "cycle101": "300001+MOD(n-22,101)", "cycle127": "300001+MOD(n-22,127)",
    }[kind]
    if ordinary:
        subject = f"IF(n <= 21,330001,{subject})"
    role = "400000+n" if kind == "both" else "400001"
    # 最早一笔为唯一的授予，其后为解除，候选的真实结果均为登记未执行。
    action = "IF(n=1,'ASSIGN_ROLE','REVOKE_ROLE')" if kind == "sparse" else "'REVOKE_ROLE'"
    expected = "IF(n=1,1,0)" if kind == "sparse" else "0"
    registered = closed = "@at_time"
    if kind == "calendar":
        check(number == 10001, "日历分层需万笔以上样本")
        closed = "'2024-03-20 12:00:00.000000'"
        registered = "CASE " + " ".join(
            f"WHEN n>{number-upper} THEN TIMESTAMP('2024-03-17 23:59:59.999999') - INTERVAL {index} DAY"
            for index, upper in enumerate(BOUNDARIES[1:])) + " END"
    created = lab.sql(f"""
        SET SESSION cte_max_recursion_depth=12000;
        CREATE TEMPORARY TABLE f019_sample(n INT PRIMARY KEY, op BINARY(16) NOT NULL);
        INSERT INTO f019_sample WITH RECURSIVE nums(n) AS
        (SELECT 1 UNION ALL SELECT n+1 FROM nums WHERE n<{max(rows,members)})
        SELECT n,RANDOM_BYTES(16) FROM nums;
        SET @at_time=NOW(6)-INTERVAL 2 DAY;
        START TRANSACTION;
        INSERT INTO user_account(id,username,nickname,status,eligibility_version,create_time,create_by,update_time,update_by)
        SELECT 330000+n,concat('sample',n),'模拟员工','NORMAL',1,NOW(6),12344,NOW(6),12344
          FROM f019_sample WHERE n<={rows if kind in ('both','distinct') else 1};
        INSERT INTO user_account(id,username,nickname,status,eligibility_version,create_time,create_by,update_time,update_by)
        SELECT 300000+n,concat('member',n),'保护样本','NORMAL',1,NOW(6),12344,NOW(6),12344
          FROM f019_sample WHERE n<={members};
        INSERT INTO reference_warehouse_scope
          (subject_id,read_mode,write_mode,version,create_time,create_by,update_time,update_by)
        SELECT 300000+n,'ALL','NONE',1,NOW(6),12344,NOW(6),12344 FROM f019_sample WHERE n<={members};
        INSERT INTO permission_subject_role
          (scope_id,subject_id,role_id,membership_id,tenant_version,create_time,create_by,update_time,update_by)
        SELECT 0,300000+n,r.id,NULL,NULL,NOW(6),12344,NOW(6),12344 FROM f019_sample CROSS JOIN permission_role r
         WHERE r.scope_id=0 AND r.code='system-admin' AND r.enabled=1 AND n<={members};
        INSERT INTO permission_role(id,scope_id,code,name,enabled,create_time,create_by,update_time,update_by)
        SELECT 400000+n,0,concat('hist-',n),'普通岗位',1,NOW(6),12344,NOW(6),12344
          FROM f019_sample WHERE n<={rows if kind == 'both' else 1};
        INSERT INTO reference_grant_operation
          (operation_id,slot,scope_id,family,key1,key2,action,actor_id,registration_key,protocol,expected,
           confirmation_type,parameter_hash,predecessor,created_at,closed_at)
        SELECT op,'R',0,'SUBJECT_ROLE',sid,rid,{action},12344,RANDOM_BYTES(16),'grant-v1',{expected},
            'NONE',RANDOM_BYTES(32),COALESCE(LAG(op) OVER(PARTITION BY sid,rid ORDER BY n),UNHEX(REPEAT('00',16))),
            {registered},{closed} FROM
            (SELECT n,op,{subject} AS sid,{role} AS rid FROM f019_sample WHERE n<={rows}) AS ordered_rows ORDER BY n;
        INSERT INTO reference_grant_operation
          (operation_id,slot,scope_id,family,key1,key2,action,actor_id,protocol,expected,result,reason,created_at)
        SELECT op,'T',0,'SUBJECT_ROLE',{subject},{role},{action},12344,'grant-v1',{expected},
            'NOT_EXECUTED','REJECT',{closed} FROM f019_sample WHERE n<={rows} ORDER BY n;
        COMMIT;""", FRESH)
    if created.returncode:
        signature = re.search(r'ERROR [0-9]+ \([0-9A-Z]+\) at line [0-9]+', created.stderr)
        raise RuntimeError(signature.group() if signature else '创建合成数据失败')
    check(counts(lab)[3:] == (rows, rows), "缺少登记或终态")
    # 取证助手分别读取两项事实，预期在进程内独立计算，禁止在生产 SQL 跨库联表。
    protected = set(lab.query("""SELECT b.subject_id FROM permission_subject_role b
        JOIN permission_role r ON b.scope_id=r.scope_id AND b.role_id=r.id
        WHERE r.scope_id=0 AND r.code='system-admin'""", FRESH).splitlines())
    check(len(protected) == members+1 and '12344' in protected, "系统角色样本不符")
    data = lab.query("""SELECT LOWER(HEX(operation_id)),action,key1,key2
            FROM reference_grant_operation WHERE slot='R' AND scope_id=0 AND actor_id=12344
            ORDER BY active DESC,created_at DESC,row_seq DESC""", FRESH).splitlines()
    visible = [record for record in (line.split('\t') for line in data) if record[2] not in protected]
    check(len(visible) == (ordinary or number) and len(data) == rows, "可见基数不符")
    return visible


def outcome(body, expected, page, mode, echo, expected_users=True):
    """按主库事实核对响应的完整集合、顺序、投影和分页回显。"""
    if isinstance(body, str):
        return body
    items = expected[(page-1)*20:page*20] if page <= 50 else []
    fields = {'items', 'hasNext'} | echo.keys()
    if expected_users:
        fields.add('currentUsers')
    for key, value in echo.items():
        check(body[key] == value, '查询回显')
    if mode == 'exact':
        fields |= {'total', 'totalPages', 'outOfRange'}
        pages = (len(expected)+19)//20
        check((body['total'], body['totalPages'], body['outOfRange']) ==
              (str(len(expected)), str(pages), page > min(50, max(1, pages))), '精确计算')
    check(set(body) == fields and body['hasNext'] == (page <= 50 and len(expected) > page*20)
          and len(body['items']) == len(items), '范围字段')
    subjects = set()
    for actual, (op, action, subject, key) in zip(body['items'], items, strict=True):
        receipt = actual['receipt']
        target = {'subjectId': subject, 'roleId': key, 'permissionId': None}
        check((receipt['operationId'], receipt['action'], receipt['target'], receipt['state'], receipt['result']) ==
              (op, action, target, 'CLOSED', 'NOT_EXECUTED'), '顺序或目标')
        check(set(actual) == {'receipt', 'roleName', 'roleCode', 'permissionName', 'permissionCode'} and
              all(v is None for k, v in actual.items() if k != 'receipt'), '旧行不存在时点快照')
        subjects.add(subject)
    if expected_users:
        check(body['currentUsers'] == [dict(userId=u, username='sample'+str(int(u)-330000), nickname='模拟员工')
                                       for u in sorted(subjects, key=int)], '员工投影')
    return 'ok'


def query(client, expected, mode, page=1, filters=None, *, bounded=False):
    headers = bench.PREFERENCE.copy()
    echo = {}
    if mode == 'exact':
        echo = dict(mode=mode, page=str(page), **(filters or {}))
    else:
        check(mode == 'fast' or (mode == 'a' and not filters), '未知查询方式或条件')
        if page > 1:
            headers['X-Grant-After'] = 'C'+expected[(page-1)*20-1][0]
        if mode == 'fast':
            echo = dict(mode=mode, position='after' if page > 1 else 'first', **(filters or {}))
    url = SEARCH+urlencode(echo) if echo else OPS+'/history'
    if bounded:
        headers['X-Grant-View'] = 'retained'
        echo['view'] = 'retained'
        if mode == 'a':
            echo['position'] = 'after' if page > 1 else 'first'
    body, ms = mixed.timed(request, client, 'GET', url, headers=headers, expect=(200, 503))
    return ms, outcome(body, expected, page, mode, echo)


def day(i):
    return (date(2024, 3, 18)-timedelta(days=i)).isoformat()


def calendar(lab, client, result):
    """按已知日期切分，同秒按登记序，跨闰日。结案在全部登记日之后。"""
    result.update(matrix=[], realRequests=0)
    expected = fixture(lab, 'calendar', 10001)
    ledger = counts(lab)

    def verify(mode, rows, page, filters):
        ms, reply = query(client, rows, mode, page, filters, bounded=True)
        check(reply == 'ok', '查询响应')
        result['realRequests'] += 1
        return ms

    for i, n in enumerate(BOUNDARIES):
        rows = expected[:n]
        filters = {'from': day(i), 'action': 'REVOKE_ROLE'}
        pages = (len(rows)+19)//20
        accessible = min(50, max(1, pages))
        samples = []
        for page in dict.fromkeys([accessible, 1, (accessible+1)//2, accessible+1, max(1, pages),
                                   pages+1, 461168601842738791]):
            samples.append(verify('exact', rows, page, filters))
            if page <= accessible:
                samples.append(verify('fast', rows, page, filters))
        # 千笔内的每个日期切面，按独立事实提供定位，逆序逐页核对。大样本另验首、中、末及越界。
        if n <= 1001:
            for page in range(accessible, 0, -1):
                if page not in (1, accessible, (accessible+1)//2):
                    for mode in ('fast', 'exact'):
                        verify(mode, rows, page, filters)
        if i:
            local = expected[BOUNDARIES[i-1]:n]
            for mode in ('fast', 'exact'):
                verify(mode, local, 1, {'from': day(i), 'to': day(i)})
                verify(mode, expected[BOUNDARIES[i-1]:], 1, {'to': day(i)})
        result['matrix'].append(dict(facts=n, visible=len(rows), pages=pages, openPages=min(pages, 50), samples=samples))
        print('DATES', n, result['realRequests'], flush=True)
    for mode in ('fast', 'exact'):
        verify(mode, [], 1, {'from': '2024-03-20'})
        verify(mode, expected, 1, {'from': '1000-01-01', 'to': '9999-12-31'})
    # 本人的真实旧定位已被当前日期或动作排除，禁止擅自改查首页。
    for fields in ('to='+day(2), 'action=ASSIGN_ROLE'):
        headers = {**bench.PREFERENCE, 'X-Grant-After': 'C'+expected[0][0]}
        check(request(client, 'GET', SEARCH+'mode=fast&position=after&'+fields, headers=headers,
                      expect=409) == 'REFERENCE_GRANT_CHANGED', '失效定位处理不符')
    check(counts(lab) == ledger and connections(lab)[1:] == (0, 0), '查询后未核销')
