"""用复制后的最终交付物验证离线执行、原始字节、版本顺序和安全拒绝。隔离探针使用 macOS sandbox-exec。"""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import warnings
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
SOURCE = "com.platform:capability-user-starter:0.2.0-SNAPSHOT"
LOCATION = "db/platform/user/"
V1 = "V1__create_user_accounts.sql"
V2 = "V2__document_user_schema.sql"
PLAN = "migration-plan.properties"
DESCRIPTORS = "META-INF/migration/descriptors/"
RAW_DESCRIPTOR = "META-INF/platform/migration.properties"


def check(ok, description):
    if not ok:
        raise AssertionError(description)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def run(argv, cwd, env, success=True, contains=None):
    result = subprocess.run(argv, cwd=cwd, env=env, capture_output=True, text=True, timeout=45,
                            stdin=subprocess.DEVNULL)
    output = result.stdout + result.stderr
    check((result.returncode == 0) == success, f"{Path(argv[-1]).name}: exit={result.returncode}\n{output}")
    if contains:
        check(contains in output, f"预期 {contains!r}，实际 {output!r}")
    return result.returncode


def check_offline_classes(trace):
    """核对 JVM 确实进入导出路径，且未加载数据库配置、JDBC/网络连接或 Flyway 执行引擎。"""
    classes = trace.read_text()
    for forbidden in ("org.flywaydb.core.Flyway ", "java.sql.DriverManager ", "com.mysql.cj.jdbc.Driver ",
                      "java.sql.Connection ", "java.net.Socket ", "com.platform.reference.migration.DatabaseSettings "):
        check(forbidden not in classes, "导出进程加载数据库引擎、JDBC 或 Socket: " + forbidden)
    check("com.platform.reference.migration.SqlExport " in classes, "缺少实际导出进程类加载证据")


def altered(source, dest, *, add=(), remove=(), plan=None):
    """仅改写隔离夹具副本，用于资源缺失、冲突和审核边界负例。"""
    with ZipFile(source) as original, ZipFile(dest, "w") as changed:
        for item in original.infolist():
            if item.filename in remove:
                continue
            data = original.read(item)
            if item.filename == PLAN and plan is not None:
                data = plan(data.decode()).encode()
            changed.writestr(item, data)
        for name, data in add:
            with warnings.catch_warnings():
                warnings.filterwarnings("ignore", message="Duplicate name")
                changed.writestr(name, data)


def verification(args, tmp):
    java = args.java_home.resolve() / "bin/java"
    delivery = args.delivery.resolve()
    repository = args.repository.resolve()
    gav = SOURCE.split(":")
    starter = repository.joinpath(*gav[0].split("."), gav[1], gav[2], f"{gav[1]}-{gav[2]}.jar")
    with ZipFile(starter) as original:
        source_sql = {name: original.read(LOCATION + name) for name in (V1, V2)}
    copies = tmp / "独立 delivery"
    production = copies / "migration"
    user = copies / "user-verification"
    shutil.copytree(delivery / "migration", production)
    shutil.copytree(delivery / "user-verification", user)
    combined = copies / "fixture-verification"
    shutil.copytree(delivery / combined.name, combined)
    caller = tmp / "customer working dir"
    caller.mkdir()
    home = tmp / "empty-home"
    home.mkdir()
    env = {"HOME": str(home), "PATH": "/usr/bin:/bin", "JAVA_HOME": str(java.parent.parent),
           "LANG": "en_US.UTF-8", "TMPDIR": str(tmp)}
    # 子进程内同时屏蔽原工程、实际库、工具和原制品目录。探针在同一策略下证明确实收到 EPERM。
    blocked = [HERE.parents[2], repository, delivery, Path.home() / ".m2",
               Path("/Applications/IntelliJ IDEA.app")]
    mvn = shutil.which("mvn")
    if mvn:
        blocked.append(Path(mvn).resolve().parent.parent)
    blocked.append(args.customer_artifact.resolve())
    blocked.extend(path.resolve() for path in args.deny)
    paths = " ".join("(subpath " + json.dumps(str(p), ensure_ascii=False) + ")" for p in blocked)
    policy = f"(version 1) (allow default) (deny network*) (deny file-read* {paths})"
    cage = ["/usr/bin/sandbox-exec", "-p", policy]

    for path in [HERE / "pom.xml", starter, delivery / "migration/migration.jar"]:
        run(cage + ["/bin/cat", str(path)], caller, env, False, "Operation not permitted")
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        probe = ["-c", "import sys,socket; s=socket.socket(); print(s.connect_ex(('127.0.0.1',int(sys.argv[1]))))",
                 str(listener.getsockname()[1])]
        run([sys.executable] + probe, caller, env, contains="0\n")
        run(cage + [sys.executable] + probe, caller, env, contains="1\n")
    print("sandbox-exec: source POM, original JAR and Maven artifact read denied (EPERM); "
          "local TCP positive control succeeded outside, EPERM inside. No MIGRATION_* in runtime env.")

    # 导出进程的 JVM 类加载日志验证 JDBC 与 Flyway 引擎从未加载，避免只依赖“无连接错误”。
    trace = caller / "class-load.log"
    def direct(jar, *argv, **kwargs):
        return run(cage + [str(java), "-Duser.home=" + str(home), "-Xlog:class+load=info:file=" + str(trace),
                           "-jar", str(jar), *argv], caller, env, **kwargs)

    def shell(package, *argv, **kwargs):
        return run(cage + [str(package / "migrate.sh"), *argv], caller, env, **kwargs)

    prod_jar, user_jar = production / "migration.jar", user / "migration.jar"
    before = sha(user_jar.read_bytes())
    print("SHA256 production JAR", sha(prod_jar.read_bytes()))
    print("SHA256 user-verification JAR", before)
    print("SHA256 source", SOURCE, sha(starter.read_bytes()))
    with ZipFile(prod_jar) as archive:
        check(not any(n.startswith(DESCRIPTORS) and n.endswith(".properties") or n.endswith(".sql") and n.startswith("db/") for n in archive.namelist()),
              "正式 JAR 夹带业务 SQL")
    with ZipFile(user_jar) as archive:
        check((sha(starter.read_bytes()) + "  " + SOURCE) in
              archive.read("META-INF/migration/artifacts.sha256").decode().splitlines(), "构建输入制品摘要缺失")
        for name, content in source_sql.items():
            check(archive.read(LOCATION + name) == content, "专项合并 JAR 与平台制品不符")

    shell(production)
    for action in ("migrate", "validate", "info"):
        direct(prod_jar, action)
    shell(production, "export", contains="没有需要导出的正式 SQL")
    default_export = caller / "sql-export"
    check({f.name for f in default_export.iterdir()} == {"manifest.txt", "README.md", "checksums.sha256"}
          and not (default_export / "checksums.sha256").read_bytes(), "空清单导出内容异常")
    print("production: shell (default migrate, export), java -jar (migrate/validate/info): exit=0; "
          "sql-export contains README.md, manifest.txt, checksums.sha256 only.")

    direct(user_jar, "export", "--output", "customer sql")
    check_offline_classes(trace)
    default_export.rename(caller / "formal-empty-guides")
    direct(user_jar, "export")
    shell(user, "export", "--output", "shell sql")
    for output in ("customer sql", "sql-export", "shell sql"):
        base = caller / output
        manifest = (base / "manifest.txt").read_text()
        check(manifest.startswith("app.version=0.1.0-SNAPSHOT\nplatform.version=0.2.0-SNAPSHOT\nmodules=user\n"),
              "来源清单版本或所有者不符")
        names = {p.relative_to(base).as_posix() for p in base.rglob("*") if p.is_file()}
        check(names == {"01-user/" + name for name in source_sql} | {"manifest.txt", "checksums.sha256", "README.md"},
              "额外交付文件或缺少交付文件")
        expected_sums = ""
        for version, (name, content) in enumerate(source_sql.items(), start=1):
            rel = "01-user/" + name
            check((base / rel).read_bytes() == content, "导出未保留原始字节")
            expected_sums += sha(content) + "  " + rel + "\n"
            check(f"user\tflyway_user_history\t{SOURCE}\t{LOCATION}{name}\t{rel}\t{version}\t{sha(content)}"
                  in manifest, "来源、资源路径、目标、版本或摘要错误")
        check((base / "checksums.sha256").read_text() == expected_sums, "顺序或文件摘要错误")
        guide = (base / "README.md").read_text()
        for term in ("MySQL 8.4", "空库", "存量库", "停止", "基线", "REFERENCES", "前置模块", "Flyway"):
            check(term in guide, "交付说明缺少 " + term)
        check(guide.index(V1) < guide.index(V2) and manifest.index(V1) < manifest.index(V2), "文件顺序错误")
    print("user: both java -jar and shell export --output <space path>: exit=0; "
          "no DatabaseSettings/JDBC/Flyway engine/java.net.Socket loaded; direct default export exit=0.")
    for name, content in source_sql.items():
        print("byte-equal source JAR / shaded JAR / all three exports", name, len(content), sha(content))

    # 三个原始 Maven 制品独立比较，避免用最终 JAR 自证来源。排序须由 demo 对 auth 的依赖确定。
    direct(combined / "migration.jar", "export", "--output", "combined")
    check_offline_classes(trace)
    bundle = caller / "combined"
    expected_paths = []
    print("SHA256 fixture-verification JAR", sha((combined / "migration.jar").read_bytes()))
    with ZipFile(combined / "migration.jar") as packed:
        lock = dict(line.split("=", 1) for line in packed.read(PLAN).decode().splitlines()
                    if line and not line.startswith("#"))
        check(lock["modules"] == "user,auth,demo-business", "依赖排序不正确")
        recorded_sources = packed.read("META-INF/migration/artifacts.sha256").decode().splitlines()
        for order, module in enumerate(lock["modules"].split(","), 1):
            gav = lock[module + ".source"]
            group, name, version = gav.split(":")
            jar = args.customer_artifact if module == "demo-business" else (
                repository.joinpath(*group.split("."), name, version, f"{name}-{version}.jar"))
            print("SHA256 checked source JAR", gav, sha(jar.read_bytes()))
            check(sha(jar.read_bytes()) + "  " + gav in recorded_sources, "组合来源记录不匹配")
            with ZipFile(jar) as origin:
                raw = origin.read(RAW_DESCRIPTOR)
                check(packed.read(DESCRIPTORS + module + ".properties") == raw
                      and sha(raw) == lock[module + ".descriptorSha256"], "没有保留原始描述或摘要")
                print("byte-equal descriptor", module, gav, sha(raw))
                for approved in lock[module + ".approved"].split(","):
                    filename, digest = approved.split("@")
                    resource = lock[module + ".location"] + "/" + filename
                    content = origin.read(resource)
                    relative = f"{order:02d}-{module}/{filename}"
                    expected_paths.append(relative)
                    check(packed.read(resource) == (bundle / relative).read_bytes() == content
                          and sha(content) == digest, "实际来源、最终 JAR 与离线导出字节不符")
                    check(f"{gav}\t{resource}\t{relative}\t" in (bundle / "manifest.txt").read_text(),
                          "缺少原始制品 SQL 来源")
                    print("byte-equal combined SQL", relative, digest)
    checksums = (bundle / "checksums.sha256").read_text().splitlines()
    check(len(expected_paths) == 5 and [line.split("  ")[1] for line in checksums] == expected_paths
          and sorted(expected_paths) == sorted(path.relative_to(bundle).as_posix() for path in bundle.rglob("*.sql")),
          "组合 SQL 范围或顺序异常")

    # 输出冲突保留已有文件，链接本身、失效链接及父级链接都不能成为输出路径。
    existing = caller / "existing"
    existing.mkdir()
    (existing / "owner").write_bytes(b"preserve")
    (caller / "linked").symlink_to(existing, target_is_directory=True)
    (caller / "dangling").symlink_to(caller / "absent", target_is_directory=True)
    shared = caller / "shared"
    shared.mkdir()
    shared.chmod(0o777)
    for target in ("existing", "linked", "dangling", "linked/new", "existing/../escaped", "shared/new"):
        shell(user, "export", "--output", target, success=False)
    check((existing / "owner").read_bytes() == b"preserve" and list(existing.iterdir()) == [existing / "owner"]
          and not (caller / "absent").exists() and not (caller / "escaped").exists() and not list(shared.iterdir()), "已有文件被修改或输出越界")
    for argv in (("export", "--unknown"), ("export", "--output"), ("user", "migrate")):
        shell(production, *argv, success=False)
    print("shell: 6 output conflicts/symlink/traversal and 3 invalid/out-of-scope calls: nonzero; sentinel unchanged.")

    interrupted = caller / "interrupted"
    denied_file = json.dumps(str(interrupted / "01-user" / V2), ensure_ascii=False)
    fault = ["/usr/bin/sandbox-exec", "-p", policy + f" (deny file-write* (literal {denied_file}))"]
    run(fault + [str(java), "-jar", str(user_jar), "export", "--output", "interrupted"], caller, env, False)
    check((interrupted / "INCOMPLETE").is_file() and (interrupted / "01-user" / V1).read_bytes() == source_sql[V1]
          and not (interrupted / "README.md").exists(), "中途文件系统拒绝后缺少未完成标志")
    print("injected filesystem denial at V2: nonzero; V1 and INCOMPLETE retained, no completion README.")

    archived = caller / "fixture.jar"
    fixture_sql = b"-- fixture\r\nSELECT 1;\r\n"
    def approval(name):
        return lambda p: p.replace("user.approved=", f"user.approved={name}@{sha(fixture_sql)},")
    with ZipFile(user_jar) as archive:
        user_descriptor = archive.read(DESCRIPTORS + "user.properties")
    missing_dependency = user_descriptor + b"\nrequires=missing\n"
    negatives = [
        ("missing module descriptor", dict(remove=[DESCRIPTORS + "user.properties"])),
        ("changed descriptor bytes", dict(remove=[DESCRIPTORS + "user.properties"],
                                          add=[(DESCRIPTORS + "user.properties", user_descriptor + b"\n")])),
        ("unselected descriptor", dict(add=[(DESCRIPTORS + "unexpected.properties", b"module=unexpected\n")])),
        ("missing approved SQL", dict(remove=[LOCATION + V1])),
        ("duplicate JAR entry", dict(add=[(LOCATION + V1, source_sql[V1])])),
        ("duplicate Flyway version", dict(add=[(LOCATION + "V1_0__equivalent.sql", fixture_sql)],
                                          plan=approval("V1_0__equivalent.sql"))),
        ("zero version reserved for baseline", dict(add=[(LOCATION + "V0__reserved.sql", fixture_sql)],
                                                    plan=approval("V0__reserved.sql"))),
        ("User contract mismatch", dict(plan=lambda p: p.replace("user.history=flyway_user_history",
                                                                 "user.history=customer_history"))),
        ("unapproved V3", dict(add=[(LOCATION + "V3__extra.sql", fixture_sql)])),
        ("changed raw bytes", dict(remove=[LOCATION + V1], add=[(LOCATION + V1, source_sql[V1] + b"\n")])),
        ("nested path", dict(add=[(LOCATION + "inner/V1__extra.sql", fixture_sql)])),
        ("traversal entry", dict(add=[(LOCATION + "../outside.sql", fixture_sql)])),
        ("callback", dict(add=[(LOCATION + "beforeMigrate.sql", fixture_sql)])),
        ("sidecar", dict(add=[(LOCATION + V1 + ".conf", b"executeInTransaction=false")])),
        ("version-dependent SQL", dict(add=[("META-INF/versions/17/" + LOCATION + V1, fixture_sql)])),
        ("duplicate plan field", dict(plan=lambda p: p + "\nmodules=\n")),
        ("missing dependency", dict(remove=[DESCRIPTORS + "user.properties"],
                                    add=[(DESCRIPTORS + "user.properties", missing_dependency)],
                                    plan=lambda p: p.replace("user.requires=", "user.requires=missing")
                                                    .replace(sha(user_descriptor), sha(missing_dependency)))),
    ]
    reasons = {
        "missing module descriptor": "缺少已审核的模块描述",
        "changed descriptor bytes": "模块描述原始摘要不符",
        "unselected descriptor": "存在未选装模块描述",
        "missing approved SQL": "制品缺少审核清单中的 SQL",
        "duplicate JAR entry": "JAR 中出现重复资源路径",
        "duplicate Flyway version": "相同 Flyway 版本",
        "zero version reserved for baseline": "版本 0 保留",
        "User contract mismatch": "锁定策略与模块描述不一致",
        "unapproved V3": "未经审核的版本化 SQL",
        "changed raw bytes": "与审核摘要不一致",
        "nested path": "审核目录包含异常路径",
        "traversal entry": "异常 JAR 资源路径",
        "callback": "回调或非版本化资源",
        "sidecar": "回调或非版本化资源",
        "version-dependent SQL": "不可随 Java 版本切换",
        "duplicate plan field": "清单出现重复属性",
        "missing dependency": "模块依赖缺失或执行顺序错误",
    }
    for label, change in negatives:
        altered(user_jar, archived, **change)
        direct(archived, "export", "--output", "should-not-exist", success=False, contains=reasons[label])
        check(not (caller / "should-not-exist").exists(), "资源预检失败后仍写出目录")
        print("rejected before output:", label)

    added = "V10__approved_fixture.sql"
    trailer = "V1__trailer_fixture.sql"
    alpha_descriptor = b"module=alpha\nlocation=db/alpha\nrequires=user\n"
    def ordered_plan(original):
        return approval(added)(original).replace("modules=user", "modules=user,alpha") + (
            "\nalpha.descriptorSha256=" + sha(alpha_descriptor) +
            "\nalpha.lockPrefix=platform.alpha.\nalpha.lockWait=15\nalpha.tables=\nalpha.columns=\nalpha.constraints="
            "\nalpha.indexes=\nalpha.upgradeFrom=\nalpha.location=db/alpha\nalpha.requires=user\nalpha.history=flyway_alpha_history"
            "\nalpha.source=com.platform.reference:reference-migration:0.1.0-SNAPSHOT\nalpha.approved="
            + trailer + "@" + sha(fixture_sql) + "\n")
    altered(user_jar, archived, add=[(LOCATION + added, fixture_sql), ("db/unselected/V1__fixture.sql", fixture_sql),
                                     ("db/alpha/" + trailer, fixture_sql), (DESCRIPTORS + "alpha.properties", alpha_descriptor)],
            plan=ordered_plan)
    direct(archived, "export", "--output", "ordered-fixture")
    sums = (caller / "ordered-fixture/checksums.sha256").read_text().splitlines()
    check([line.split("  ")[1] for line in sums] == ["01-user/" + name for name in (V1, V2, added)] + ["02-alpha/" + trailer],
          "V2/V10 版本顺序或未登记范围错误")
    check((caller / "ordered-fixture/01-user" / added).read_bytes() == fixture_sql, "夹具 CRLF 未保留")
    check(sha(user_jar.read_bytes()) == before, "原始专项交付制品被修改")
    print("isolated fixture: approved V10 and original CRLF preserved; V1,V2,V10 order; module order user then alpha; unselected module excluded.")
    print("PASS")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--delivery", type=Path, default=HERE / "target/delivery")
    parser.add_argument("--repository", type=Path, required=True, help="本次构建实际解析 User Starter 的 Maven 库")
    parser.add_argument("--customer-artifact", type=Path,
                        default=HERE / "src/test/fixtures/demo-business/target/demo-business-0.1.0-SNAPSHOT.jar",
                        help="独立构建的客户薄 JAR；整包摘要必须匹配正式合并前记录")
    parser.add_argument("--java-home", type=Path, required=True)
    parser.add_argument("--deny", type=Path, action="append", default=[], help="还要拒绝读取的原依赖目录，可重复")
    options = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="p01 export ") as staging:
        verification(options, Path(staging).resolve())
