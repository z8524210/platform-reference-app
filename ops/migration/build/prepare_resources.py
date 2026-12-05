"""在 Shade 合并前，逐个核查 Maven 实际输入并保存原始 SQL 与第三方声明。"""

import hashlib
import re
import sys
from pathlib import Path, PurePosixPath
from xml.etree import ElementTree
from zipfile import ZIP_DEFLATED, ZipFile


def properties(text):
    """清单采用 UTF-8 的单行 key=value 子集，拒绝重复项和隐式覆盖。"""
    values = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith(("#", "!")):
            continue
        key, sep, value = line.partition("=")
        if not sep or not re.fullmatch(r"[\w.-]+", key) or key in values or "\\" in line:
            raise ValueError("清单属性重复或格式错误")
        values[key] = value.strip()
    return values


def read_plan(plan, own_gav, platform_version):
    """只使用受版本控制的清单，固定来源、顺序和批准字节。"""
    if plan["app.version"] != own_gav.split(":")[2] or plan["platform.version"] != platform_version:
        raise ValueError("清单应用或平台版本与本次构建不符")
    locations, expected, seen = {}, {}, set()
    for module in filter(None, plan["modules"].split(",")):
        if not re.fullmatch(r"[a-z][a-z0-9_-]*", module) or module in seen:
            raise ValueError("清单模块名称无效或重复")
        prefix = module + "."
        location = plan[prefix + "location"]
        if not re.fullmatch(r"db(?:/[a-zA-Z0-9_-]+)+", location):
            raise ValueError("资源目录必须是 db 下的稳定相对路径")
        if any(location == p or location.startswith(p + "/") or p.startswith(location + "/") for p in locations):
            raise ValueError("模块迁移目录重叠")
        if not set(filter(None, plan[prefix + "requires"].split(","))) <= seen:
            raise ValueError("模块前置依赖尚未登记")
        seen.add(module)
        gav = plan[prefix + "source"]
        if not re.fullmatch(r"[\w.-]+:[\w.-]+:[\w.-]+", gav):
            raise ValueError("来源必须是 Maven G:A:V")
        locations[location] = gav
        for approval in plan[prefix + "approved"].split(","):
            name, sep, digest = approval.partition("@")
            if not sep or not re.fullmatch(r"V[0-9]+(?:[._][0-9]+)*__[\w.-]+\.sql", name, re.ASCII):
                raise ValueError("审核条目的版本化 SQL 文件名无效")
            path = location + "/" + name
            if path in expected or not re.fullmatch(r"[a-f0-9]{64}", digest):
                raise ValueError("重复审核条目或 SHA-256 无效")
            expected[path] = digest
    return locations, expected


def artifacts(work, own_gav):
    """以 Maven 解析清单绑定坐标与绝对路径；不按文件名猜测制品身份。"""
    files = {own_gav: work / "migration.jar"}
    for line in (work / "resolved.txt").read_text().splitlines():
        line = line.strip().split(" -- module ", 1)[0]
        if not line or line == "The following files have been resolved:":
            continue
        fields = line.split(":", 5)
        if len(fields) != 6 or fields[2] != "jar" or fields[4] not in ("runtime", "compile"):
            raise ValueError("发现不支持的依赖类型或分类：" + fields[0])
        group, artifact, _, version, _, filename = fields
        gav = ":".join((group, artifact, version))
        if gav in files or not Path(filename).is_absolute():
            raise ValueError("Maven 来源重复或路径不明确：" + gav)
        files[gav] = Path(filename)
    return files


def preserve_inputs(files, locations, expected, reviewed):
    """同路径即使字节相同也拒绝；只把审核通过的原始条目写入资源包。"""
    found = set()
    source_digests = []
    for gav, filename in files.items():
        source_digests.append(hashlib.sha256(filename.read_bytes()).hexdigest() + "  " + gav)
        group, artifact, version = gav.split(":")
        with ZipFile(filename) as source:
            if gav in locations.values():
                metadata = f"META-INF/maven/{group}/{artifact}/pom.properties"
                if source.namelist().count(metadata) != 1:
                    raise ValueError("SQL 来源缺少唯一的原始 Maven 坐标：" + gav)
                coords = properties(source.read(metadata).decode("ISO-8859-1"))
                if [coords.get(k) for k in ("groupId", "artifactId", "version")] != [group, artifact, version]:
                    raise ValueError("原始制品内坐标与解析来源不符：" + gav)
            for item in source.infolist():
                if item.is_dir():
                    continue
                path = item.filename
                if "\\" in path or path.startswith("/") or any(p in ("", ".", "..") for p in path.split("/")):
                    raise ValueError("制品内资源路径异常：" + gav)
                if path == "migration-plan.properties" or path.startswith("META-INF/migration/"):
                    raise ValueError("构建专用清单或来源记录发生冲突：" + gav)
                basename = PurePosixPath(path).name
                # 包括 Jackson 内嵌组件的独立声明与 MySQL 自带的许可手册。
                has_notice = not path.endswith(".class") and re.search("licen[cs]e|copying|copyright|notice", basename, re.I)
                if has_notice or path == "META-INF/MANIFEST.MF":
                    reviewed.writestr(f"META-INF/migration/licenses/{gav.replace(':', '/')}/{path}", source.read(item))
                location = next((p for p in locations if path.startswith(p + "/")), None)
                if location is None:
                    continue
                if gav != locations[location] or path in found:
                    raise ValueError("SQL 来源冲突或资源重复：" + path + "，制品 " + gav)
                data = source.read(item)
                if path not in expected or hashlib.sha256(data).hexdigest() != expected[path]:
                    raise ValueError("发现未经审核或内容改变的迁移资源：" + path)
                reviewed.writestr(path, data)
                found.add(path)
    missing = sorted(set(expected) - found)
    if missing:
        raise ValueError("已批准 SQL 源制品或资源缺失：" + ", ".join(missing))
    reviewed.writestr("META-INF/migration/artifacts.sha256", "\n".join(source_digests) + "\n")


def main():
    """应用 JAR、依赖 JAR 和清单必须来自这次构建。开发临时目录不会进入交付物。"""
    plan_file, work = sys.argv[1:]
    work = Path(work)
    with ZipFile(work / "migration.jar") as app:
        pom_file, = (name for name in app.namelist() if name.startswith("META-INF/maven/") and name.endswith("/pom.xml"))
        pom = ElementTree.fromstring(app.read(pom_file))
        own_gav = ":".join(pom.findtext("{*}" + key) for key in ("groupId", "artifactId", "version"))
        platform_version = pom.findtext("{*}properties/{*}platform.version")
    plan_bytes = Path(plan_file).read_bytes()
    locations, expected = read_plan(properties(plan_bytes.decode("utf-8")), own_gav, platform_version)
    with ZipFile(work / "reviewed-resources.jar", "w", ZIP_DEFLATED) as result:
        preserve_inputs(artifacts(work, own_gav), locations, expected, result)
        result.writestr("migration-plan.properties", plan_bytes)
    (work / "executable").mkdir(exist_ok=True)


if __name__ == "__main__":
    main()
