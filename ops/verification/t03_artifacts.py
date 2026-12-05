"""核验 T03 服务包的运行闭包与本批次平台制品。参数为本地仓库、Boot JAR、平台版本。"""
from hashlib import sha256
from pathlib import Path
import argparse
from zipfile import ZipFile

platform_jars = {
    "framework-contract", "framework-starter-web", "framework-starter-log", "framework-starter-jackson",
    "framework-starter-mybatis", "framework-starter-security", "core-common", "core-context",
    "core-exception", "core-model", "capability-auth-api", "capability-auth-starter",
    "capability-user-api", "capability-user-starter",
}


def verify(repository, server, version):
    """核验 Boot 包嵌套的每份平台依赖与指定版本的实际 Maven 原件完全相同。"""
    names = {f"{module}-{version}.jar" for module in platform_jars}
    with ZipFile(server) as app:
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
    print(sha256(server.read_bytes()).hexdigest(), server.name)
    print("PASS actual platform libraries=14; packaged local secrets=0")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repository", type=Path)
    parser.add_argument("server", type=Path)
    parser.add_argument("platform_version")
    args = parser.parse_args()
    verify(args.repository, args.server, args.platform_version)
