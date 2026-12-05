"""解析实际客户 Maven 装配，生成候选或核对已批准锁后组装受控资源。"""
import difflib
import re
import sys
from pathlib import Path, PurePosixPath
from xml.etree import ElementTree
from zipfile import ZIP_DEFLATED, ZipFile

sys.dont_write_bytecode = True
from module_plan import DESCRIPTOR, csv, ordered_modules, properties, read_module, require, sha


def embedded_coordinates(jar, gav=None):
    """验证实际交付 SQL 的 Maven 来源；带有其他坐标元信息的胖 JAR 不能冒充项目原件。"""
    if gav is None:
        metadata = [n for n in jar.namelist() if re.fullmatch(r"META-INF/maven/[^/]+/[^/]+/pom.properties", n)]
        require(len(metadata) == 1, "客户应用需要唯一的原始 Maven 薄 JAR")
        path = metadata[0]
    else:
        group, artifact, _ = gav.split(":")
        path = f"META-INF/maven/{group}/{artifact}/pom.properties"
    require(jar.namelist().count(path) == 1, "SQL 来源缺少唯一原始 Maven 坐标：" + str(gav))
    fields = properties(jar.read(path).decode("ISO-8859-1"))
    actual = ":".join(fields[k] for k in ("groupId", "artifactId", "version"))
    coordinate = r"[A-Za-z0-9][A-Za-z0-9._-]*"
    require(re.fullmatch(":".join([coordinate] * 3), actual), "不支持的 Maven 坐标")
    require(gav is None or actual == gav, "实际 Maven 制品坐标与解析来源不同：" + actual)
    return actual


def artifacts(project, listing):
    """以 Maven 解析表绑定原件与坐标。分类制品可为普通运行依赖，不能与迁移来源发生歧义。"""
    with ZipFile(project) as jar:
        require(not any(n.startswith("BOOT-INF/") for n in jar.namelist()), "请提供原始薄 JAR，无法将嵌套 Boot 类路径作为迁移来源")
        own = embedded_coordinates(jar)
    files = {own: project}
    for row in listing.read_text().splitlines():
        line = row.strip().split(" -- module ", 1)[0]
        if not line or line in ("The following files have been resolved:", "none"):
            continue
        match = re.fullmatch(r"([^:]+):([^:]+):jar:(?:([^:]+):)?([^:]+):(compile|runtime|provided|system):(/.*)", line)
        require(match, "不能识别 Maven 实际依赖：" + line)
        group, artifact, classifier, version, scope, path = match.groups()
        require(scope in ("compile", "runtime"), "包含非运行时依赖：" + line)
        gav = f"{group}:{artifact}:{version}" + (":" + classifier if classifier else "")
        require(gav not in files, "Maven 来源重复：" + gav)
        files[gav] = Path(path)
    return own, files


def scan_assembly(sources):
    """合并前独立检查同名描述；记录各原件中的 db 路径，便于核查跨来源冲突。"""
    modules, paths = {}, {}
    for gav, file in sources.items():
        with ZipFile(file) as jar:
            names = jar.namelist()
            count = names.count(DESCRIPTOR)
            require(count <= 1, "同一制品的描述资源歧义：" + gav)
            require(not any(n.startswith("META-INF/versions/") and n.endswith("/" + DESCRIPTOR) for n in names),
                    "描述不得依据运行时 Java 版本切换：" + gav)
            if count:
                require(gav.count(":") == 2, "分类制品不能作为唯一迁移来源：" + gav)
                embedded_coordinates(jar, gav)
                module = read_module(gav, jar)
                require(module.name not in modules, "模块标识重复：" + module.name)
                modules[module.name] = module
            db_files = []
            for n in names:
                if n.endswith("/"):
                    continue
                require(not n.startswith("/") and "\\" not in n and not any(p in ("", ".", "..") for p in n.split("/")),
                        "制品资源路径异常：" + gav)
                require(n != "migration-plan.properties" and not n.startswith("META-INF/migration/"),
                        "制品占用构建保留路径：" + gav)
                if n.startswith("db/"):
                    db_files.append(n)
            paths[gav] = db_files
    return modules, paths


def is_migration_sql(path):
    """识别任何模块都必须声明所有权的版本 SQL 和平台 SQL。"""
    return (re.fullmatch(r"V[^/]*__[^/]*\.sql", PurePosixPath(path).name, re.I)
            or path.startswith("db/platform/") and path.lower().endswith(".sql"))


def check_sql_owners(ordered, paths):
    """所有装配原件中的版本 SQL 都须归属其自身的描述。"""
    for gav, names in paths.items():
        for path in names:
            owner = next((m for m in ordered if path.startswith(m.fields["location"] + "/")), None)
            if owner:
                require(owner.source == gav, "SQL 来源冲突：" + path + " / " + gav)
                continue
            require(not is_migration_sql(path), "正式 SQL 缺少对应模块描述或归属目录：" + gav)


def candidate(selection_file, assembly, runtime, app_version, platform_version):
    """只按真实应用装配生成候选；技术工具附带的资源不能扩充客户选择范围。"""
    choices = properties(selection_file.read_text(encoding="utf-8"))
    require(set(choices) == {"modules"}, "应用选择仅支持 modules")
    modules, paths = scan_assembly(assembly)
    for gav in runtime.keys() & assembly.keys():
        if runtime[gav] != assembly[gav]:
            require(sha(runtime[gav].read_bytes()) == sha(assembly[gav].read_bytes()), "同一 Maven 坐标解析出不同字节：" + gav)
    ordered = ordered_modules(csv(choices["modules"]), modules)
    extra = {gav: file for gav, file in runtime.items() if gav not in assembly}
    if extra:
        extra_modules, extra_paths = scan_assembly(extra)
        require(not extra_modules, "工具运行依赖不能代替客户应用装配")
        paths.update(extra_paths)
    # 先识别全部模块，再判断每份原件中的 db 路径。未声明的客户依赖也不能静默丢弃其版本 SQL。
    check_sql_owners(ordered, paths)
    lines = [f"app.version={app_version}", f"platform.version={platform_version}",
             "modules=" + ",".join(m.name for m in ordered)]
    for module in ordered:
        lines.extend(module.plan_lines())
    return ("\n".join(lines) + "\n").encode(), ordered


def write_reviewed(path, plan, modules, bundled):
    """仅交付执行器依赖及批准的迁移资源；保留 GAV 区隔的原始声明，业务类不进入独立工具。"""
    hashes = []
    with ZipFile(path, "w", ZIP_DEFLATED) as out:
        out.writestr("migration-plan.properties", plan)
        for module in modules:
            out.writestr(f"META-INF/migration/descriptors/{module.name}.properties", module.descriptor)
            for name, data in module.scripts.items():
                out.writestr(name, data)
        for gav, source in sorted(bundled.items()):
            hashes.append(sha(source.read_bytes()) + "  " + gav)
            with ZipFile(source) as jar:
                for entry in jar.infolist():
                    name = entry.filename
                    if entry.is_dir() or name.endswith(".class"):
                        continue
                    if name == "META-INF/MANIFEST.MF" or re.search("licen[cs]e|copying|copyright|notice", PurePosixPath(name).name, re.I):
                        out.writestr(f"META-INF/migration/licenses/{gav.replace(':', '/')}/{name}", jar.read(entry))
        out.writestr("META-INF/migration/artifacts.sha256", "\n".join(hashes) + "\n")


def compare_lock(locked, plan):
    """复制给交付物的锁与候选须逐字节一致。任何差异只报告，绝不修改批准记录。"""
    previous = locked.read_bytes() if locked.is_file() else b""
    diff = "".join(difflib.unified_diff(previous.decode().splitlines(True), plan.decode().splitlines(True),
                                        fromfile=locked.name, tofile="candidate"))
    if diff:
        print(diff, end="")
    return previous == plan


def main():
    action, selection, work, output = sys.argv[1:]
    selection, work, output = Path(selection), Path(work), Path(output)
    locked = selection.with_suffix(".lock.properties")
    tool, runtime = artifacts(work / "migration.jar", work / "resolved.txt")
    with ZipFile(runtime[tool]) as jar:
        group, artifact, _ = tool.split(":")
        pom = ElementTree.fromstring(jar.read(f"META-INF/maven/{group}/{artifact}/pom.xml"))
        platform_version = pom.findtext("{*}properties/{*}platform.version")
    project = work / "application"
    if project.is_dir():
        originals = sorted((project / "target").glob("*.jar"))
        require(len(originals) == 1, "客户应用构建未产生唯一薄 JAR")
        app, assembly = artifacts(originals[0], project / "resolved.txt")
    else:
        app, assembly = tool, runtime
    plan, modules = candidate(selection, assembly, runtime, app.split(":")[-1], platform_version)
    matches = compare_lock(locked, plan)
    if action == "plan":
        require(not output.name.endswith(".lock.properties") and output.resolve() != selection.resolve(),
                "候选不能写入选择或批准文件")
        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open("xb") as stream:
            stream.write(plan)
        print("候选已生成，请审核差异：" + str(output))
        return
    require(action == "build" and matches, "已批准迁移锁缺失或与实际输入不符，请先生成候选并审核")
    bundled = {**runtime, **{m.source: assembly[m.source] for m in modules}}
    write_reviewed(work / "reviewed-resources.jar", plan, modules, bundled)
    (work / "executable").mkdir()


if __name__ == "__main__":
    try:
        main()
    except (OSError, KeyError, ValueError) as error:
        sys.exit("迁移计划构建失败：" + str(error))
