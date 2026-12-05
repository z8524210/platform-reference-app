"""只在临时工程构建不同版本的真实交付包；既有 Flyway 历史一律由 SQL 实际执行产生。"""
import hashlib
import shutil
import subprocess


SELF = 'com.platform.reference:reference-migration:0.1.0-SNAPSHOT'
MODULES = ('first', 'middle', 'last')
V1 = 'V1__create_marker.sql'
V2 = 'V2__append_marker.sql'
V3 = 'V3__append_final_marker.sql'


def build_fixture(project, output, modules, maven_args):
    """用生产打包入口构建一次性应用制品，清单中显式审核原始脚本字节及起点。"""
    resources = project / 'src/main/resources'
    entries = ['app.version=0.1.0-SNAPSHOT', 'platform.version=0.2.0-SNAPSHOT',
               'modules=' + ','.join(modules)]
    for name, (history, tables, requires, approved, scripts) in modules.items():
        location = 'db/' + name
        folder = resources / location
        folder.mkdir(parents=True, exist_ok=True)
        hashes = []
        for filename, content in scripts.items():
            payload = content.encode() if isinstance(content, str) else content
            (folder / filename).write_bytes(payload)
            hashes.append(filename + '@' + hashlib.sha256(payload).hexdigest())
        entries.extend(f'{name}.{key}={value}' for key, value in {
            'location': location, 'history': history, 'source': SELF, 'requires': requires,
            'tables': tables, 'upgradeFrom': approved, 'approved': ','.join(hashes)}.items())
    (project / 'plans/application.properties').write_text('\n'.join(entries) + '\n')
    args = [str(project / 'build-delivery.sh'), 'application', str(output)]
    if maven_args:
        args += ['--', *maven_args]
    subprocess.run(args, cwd=project, check=True, stdout=subprocess.DEVNULL)
    return output / 'migration.jar'


def fixture_packages(root, temporary, maven_args):
    """不修改仓库中的清单、资源或平台 SQL；每个版本都从干净的临时项目构建。"""
    packages = {}
    for release in ('initial', 'next', 'failure', 'drift'):
        project = temporary / ('build-' + release)
        shutil.copytree(root, project, ignore=shutil.ignore_patterns('target', '.git', '__pycache__'))
        modules = {}
        for index, name in enumerate(MODULES):
            table = name + '_marker'
            scripts = {V1: f'CREATE TABLE {table} (id INT PRIMARY KEY);\nINSERT INTO {table} VALUES (1);\n'}
            if release == 'drift' and name == 'middle':
                scripts[V1] += '-- isolated checksum discrepancy\n'
            if release in ('next', 'failure', 'drift'):
                # 后续模块在前一模块升级前无法写入 2，故实际行值也验证了执行顺序。
                previous = MODULES[index - 1] if index else None
                scripts[V2] = (f'INSERT INTO {table} SELECT id FROM {previous}_marker WHERE id=2;\n'
                               if previous else f'INSERT INTO {table} VALUES (2);\n')
                if release == 'failure' and name == 'middle':
                    scripts[V2] += f'INSERT INTO {table} VALUES (1);\n'
                if name == 'first':
                    scripts[V3] = f'INSERT INTO {table} VALUES (3);\n'
            modules[name] = (f'flyway_{name}_history', table, MODULES[index - 1] if index else '',
                             '1' if release in ('next', 'failure', 'drift') else '', scripts)
        packages[release] = build_fixture(project, temporary / ('release-' + release), modules, maven_args)
    return packages
