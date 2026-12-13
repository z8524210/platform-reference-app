"""核验 T03 服务包的运行闭包与本批次平台制品。参数为本地仓库、Boot JAR、平台版本。"""
from hashlib import sha256
from pathlib import Path
import argparse
from zipfile import ZipFile

from t03_mysql import read_delivery

platform_jars = {
    "framework-contract", "framework-starter-web", "framework-starter-log", "framework-starter-jackson",
    "framework-starter-mybatis", "framework-starter-security", "core-common", "core-context",
    "core-exception", "core-model", "capability-auth-api", "capability-auth-starter",
    "capability-user-api", "capability-user-starter",
}


def verify(repository, server, version, local_fixture=None, *, with_permission=False):
    """核验 Boot 包嵌套的每份平台依赖与指定版本的实际 Maven 原件完全相同。"""
    expected = platform_jars.copy()
    if with_permission:
        # 保留历史双能力入口；现行管理应用必须同时包含三个新增能力的 API 和 Starter。
        expected.update(f"capability-{name}-{kind}" for name in ("permission", "organization", "audit")
                        for kind in ("api", "starter"))
    names = {f"{module}-{version}.jar" for module in expected}
    with ZipFile(server) as app:
        files = app.namelist()
        assert app.testzip() is None
        for name in files:
            path = Path(name)
            assert path.suffix.lower() not in {".pk8", ".pem", ".key", ".p12", ".pfx", ".jks"}
            assert ".secrets" not in path.parts and path.name != "approval.properties"
            assert path.name != ".env" and not path.name.startswith(".env.")
        # 仅接受与源外审核过的无秘密夹具逐字节一致的 local 文件，防止混入开发机配置。
        local_files = [name for name in files if Path(name).name.startswith("application-local.")]
        if local_fixture is None:
            assert not local_files, "存在 local 配置，请用 --local-fixture 指定已审核的无秘密夹具"
        else:
            assert local_fixture.name.startswith("application-local.")
            assert local_files == ["BOOT-INF/classes/" + local_fixture.name]
            assert app.read(local_files[0]) == local_fixture.read_bytes(), "包内 local 配置与夹具不一致"
        libraries = {Path(name).name for name in files if name.startswith("BOOT-INF/lib/") and name.endswith(".jar")}
        actual = {name for name in libraries if name.startswith(("framework-", "core-", "capability-"))}
        assert actual == names, (actual - names, names - actual)
        assert not any(name.startswith(("flyway-", "spring-data-redis", "spring-kafka", "spring-rabbit")) for name in libraries)
        for module in sorted(expected):
            name = f"{module}-{version}.jar"
            payload = app.read("BOOT-INF/lib/" + name)
            assert payload == (repository / "com/platform" / module / version / name).read_bytes()
            print(sha256(payload).hexdigest(), name)
    print(sha256(server.read_bytes()).hexdigest(), server.name)
    print(f"PASS actual platform libraries={len(expected)}; sensitive file checks passed; local files=", len(local_files))


def verify_delivery(repository, directory, version, *, with_permission=False):
    """比较本次实际交付、清单摘要与仓库中对应 Starter JAR 的原始 SQL。"""
    if with_permission:
        from t04_mysql import Lab
        scripts = Lab.delivery_scripts(directory)
    else:
        scripts = read_delivery(directory)
    for relative, data in scripts:
        folder, filename = relative.split("/")
        module = folder.split("-", 1)[1]
        artifact = f"capability-{module}-starter"
        source = repository / "com/platform" / artifact / version / f"{artifact}-{version}.jar"
        with ZipFile(source) as jar:
            assert jar.read(f"db/platform/{module}/{filename}") == data
        print(sha256(data).hexdigest(), relative)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repository", type=Path)
    parser.add_argument("server", type=Path)
    parser.add_argument("platform_version")
    parser.add_argument("--delivery", type=Path, help="参考应用同批导出的 SQL 交付目录")
    parser.add_argument("--local-fixture", type=Path, help="独立审核的无秘密 application-local 配置原件")
    parser.add_argument("--with-permission", action="store_true", help="核对 T05 固定的二十个独立平台依赖")
    args = parser.parse_args()
    verify(args.repository, args.server, args.platform_version, args.local_fixture, with_permission=args.with_permission)
    if args.delivery:
        verify_delivery(args.repository, args.delivery, args.platform_version, with_permission=args.with_permission)
