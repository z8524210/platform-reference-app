"""用独立 Maven 客户应用复验 SQL 交付。--work 指定尚不存在的目录，以保留两个实库验证输入。"""
import argparse
import csv
import hashlib
import io
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from zipfile import ZipFile


MIGRATION = Path(__file__).resolve().parents[3]
EXPORT = MIGRATION / 'export-sql.sh'
FIXTURE = MIGRATION / 'src/test/fixtures/customer-erp'
DESCRIPTOR = 'META-INF/platform/migration.properties'
GAV = 'org.example.erp:order-entry:1.4.0'
MODULES = ['user', 'auth', 'demo-business']


def execute(label, args, cwd, success=True, contains=(), env=None):
    # 导出及 Maven 子进程只接收工具链/系统变量；关闭标准输入，确保没有交互式数据库配置。
    if env is None:
        env = {key: os.environ[key] for key in ('PATH', 'HOME', 'JAVA_HOME', 'LANG', 'LC_ALL', 'TMPDIR') if key in os.environ}
    result = subprocess.run(args, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True, timeout=180)
    if (result.returncode == 0) != success or not all(term in result.stdout for term in contains):
        raise AssertionError(f'{label}: exit={result.returncode}, expected terms={contains}\n{result.stdout[-5000:]}')
    print(f'{label} exit={result.returncode}', flush=True)
    return result.stdout


def original_jar(repository, gav):
    group, artifact, version = gav.split(':')
    return repository / group.replace('.', '/') / artifact / version / f'{artifact}-{version}.jar'


def check_bundle(delivery, repository, app_jar, expected_versions):
    manifest = (delivery / 'manifest.txt').read_text()
    header = 'order\tmodule\tversion\tsource\tresource\toutput\tsha256'
    fields, rows = manifest.split(header + '\n')
    for value in (f'application={GAV}', 'modules=user,auth,demo-business', 'auth.requires=',
                  'demo-business.requires=auth', 'demo-business.source=' + GAV):
        assert value in fields.splitlines(), value
    records = list(csv.DictReader(io.StringIO(header + '\n' + rows), delimiter='\t'))
    assert [row['module'] for row in records] == ['user', 'user', 'auth', 'auth'] + ['demo-business'] * len(expected_versions)
    assert [row['version'] for row in records if row['module'] == 'demo-business'] == expected_versions
    checksums = []
    for index, row in enumerate(records, 1):
        module = row['module']
        assert int(row['order']) == index
        source = GAV if module == 'demo-business' else f'com.platform:capability-{module}-starter:0.2.0-SNAPSHOT'
        assert row['source'] == source
        archive = app_jar if source == GAV else original_jar(repository, source)
        expected_dir = f'{MODULES.index(module) + 1:02}-{module}'
        assert Path(row['output']).parts == (expected_dir, Path(row['resource']).name)
        with ZipFile(archive) as jar:
            data = jar.read(row['resource'])
        assert (delivery / row['output']).read_bytes() == data
        assert row['sha256'] == hashlib.sha256(data).hexdigest()
        checksums.append(f"{row['sha256']}  {row['output']}")
    assert (delivery / 'checksums.sha256').read_text().splitlines() == checksums
    expected_files = {row['output'] for row in records} | {'README.md', 'manifest.txt', 'checksums.sha256'}
    assert {p.relative_to(delivery).as_posix() for p in delivery.rglob('*') if p.is_file()} == expected_files
    guide = (delivery / 'README.md').read_text()
    for term in [GAV, 'MySQL', '8.4', 'Flyway', 'DDL', '校验', '备份', '索引', '停止', '升级', '首次']:
        assert term in guide, term
    assert str(delivery.parent) not in guide + manifest
    return records


def checksum_check(cwd, success):
    if shutil.which('shasum'):
        cmd = ['shasum', '-a', '256', '-c', 'checksums.sha256']
    else:
        cmd = ['sha256sum', '-c', 'checksums.sha256']
    execute('A23 ' + ('逐份完整性核验' if success else '修改测试副本后校验失败'), cmd, cwd, success)


def stale_repository(work, repository):
    # 新建仅替换 auth 制品的本地解析视图。历史缺描述变体和所有增改都在临时目录。
    alternate = work / 'old-cache'
    alternate.mkdir()
    gav = 'com.platform:capability-auth-starter:0.2.0-SNAPSHOT'
    source = original_jar(repository, gav)
    parent, clone = repository, alternate
    for component in source.parent.relative_to(repository).parts:
        for sibling in parent.iterdir():
            if sibling.name != component:
                (clone / sibling.name).symlink_to(sibling.resolve(), target_is_directory=sibling.is_dir())
        clone = clone / component
        clone.mkdir()
        parent = parent / component
    for item in source.parent.iterdir():
        if item.is_file() and item != source:
            shutil.copyfile(item, clone / item.name)
    with ZipFile(source) as original, ZipFile(clone / source.name, 'w') as outdated:
        for info in original.infolist():
            if info.filename != DESCRIPTOR:
                outdated.writestr(info, original.read(info))
    return alternate, gav


def environment_checks(work, config, jdk8):
    # 限定临时 PATH，分别验证 Python/Maven 缺失；可另用真实 JDK 8 核验 Maven 的实际 JVM。
    bin_dir = work / 'toolchain'
    bin_dir.mkdir()
    env = {'PATH': str(bin_dir), 'HOME': os.environ['HOME']}
    execute('A08 缺少 Python', [EXPORT, '-f', config], work, False, ('Python',), env)
    for name in ('python3', 'dirname'):
        (bin_dir / name).symlink_to(shutil.which(name))
    execute('A08 缺少 Maven', [EXPORT, '-f', config], work, False, ('Maven',), env)
    if jdk8:
        env = {'PATH': os.environ['PATH'], 'HOME': os.environ['HOME'], 'JAVA_HOME': str(jdk8)}
        execute('A08 Maven 实际运行在 JDK 8', ['mvn', '-v'], work, True, ('Java version: 1.8',), env)
        result = execute('A08 JDK 8 在解析 Maven 装配前拒绝', [EXPORT, '-f', config], work, False, ('JDK 17',), env)
        assert 'Scanning for projects' not in result


def verify(work, repository, settings, jdk8):
    customer = work / '独立 ERP 客户'
    shutil.copytree(FIXTURE, customer)
    resources = customer / 'sql-resources/src/main/resources'
    descriptor = resources / DESCRIPTOR
    complete = descriptor.read_text()
    sql = resources / 'db/customer/demo'
    latest = sql / 'V10__index_item_label.sql'
    original_latest = latest.read_bytes()
    pom = customer / 'erp-backend/pom.xml'
    config = customer / 'sql-export.properties'
    maven = ['-o'] + (['-s', str(settings)] if settings else [])
    local = f'-Dmaven.repo.local={repository}'

    def export(label, config_path=config, success=True, contains=(), repo=local):
        return execute(label, [EXPORT, '-f', config_path, '--', *maven, repo], work, success, contains)

    execute('帮助', [EXPORT, '--help'], work, contains=('-f',))
    # 独立验证来源，以单独打包所得原始 Maven JAR 比对。导出过程本身不使用该构建目录。
    original_app = work / '原件'
    shutil.copytree(FIXTURE, original_app)
    execute('对照应用 Maven package', ['mvn', '-B', *maven, local, '-f', original_app / 'erp-backend/pom.xml',
                                    '-Dmaven.test.skip=true', 'package'], work)
    app_jar = original_app / 'erp-backend/target/order-entry-1.4.0.jar'
    # 客户原 target 预置过时的未声明 SQL，导出只能使用本次有效资源。
    stale = pom.parent / 'target/classes/db/abandoned/V999__unused.sql'
    stale.parent.mkdir(parents=True)
    stale.write_text('-- obsolete test input\n')
    descriptor.write_text(complete.replace(',demo_business_item.idx_demo_business_label@10', ''))
    latest.unlink()
    baseline = customer / 'target/delivery/sql'
    log = export('A02–05 A09 A13 A17–20 跨目录及客户独立离线导出', config.relative_to(work))
    assert 'maven-compiler-plugin:' not in log and 'migration.jar' not in log
    check_bundle(baseline, repository, app_jar, ['1', '2'])
    assert not list(pom.parent.rglob('*.jar')) and not list(customer.rglob('*.lock.properties'))
    checksum_check(baseline, True)

    # 仍用同一配置入口，转为绝对目标路径，新增合法版本后直接生成新的交付。旧交付用于升级对照。
    latest.write_bytes(original_latest)
    descriptor.write_text(complete)
    current = work / '当前交付 SQL'
    config.write_text(f'application.pom={pom}\nmodules=demo-business,user,auth\noutput={current}\n')
    export('A06 A21 绝对路径新目录；新增 V10 直接重导')
    records = check_bundle(current, repository, app_jar, ['1', '2', '10'])
    print(f'A14–15 A22 A24 原件逐字节、版本/依赖顺序、清单及执行说明通过；{len(records)} SQL', flush=True)
    checksum_check(current, True)
    export('A06 重复输出拒绝', success=False, contains=('存在',))
    checksum_check(current, True)
    tampered = work / 'tampered'
    shutil.copytree(current, tampered)
    with (tampered / records[0]['output']).open('ab') as stream:
        stream.write(b'\n')
    checksum_check(tampered, False)
    output = work / 'refused-output'
    valid = f'application.pom={pom}\nmodules=demo-business,user,auth\noutput={output}\n'
    config.write_text(valid.replace(str(output), '../审核交付/SQL'))
    export('A04 A06 配置以 ../ 指向可信的同级目录')
    sibling = work / '审核交付/SQL'
    assert check_bundle(sibling, repository, app_jar, ['1', '2', '10']) == records
    config.write_text(valid)
    environment_checks(work, config, jdk8)
    assert not output.exists()

    def reject(label, contents=valid, terms=(), repo=local):
        config.write_text(contents)
        export(label, success=False, contains=terms, repo=repo)
        assert not output.exists() and not output.is_symlink(), label

    export('A07 配置不存在', work / 'missing.properties', False)
    execute('A07 未知参数', [EXPORT, '--unsupported'], work, False)
    execute('A07 缺少 -f 参数', [EXPORT, '-f'], work, False)
    for label, bad, key in (
            ('缺少键', valid.split('\n', 1)[1], 'application.pom'),
            ('空值', valid.replace('demo-business,user,auth', ''), 'modules'),
            ('重复键', valid + 'modules=user\n', 'modules'),
            ('未知键', valid + 'extra=1\n', 'extra'),
            ('非法模块', valid.replace('demo-business', 'bad/name'), '模块'),
            ('无效 POM', valid.replace(str(pom), str(work / 'missing-pom.xml')), 'pom')):
        reject('A07 ' + label, bad, (key,))
    reject('A11 装配不匹配', valid.replace('demo-business,user,auth', 'missing,user,auth'),
           ('配置选择', '实际发现', "缺少=['missing']", "多余=['demo-business']", GAV))
    old, gav = stale_repository(work, repository)
    reject('A10 相同 SNAPSHOT 坐标的旧 JAR 仅缺少描述', terms=(gav, 'SNAPSHOT', '描述', str(old)),
           repo=f'-Dmaven.repo.local={old}')
    for label, changed, terms in (
            ('重复模块', complete.replace('module=demo-business', 'module=user'), ('重复',)),
            ('缺失依赖', complete.replace('requires=auth', 'requires=warehouse'), ('依赖',)),
            ('位置非法', complete.replace('db/customer/demo', 'db/../outside'), ('目录',))):
        descriptor.write_text(changed)
        reject(('A16 ' if label == '位置非法' else 'A12 ') + label, terms=terms)
    descriptor.write_text(complete)
    extra = resources / 'db/undeclared/V1__unclaimed.sql'
    extra.parent.mkdir()
    extra.write_text('-- unowned regression fixture\n')
    reject('A12 未声明客户 SQL', terms=('SQL',))
    extra.unlink()
    malformed = sql / 'unexpected.txt'
    malformed.write_text('invalid migration resource\n')
    reject('A16 模块目录的非法资源名称', terms=('SQL',))
    malformed.unlink()
    link = work / 'existing-link'
    link.symlink_to(current, target_is_directory=True)
    reject('A16 输出符号链接拒绝', valid.replace(str(output), str(link)))
    shared = work / 'shared'
    shared.mkdir()
    shared.chmod(0o777)
    try:
        reject('A16 非 sticky 的共享可写父目录拒绝', valid.replace(str(output), str(shared / 'sql')), ('可信',))
        assert not (shared / 'sql').exists()
    finally:
        shared.chmod(0o700)
    checksum_check(current, True)

    # 普通 Maven package 会在自定义生命周期执行中装入另一份 SQL。
    # 工具须拒绝这类 POM，避免发布少一份 SQL 的目录。
    generated = pom.parent / 'custom-input'
    generated.mkdir()
    resource_name = 'V11__customer_seed.sql'
    (generated / resource_name).write_text('-- custom Maven execution\n')
    execution = '''<plugins><plugin>
        <artifactId>maven-resources-plugin</artifactId><version>3.3.1</version>
        <executions><execution><id>customer-sql</id><phase>generate-resources</phase>
        <goals><goal>copy-resources</goal></goals><configuration>
        <outputDirectory>${project.build.outputDirectory}/db/customer/demo</outputDirectory>
        <resources><resource><directory>custom-input</directory></resource></resources>
        </configuration></execution></executions></plugin></plugins>'''
    pom.write_text(pom.read_text().replace('</build>', execution + '</build>'))
    execute('自定义生命周期 Maven package', ['mvn', '-B', *maven, local, '-f', pom,
                                      '-Dmaven.test.skip=true', 'package'], work)
    with ZipFile(pom.parent / 'target/order-entry-1.4.0.jar') as archive:
        assert archive.read('db/customer/demo/' + resource_name) == (generated / resource_name).read_bytes()
    reject('自定义主资源执行拒绝正式导出', terms=('maven-resources-plugin', 'customer-sql', '主资源'))
    print('独立客户初版及当前交付都已保留，可用于 MySQL 升级复验。', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repository', type=Path, required=True, help='已有插件及平台原件的本地 Maven 仓库')
    parser.add_argument('--settings', type=Path)
    parser.add_argument('--jdk8', type=Path, help='用指定的真实 JDK 8 复验启动前置诊断')
    parser.add_argument('--work', type=Path, help='仅创建新目录；省略即使用自动清理的临时目录')
    args = parser.parse_args()
    if args.work:
        args.work.mkdir(parents=True, exist_ok=False)
        verify(args.work.resolve(), args.repository.resolve(), args.settings, args.jdk8)
    else:
        with tempfile.TemporaryDirectory() as directory:
            verify(Path(directory).resolve(), args.repository.resolve(), args.settings, args.jdk8)
