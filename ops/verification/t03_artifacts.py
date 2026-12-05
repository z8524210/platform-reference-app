"""核验 T03 候选包的独立来源、正式迁移资源及平台依赖边界。参数为本地制品仓库、server.jar、migration.jar、离线导出目录。"""
from hashlib import sha256
from pathlib import Path
import sys
from zipfile import ZipFile

sys.dont_write_bytecode = True
root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root / "ops/migration/build"))
from verify_inputs import check_inputs

platform_jars = {
    "framework-contract", "framework-starter-web", "framework-starter-log", "framework-starter-jackson",
    "framework-starter-mybatis", "framework-starter-security", "core-common", "core-context",
    "core-exception", "core-model", "capability-auth-api", "capability-auth-starter",
    "capability-user-api", "capability-user-starter",
}


def verify(repository, server, migration, exported):
    """同批次仓库 JAR、实际 Boot 运行闭包及 SHA 锁定的原始 SQL 必须相符。"""
    plan, _ = check_inputs(repository, migration, {})
    assert plan["modules"] == "user,auth"
    version = plan["platform.version"]
    names = {f"{module}-{version}.jar" for module in platform_jars}
    with ZipFile(server) as app, ZipFile(migration) as job:
        files = app.namelist()
        assert app.testzip() is None
        assert not any("application-local." in name or name.endswith((".pk8", ".pem")) for name in files)
        libraries = {Path(name).name for name in files if name.startswith("BOOT-INF/lib/") and name.endswith(".jar")}
        actual = {name for name in libraries if name.startswith(("framework-", "core-", "capability-"))}
        assert actual == names, (actual - names, names - actual)
        assert not any(name.startswith(("flyway-", "spring-data-redis", "spring-kafka", "spring-rabbit")) for name in libraries)
        for module in sorted(platform_jars):
            name = f"{module}-{version}.jar"
            payload = app.read("BOOT-INF/lib/" + name)
            assert payload == (repository / "com/platform" / module / version / name).read_bytes()
            print(sha256(payload).hexdigest(), name)
        locked = (root / "ops/migration/plans/application.lock.properties").read_bytes()
        assert job.read("migration-plan.properties") == locked
        sql = sorted(name for name in job.namelist() if name.endswith(".sql"))
        paths = sorted(exported.rglob("*.sql"))
        assert len(sql) == len(paths) == 4
        for name in sql:
            path, = [p for p in paths if p.name == Path(name).name]
            payload = path.read_bytes()
            assert payload == job.read(name)
            print(sha256(payload).hexdigest(), name)
    for path in (server, migration):
        print(sha256(path.read_bytes()).hexdigest(), path.name)
    print("PASS actual platform libraries=14; selected modules=user,auth; SQL=4; packaged local secrets=0")


if __name__ == "__main__":
    verify(*(Path(arg) for arg in sys.argv[1:]))
