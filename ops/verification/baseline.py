"""只读对照稳定的 L3 副本。清单逐份比对，新增按显式目录及清单并集判断。"""
from collections import Counter, defaultdict
from pathlib import Path
import re

from wh_inputs import APP, Refusal, digest, files, manifest, regular

ROOTS = {'server', 'bootstrap-tool', 'sql', 'web', 'ops', 'docs', 'target'}
GENERATED = {'target', 'dist', 'node_modules', '__pycache__'}


def category(name):
    path = Path(name)
    if path.suffix == '.jar' or {'target', 'dist'}.intersection(path.parts):
        return '制品'
    if name.startswith('docs/') or path.suffix in {'.md', '.xlsx'}:
        return '文档'
    if (name.startswith(('web/tests/', 'bootstrap-tool/tests/')) or '/src/test/' in name
            or name.startswith('ops/') and path.name.startswith('test_')):
        return '测试'
    if name.startswith('ops/'):
        return '验证程序'
    if name.startswith(('server/', 'bootstrap-tool/', 'web/', 'sql/')):
        return '生产输入'
    return '其他证据或配置'


def public(name):
    path = Path(name)
    if (path.name.startswith('application-local.') and not path.name.startswith('application-local.example.')
            or path.name in {'approval.properties', 'migration.properties'} or path.suffix in {'.key', '.p12', '.pem', '.pk8'}):
        return False
    if name in {'.gitignore', 'web/.gitignore', 'web/.npmrc', 'web/.nvmrc'}:
        return True
    return (not any(p.startswith('.') for p in path.parts) and
            (path.parts[0] in ROOTS or name in {'AGENTS.md', 'README.md', '标准部署Checklist.xlsx'}
             or len(path.parts) == 1 and path.suffix == '.jar'))


def scan(scopes):
    for folder in sorted(set(map(Path, scopes))):
        if (not folder.parts or folder.parts[0] not in ROOTS or not public(folder.as_posix())
                or not folder.as_posix().isprintable()):
            raise ValueError('需要 L3 工程相对目录')
        try:
            for name in files(APP / folder, GENERATED):
                if '__pycache__' not in Path(name).parts:
                    yield (folder / name).as_posix()
        except Refusal as error:
            raise ValueError('扫描目录不可用') from error


def compare(paths, scopes, notes):
    """仅缓存本次读取的摘要，不在候选预检、运行和复核之间共享。"""
    current, hashes = {}, defaultdict(set)
    for index, path in enumerate(paths, 1):
        if not regular(path.absolute()) or path.stat().st_size > 2_000_000:
            raise ValueError('清单不可读')
        try:
            expected = manifest(path)
        except RuntimeError as error:
            raise ValueError('清单路径无效或重复') from error
        prefix = 'platform-reference-app/' if any(n.startswith('platform-reference-app/') for n in expected) else ''
        label = f'清单{index}'
        counts = Counter()
        for row, (entry, sha) in enumerate(expected.items(), 1):
            if (not re.fullmatch('[a-f0-9]{64}', sha) or not entry.isprintable() or
                    not Path(entry).parts or Path(entry).as_posix() != entry or '\\' in entry):
                raise ValueError('清单条目无效')
            name = entry.removeprefix(prefix)
            private = name.startswith('.local/') and (
                'dist' in Path(name).parts or Path(name).suffix in {'.jar', '.sha256', '.png', '.mp4', '.html'})
            if not entry.startswith(prefix) or not (private or public(name)):
                counts['未核'] += 1
                continue
            ref = f'{label} {category(name)} ' + (f'私有原件第{row}行' if private else name)
            if name not in current:
                file = APP / name
                if file.resolve() != file:
                    raise ValueError('原件路径含链接')
                current[name] = digest(file) if file.is_file() else None
            hashes[name].add(sha)
            actual = current[name]
            if actual == sha:
                counts['一致'] += 1
            elif actual is None:
                counts['缺失'] += 1
                notes.append(ref + ' 已删除或原件缺失')
            else:
                counts['修改'] += 1
                notes.append(f'{ref} 修改 {sha[:12]} → {actual[:12]}')
        print(label, '条目', len(expected), *(f'{key}={counts[key]}' for key in ('一致', '修改', '缺失', '未核')))
        if counts['未核']:
            notes.append(label + ' 含工程外或未支持路径，范围不完整')
    for name in sorted(hashes):
        if len(hashes[name]) > 1:
            notes.append('清单间同路径摘要不同 ' + (name if public(name) else '私有原件'))
    if not scopes:
        notes.append('仅核清单内条目，未指定 --scope 核对新增')
        return
    added = set(scan(scopes)) - current.keys()
    print('指定目录对照清单并集，新增或漏列', len(added))
    for name in sorted(added):
        notes.append('新增或漏列 ' + (category(name) + ' ' + name if public(name) and name.isprintable() else '非公开路径'))
