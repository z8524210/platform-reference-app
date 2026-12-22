"""只核 WP05 第五阶段补证索引。处置引用仅适用于 records.sha256 封存的原表。"""
from collections import Counter
from hashlib import sha256
import re

ORIGINAL = 'cf9b532e4c324eea17d59292bb1be8e8eb63a19e9f4170bb84abe59a4d8e1bfd'
HEADER = 'area\tbatch\tstep\texit\ttimeCST\tinputsSHA256\tcommandSHA256\tresultSHA256\tstatus'
EXITS = {'ok': '0', 'intermediate': '0', 'failed': '1', 'baseline-style': '1'}
# verification.md「失败、修正与复验履历」，不能按表中先后次序推定复验。
HISTORY = {
    'RED': 73, 'work/geometryRed': 74, 'inherit/negativeB01': 75, 'final-ui/inherit/policyC01': 76,
    'profile/probe11': 77, 'profile/steps01': 77, 'profile/catalogue01': 77, 'proof/platform': 78,
    'manual/interactive01': 79, 'sheet/style-entry': 80, 'sheet/style': 80,
}


def checks(data, notes):
    rows = data.decode().splitlines()
    if len(rows) < 2 or rows[0] != HEADER:
        print('checks.tsv 表头不符或缺少记录，仅支持 WP05 第五阶段补证索引')
        raise ValueError('索引格式不符')
    bound = sha256(data).hexdigest() == ORIGINAL
    counts, seen, details = Counter(), set(), []
    for line, row in enumerate(rows[1:], 2):
        ref = f'checks.tsv:{line}'
        fields = row.split('\t')
        if len(fields) != 9 or not all(fields):
            counts['invalid'] += 1
            details.append(f'{ref} 字段缺失或列数错误')
            continue
        area, batch, step, code, time, inputs, command, result, status = fields
        key = area, batch, step
        if key in seen:
            details.append(f'{ref} 重复步骤，逐行计数')
        seen.add(key)
        if status not in EXITS:
            issue = '未知状态'
        elif code != EXITS[status]:
            issue = '状态与退出码冲突'
        elif not re.fullmatch(r'\d{4}-\d\d-\d\d \d\d:\d\d:\d\d', time):
            issue = '时间格式错误'
        elif (not re.fullmatch(r'[0-9a-f]{64}', result) or
              any(v != '-' and not re.fullmatch(r'[0-9a-f]{64}', v) for v in (inputs, command))):
            issue = '摘要格式错误'
        else:
            counts[status] += 1
            if code != '0':
                detail = f'{ref} {status}'
                if bound:
                    detail += f' {area} {batch} {step} → verification.md:{HISTORY[batch]}'
                details.append(detail)
            continue
        counts['invalid'] += 1
        details.append(f'{ref} {issue}')

    print('checks.tsv 总数', len(rows) - 1, *(f'{s}={counts[s]}' for s in (*EXITS, 'invalid')))
    for detail in details:
        print(detail)
    if counts['invalid']:
        raise ValueError('索引记录无效')
    if bound:
        notes.append('WP05 历史失败及样式建议请按对应行核对处置，不代表本轮业务失败')
    else:
        notes.append('checks.tsv 来源不匹配或内容不全，仅列输入统计，不关联历史处置')
