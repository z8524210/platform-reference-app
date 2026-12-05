"""为校验和漂移与合法增量创建隔离的客户交付版本，沿用生产计划、审批和制品构建入口。"""
import hashlib
import shutil
import subprocess
from zipfile import ZipFile


DEMO_DIR = 'src/test/fixtures/demo-business/src/main/resources'
DEMO_SQL = 'db/customer/demo'
DEMO_V1 = 'V1__create_demo_item.sql'


def fixture_packages(root, temporary, maven_args, schema_digest):
    """使用专门的洁净 V1 参考实例指纹，测试工程中的审批只接受此处构造的已知字节。"""
    result = {}
    for release in ('next', 'drift'):
        project = temporary / release
        shutil.copytree(root, project, ignore=shutil.ignore_patterns('target', '.git', '__pycache__'))
        resources = project / DEMO_DIR
        sql_dir = resources / DEMO_SQL
        if release == 'next':
            descriptor = resources / 'META-INF/platform/migration.properties'
            with descriptor.open('a', encoding='utf-8') as stream:
                stream.write(f'\nupgradeFrom=1\nschema.1.demo_business_item={schema_digest}\n')
            for version in (2, 3):
                (sql_dir / f'V{version}__add_demo_item.sql').write_text(
                    f'-- 客户演进夹具。新增版本 {version} 对应的记录，已应用版本保持原字节。\n'
                    f'INSERT INTO demo_business_item (id) VALUES ({version});\n')
        else:
            with (sql_dir / DEMO_V1).open('a', encoding='utf-8') as stream:
                stream.write('-- isolated fixture for Flyway checksum rejection\n')
        cli = str(project / 'build-delivery.sh')
        tail = ['--', *maven_args] if maven_args else []
        plan = project / 'plans/fixture-verification.lock.properties'
        approved = plan.read_bytes()
        fresh = project / 'candidate.properties'
        subprocess.run([cli, 'plan', 'fixture-verification', str(fresh), *tail], cwd=project, check=True,
                       stdout=subprocess.DEVNULL)
        if fresh.read_bytes() == approved or plan.read_bytes() != approved:
            raise RuntimeError('候选未正确隔离与批准计划的差异')
        failed = subprocess.run([cli, 'fixture-verification', str(project / 'unapproved'), *tail],
                                cwd=project, capture_output=True, text=True, check=False)
        if failed.returncode == 0 or (project / 'unapproved').exists() or plan.read_bytes() != approved:
            raise RuntimeError('未批准的客户 SQL 或描述竟进入构建，或批准锁定文件被修改')
        candidate = fresh.read_text()
        for file in sql_dir.glob('*.sql'):
            if hashlib.sha256(file.read_bytes()).hexdigest() not in candidate:
                raise RuntimeError('测试候选计划未包含期望的客户原始脚本')
        # 仅在全新隔离测试项目内批准预置的 next/drift 夹具。正常项目的 lock 始终不写。
        shutil.copyfile(fresh, plan)
        out = temporary / ('delivery-' + release)
        subprocess.run([cli, 'fixture-verification', str(out), *tail], cwd=project, check=True,
                       stdout=subprocess.DEVNULL)
        jar = out / 'migration.jar'
        with ZipFile(jar) as z:
            for file in sql_dir.glob('*.sql'):
                if z.read(DEMO_SQL + '/' + file.name) != file.read_bytes():
                    raise RuntimeError('隔离测试制品未包含经审核的原始 SQL 字节')
        result[release] = jar
    return result
