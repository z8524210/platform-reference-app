"""从 Maven 实际运行依赖和本次处理的应用资源生成 DBA 交付目录。"""
import argparse
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import BadZipFile

from module_plan import ID, SQL, csv, ordered_modules, require, sha
from prepare_resources import artifacts, check_sql_owners, is_migration_sql, scan_assembly

DEFAULT = Path(__file__).resolve().parents[1] / "sql-export.properties"
NS = "{http://maven.apache.org/POM/4.0.0}"
ET.register_namespace("", NS[1:-1])


def configuration(path):
    """配置仅解释三个 UTF-8 字段，路径中的空格保留原义。"""
    values = {}
    for raw in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw.strip()
        if not line or line.startswith(("#", "!")):
            continue
        key, sep, value = line.partition("=")
        key, value = key.strip(), value.strip()
        require(key in {"application.pom", "output", "modules"}, "未知配置项：" + key)
        require(sep and value and key not in values, "空值、缺少等号或重复键：" + key)
        values[key] = value
    require(len(values) == 3, "配置必须包含 application.pom、modules、output")
    selection = csv(values["modules"])
    require(all(re.fullmatch(ID, name) for name in selection), "模块标识无效")
    base = path.absolute().parent.resolve()
    pom = (base / values["application.pom"]).resolve()
    require(pom.is_file(), "Maven POM 不存在：" + str(pom))
    require(os.access(pom.parent, os.W_OK | os.X_OK), "应用 POM 目录不可写，无法准备临时资源构建")
    output = base / values["output"]
    require(output.name not in ("", ".."), "output 必须指定新目录名")
    # 仅配置作者给出的路径可显式引用上级；先验明其中的链接，再作词法归一化。
    for parent in output.parents:
        require(not parent.is_symlink() or system_alias(parent), "输出父目录不得经过符号链接：" + str(parent))
    output = Path(os.path.normpath(output))
    for parent in reversed(output.parents):
        parent.mkdir(mode=0o700, exist_ok=True)
        info = parent.stat() if system_alias(parent) else parent.lstat()
        require(stat.S_ISDIR(info.st_mode) and info.st_uid in (0, os.geteuid())
                and (not info.st_mode & 0o022 or info.st_mode & stat.S_ISVTX),
                "输出父目录须为可信用户或系统拥有的真实目录：" + str(parent))
    require(not os.path.lexists(output), "输出目录已存在，请选择新的 output：" + str(output))
    require(os.access(output.parent, os.W_OK | os.X_OK), "输出父目录不可写")
    return pom, selection, output


def system_alias(path):
    """macOS 的系统临时目录别名由 root 管理。"""
    return sys.platform == "darwin" and str(path) in ("/tmp", "/var") and path.resolve() == Path("/private") / path.name


def environment(pom):
    """直接检查 Maven 所用 JVM，避免仅依据 PATH 或 JAVA_HOME 的表面值。"""
    require(shutil.which("mvn"), "需要 Maven 3.6.3 或更高版本")
    run = subprocess.run(["mvn", "-v"], cwd=pom.parent, capture_output=True, text=True)
    info = re.sub(r"\x1b\[[0-9;]*m", "", run.stdout + run.stderr)
    vm = re.search(r"Java version: (?:1\.)?(\d+)", info)
    mv = re.search(r"Apache Maven (\d+)\.(\d+)\.(\d+)", info)
    require(run.returncode == 0 and vm and int(vm[1]) >= 17,
            "Maven 实际运行需要 JDK 17+；请检查 mvn -v，并在当前终端选择 JDK 17 或 21。")
    require(mv and tuple(map(int, mv.groups())) >= (3, 6, 3), "需要 Maven 3.6.3 或更高版本")


def maven_options(args):
    """仅允许仓库、设置、profile 等构建选项，不接受额外的生命周期或部署目标。"""
    result = []
    it = iter(args)
    for arg in it:
        if arg in ("-s", "--settings", "-gs", "--global-settings"):
            value = next(it, None)
            require(value and Path(value).is_file(), "Maven settings 不存在")
            result.extend([arg, str(Path(value).resolve())])
        elif arg == "-P":
            profile = next(it, None)
            require(profile and not profile.startswith("-"), "缺少 Maven profile")
            result.extend([arg, profile])
        else:
            require(arg in ("-o", "--offline", "-U", "-q") or re.fullmatch(r"-[DP].+", arg),
                    "不支持的 Maven 选项：" + arg)
            result.append(arg)
    return result


def project_resources(root, pom, work, maven):
    """按有效模型核查支持范围，再用原 POM 的继承、profile 和资源配置生成本次资源制品。"""
    require(root.tag == NS + "project" and root.findtext(NS+"packaging", "jar") == "jar"
            and root.find(NS+"modules") is None, "需要可独立构建的单模块 Maven JAR 应用")
    build = root.find(NS+"build")
    old_output = Path(build.findtext(NS+"directory")).resolve()
    for resource in build.findall(f"{NS}resources/{NS}resource"):
        directory = Path(resource.findtext(NS+"directory")).resolve()
        target = Path(resource.findtext(NS+"targetPath", ""))
        require(directory != old_output and old_output not in directory.parents,
                "生成资源位于旧 build.directory，需使用独立原始资源模块")
        require(not target.is_absolute() and ".." not in target.parts, "不支持越界的资源 targetPath")
    final_name = build.findtext(NS+"finalName", "")
    require(final_name not in ("", ".", "..") and Path(final_name).name == final_name,
            "应用 JAR 的 finalName 必须为文件名")
    for plugin in build.findall(f"{NS}plugins/{NS}plugin"):
        artifact = plugin.findtext(NS+"artifactId")
        for execution in plugin.findall(f"{NS}executions/{NS}execution"):
            validate_execution(plugin, execution)
        if artifact in ("maven-resources-plugin", "maven-jar-plugin"):
            for conf in plugin.iter(NS+"configuration"):
                require(all(conf.find(NS+k) is None for k in ("outputDirectory", "classesDirectory", "resources", "finalName", "classifier")),
                        "不支持插件重定向主资源或归档位置：" + artifact)
    # 只改构建目的地。保留原始父模型及属性，资源过滤仍可解析 project.parent 等 Maven 表达式。
    source = ET.parse(pom)
    project = source.getroot()
    ns = project.tag[:-len("project")]
    original_build = project.find(ns + "build")
    if original_build is None:
        original_build = ET.SubElement(project, ns + "build")
    for key, value in (("directory", work), ("outputDirectory", work / "classes")):
        element = original_build.find(ns + key)
        if element is None:
            element = ET.SubElement(original_build, ns + key)
        element.text = str(value)
    for directory in project.findall(f"{ns}profiles/{ns}profile/{ns}build/{ns}directory"):
        directory.text = str(work)
    with tempfile.NamedTemporaryFile(prefix=".sql-export-", suffix=".xml", dir=pom.parent) as temp:
        source.write(temp, encoding="utf-8", xml_declaration=True)
        temp.flush()
        maven(Path(temp.name), ["resources:resources@default-resources", "jar:jar@default-jar"])
    jars = list(work.glob("*.jar"))
    require(len(jars) == 1, "应用未产生唯一的本次资源 JAR，请检查标准 JAR 配置")
    return jars[0]


def validate_execution(plugin, execution):
    """只允许可独立重现的主资源装配，拒绝可能在正常打包时另行生成或改写资源的执行。"""
    group = plugin.findtext(NS+"groupId", "org.apache.maven.plugins")
    artifact = plugin.findtext(NS+"artifactId")
    name = execution.findtext(NS+"id")
    phase = execution.findtext(NS+"phase")
    goals = [goal.text for goal in execution.findall(f"{NS}goals/{NS}goal")]
    standard = {
        ("maven-resources-plugin", "default-resources"): ("process-resources", ["resources"]),
        ("maven-compiler-plugin", "default-compile"): ("compile", ["compile"]),
        ("maven-jar-plugin", "default-jar"): ("package", ["jar"]),
    }
    if group == "org.apache.maven.plugins" and (artifact, name) in standard:
        require((phase, goals) == standard[artifact, name], "主构建默认绑定已改写：" + name)
        return
    if group == "org.springframework.boot" and artifact == "spring-boot-maven-plugin" and goals == ["repackage"]:
        return
    if phase in {"none", "clean", "pre-clean", "post-clean", "site", "pre-site", "post-site", "site-deploy",
                 "install", "deploy", "verify", "pre-integration-test", "integration-test", "post-integration-test"}:
        return
    if group == "org.apache.maven.plugins" and (artifact, name, tuple(goals)) in {
        ("maven-resources-plugin", "default-testResources", ("testResources",)),
        ("maven-compiler-plugin", "default-testCompile", ("testCompile",)),
        ("maven-surefire-plugin", "default-test", ("test",)),
    }:
        return
    raise ValueError(f"无法确认自定义构建执行对主资源的影响：{group}:{artifact} / {name}；请提供标准资源或独立模块 JAR")


def discover(pom, selection, options, work):
    """从原始 POM 解析真实的 runtime 依赖，不读取上次构建的 target。"""
    def maven(project, goals):
        subprocess.run(["mvn", "-B", "-N", *options, "-f", str(project), *goals], cwd=pom.parent, check=True)
    model, listing = work / "model.xml", work / "runtime.txt"
    maven(pom, ["org.apache.maven.plugins:maven-help-plugin:3.5.1:effective-pom", "-Doutput="+str(model)])
    effective = ET.parse(model).getroot()
    # 项目或命令行若另行筛选 list，集合可能看似匹配却漏掉实际依赖。
    filters = ("includeArtifactIds", "excludeArtifactIds", "includeGroupIds", "excludeGroupIds",
               "includeTypes", "excludeTypes", "includeClassifiers", "excludeClassifiers", "excludeScope", "classifier")
    controlled = {*filters, "includeScope", "excludeTransitive", "outputFile", "outputAbsoluteArtifactFilename"}
    build = effective.find(NS + "build")
    for key in (*filters, "excludeTransitive"):
        require(not effective.findtext(f"{NS}properties/{NS}{key}")
                and not any(arg.partition("=")[0] == "-D" + key for arg in options),
                "Maven 属性可能筛掉实际运行依赖：" + key)
    require(build is not None, "需要可独立解析的单模块 Maven 应用 POM")
    plugins = build.findall(f"{NS}plugins/{NS}plugin") + build.findall(f"{NS}pluginManagement/{NS}plugins/{NS}plugin")
    for plugin in plugins:
        if plugin.findtext(NS + "artifactId") != "maven-dependency-plugin":
            continue
        configs = plugin.findall(NS + "configuration")
        for execution in plugin.findall(f"{NS}executions/{NS}execution"):
            if execution.findtext(NS + "id") == "default-cli":
                configs.extend(execution.findall(NS + "configuration"))
        for config in configs:
            require(not any(config.find(NS + key) is not None for key in controlled),
                    "dependency:list 配置覆盖运行依赖筛选或输出参数，无法核对完整 Maven 装配")
    maven(pom, ["org.apache.maven.plugins:maven-dependency-plugin:3.8.1:list",
                "-DincludeScope=runtime",
                "-DoutputAbsoluteArtifactFilename=true", "-DoutputFile="+str(listing)])
    jar = project_resources(effective, pom, work, maven)
    app, sources = artifacts(jar, listing)
    expected = ":".join(effective.findtext(NS+key) for key in ("groupId", "artifactId", "version"))
    require(app == expected, "应用资源 JAR 与 Maven 有效坐标不同：" + app + " / " + expected)
    modules, paths = scan_assembly(sources)
    missing, extra = set(selection)-modules.keys(), modules.keys()-set(selection)
    declared = {module.source for module in modules.values()}
    undeclared = [f"{gav} ({sources[gav]})" for gav, names in paths.items()
                  if gav not in declared and any(is_migration_sql(path) for path in names)]
    if missing or extra or undeclared:
        details = [f"配置选择={selection}；实际发现={sorted(modules)}；缺少={sorted(missing)}；多余={sorted(extra)}",
                   "含迁移 SQL 但缺少描述的制品：" + (", ".join(undeclared) or "无")]
        details.extend(f"{m.name}: {m.source} ({sources[m.source]})" for m in modules.values())
        raise ValueError("\n".join(details) + "\n请核对实际依赖、仓库与配置；若为旧 SNAPSHOT，请安装或获取正确制品。")
    ordered = ordered_modules(selection, modules)
    check_sql_owners(ordered, paths)
    return app, ordered


def deliver(app, modules, directory):
    """在未公开的交付目录复制字节并复读核验。所有客户可见路径均相对于交付根目录。"""
    names = ",".join(m.name for m in modules)
    manifest = ["application="+app, "modules="+names]
    for module in modules:
        manifest += [module.name+".requires="+module.fields["requires"], module.name+".source="+module.source]
    manifest.append("order\tmodule\tversion\tsource\tresource\toutput\tsha256")
    checksums, sequence = [], []
    for index, module in enumerate(modules, 1):
        folder = directory / f"{index:02d}-{module.name}"
        folder.mkdir()
        for resource, data in module.scripts.items():
            name = Path(resource).name
            path = folder / name
            path.write_bytes(data)
            digest = sha(data)
            require(sha(path.read_bytes()) == digest, "导出完整性检查失败：" + name)
            relative = path.relative_to(directory).as_posix()
            sequence.append(f"{len(sequence)+1}. `{relative}`")
            manifest.append("\t".join([str(len(sequence)), module.name, SQL.fullmatch(name)[1], module.source,
                                       resource, relative, digest]))
            checksums.append(f"{digest}  {relative}")
    for file, rows in [("manifest.txt", manifest), ("checksums.sha256", checksums)]:
        (directory / file).write_text("\n".join(rows)+"\n", encoding="utf-8")
    readme = f"""# {app} 数据库 SQL

模块按依赖排序为 {names}。本工具面向项目支持的 MySQL 8.4。DBA 须核对部署版本、目标库、字符集、账户权限和模块自己的版本要求。

## 首次安装

确认目标是符合要求的新库，核对已有表、约束及索引，审核脚本后按以下顺序逐份执行。

""" + "\n".join(sequence) + """

## 校验与升级

在交付根目录运行 `shasum -a 256 -c checksums.sha256`（macOS）或 `sha256sum -c checksums.sha256`（Linux）。
manifest.txt 记录来源与版本。摘要仅检查文件内容一致性，业务正确性、制品真实性与结构兼容性由交付方和 DBA 独立审核。

已有数据库先备份，根据历史交付清单和实际结构选择未执行的增量版本，避免重复执行历史建表 SQL。
确认客户扩展字段、索引、约束与存量数据的兼容性，评估锁表及维护窗口。失败时立即停止后续 SQL，核对结构和已提交数据。MySQL DDL 可能隐式提交。

手工执行只建立 SQL 定义的对象，不会生成 Flyway 历史，后续切换自动升级须单独核验。使用平台 User/Auth Starter 的应用还会核验真实迁移历史；只有业务表的新库不能直接完成其启动检查。请与交付方确认部署路径，勿手填历史或关闭检查。
"""
    (directory / "README.md").write_text(readme, encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description="从实际 Maven 应用导出 SQL。可在 -- 后传递 Maven 设置选项。")
    parser.add_argument("-f", type=Path, default=DEFAULT, help="SQL 导出配置，默认使用脚本旁的 sql-export.properties")
    args = sys.argv[1:]
    split = args.index("--") if "--" in args else len(args)
    config = parser.parse_args(args[:split]).f
    options = maven_options(args[split+1:])
    pom, selection, output = configuration(config)
    environment(pom)
    with tempfile.TemporaryDirectory(prefix="sql-resources-") as build:
        app, modules = discover(pom, selection, options, Path(build).resolve())
    with tempfile.TemporaryDirectory(prefix=".sql-delivery-", dir=output.parent) as stage:
        candidate = Path(stage) / "delivery"
        candidate.mkdir(mode=0o700)
        deliver(app, modules, candidate)
        # 独占预留目的名称，再原子替换自己的空目录。已有目录或并行发布均不可覆盖。
        output.mkdir(mode=0o700)
        try:
            candidate.rename(output)
        except OSError:
            output.rmdir()
            raise
    print("SQL 交付目录：" + str(output))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, KeyError, ET.ParseError, BadZipFile, subprocess.CalledProcessError) as error:
        sys.exit("SQL 导出失败：" + str(error))
