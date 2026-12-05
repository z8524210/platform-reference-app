"""模块描述的确定性解析。字段限定于数据、所有权及既有迁移语义。"""
import hashlib
import re
from dataclasses import dataclass
from pathlib import PurePosixPath

DESCRIPTOR = "META-INF/platform/migration.properties"
ID = r"[a-z][a-z0-9_-]*"
DB_NAME = r"[a-z][a-z0-9_]{0,63}"
VERSION = r"[1-9][0-9]*(?:\.[0-9]+)*|0(?:\.[0-9]+)+"
SQL = re.compile(r"V([0-9]+(?:[._][0-9]+)*)__[a-zA-Z0-9][a-zA-Z0-9_-]*\.sql")
DIGEST = r"[a-f0-9]{64}"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def properties(text):
    """只接受 UTF-8 单行属性，防止 Java Properties 的转义、续行或重复值改变契约含义。"""
    result = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith(("#", "!")):
            continue
        key, sep, value = line.partition("=")
        require(sep and re.fullmatch(r"[a-zA-Z0-9_.-]+", key) and key not in result and "\\" not in line,
                "属性格式错误或重复：" + key)
        require(value == value.strip() and not any(ch.isspace() for ch in value), "属性值内含空白：" + key)
        result[key] = value
    return result


def csv(value):
    rows = value.split(",") if value else []
    require(all(rows) and len(rows) == len(set(rows)), "列表存在空项或重复项")
    return rows


def version_number(value):
    """与 Flyway 数值段比较一致，例如 V1_0 与 V1 是相同版本。"""
    parts = list(map(int, re.split(r"[._]", value)))
    while parts and parts[-1] == 0:
        parts.pop()
    require(parts, "迁移版本必须大于零")
    return tuple(parts)


def sha(data):
    return hashlib.sha256(data).hexdigest()


@dataclass
class Module:
    """保持原始字节以确保计划审核与最终实际打包使用同一份输入。"""
    name: str
    source: str
    descriptor: bytes
    fields: dict
    scripts: dict

    def plan_lines(self):
        values = {"source": self.source, "descriptorSha256": sha(self.descriptor), **self.fields}
        values["approved"] = ",".join(f"{path.rsplit('/', 1)[-1]}@{sha(data)}" for path, data in self.scripts.items())
        return [f"{self.name}.{key}={value}" for key, value in values.items()]


def read_module(source, jar):
    """从原始 Maven JAR 读取唯一描述、SQL、策略和版本所有权。"""
    raw = jar.read(DESCRIPTOR)
    descriptor = properties(raw.decode("utf-8"))
    name = descriptor.pop("module", "")
    require(re.fullmatch(ID, name), "模块标识无效：" + source)
    fields = {
        "location": "db/platform/" + name,
        "history": "flyway_" + name.replace("-", "_") + "_history",
        "requires": "", "tables": "", "constraints": "", "columns": "", "indexes": "", "upgradeFrom": "",
        "lockPrefix": "platform." + name + ".", "lockWait": "15",
    }
    for key in fields:
        if key in descriptor:
            fields[key] = descriptor.pop(key)
    fields.update(sorted(descriptor.items()))
    location = fields["location"]
    require(re.fullmatch(r"db(?:/[a-z][a-z0-9_-]*)+", location), "资源目录无效：" + location)
    require(re.fullmatch(DB_NAME, fields["history"]), "历史表名无效")
    require(re.fullmatch(r"[a-z][a-z0-9._-]{0,23}", fields["lockPrefix"]), "部署锁前缀无效或过长")
    require(re.fullmatch(r"[1-9][0-9]?", fields["lockWait"]) and int(fields["lockWait"]) <= 60, "锁等待须为 1..60 秒")
    require(all(re.fullmatch(ID, req) for req in csv(fields["requires"])), "依赖模块名称无效")
    versions = {}
    for entry in jar.infolist():
        path = entry.filename
        if path.rstrip("/") == location or not path.startswith(location + "/"):
            continue
        filename = path[len(location) + 1:]
        match = SQL.fullmatch(filename)
        require(not entry.is_dir() and match, "迁移目录出现非正式版本化 SQL 或异常路径：" + path)
        version = version_number(match[1])
        require(version not in versions, "同一模块重复 Flyway 版本：" + filename)
        versions[version] = (path, jar.read(entry))
    require(versions, "已登记模块没有 SQL：" + name)
    scripts = dict(versions[v] for v in sorted(versions))
    tables = {}
    local_objects = set()
    for key in ("tables", "constraints", "columns", "indexes"):
        for item in csv(fields[key]):
            obj, sep, since = item.partition("@")
            since = since if sep else "1"
            require(re.fullmatch(VERSION, since) and version_number(since) in versions, "对象起始版本不在计划中：" + item)
            since_number = version_number(since)
            if key == "tables":
                require(re.fullmatch(DB_NAME, obj) and obj not in tables, "表名称无效或重复：" + obj)
                tables[obj] = since_number
                continue
            pattern = f"({DB_NAME})\\.({DB_NAME})" + (":(FK|CHECK)" if key == "constraints" else "")
            match = re.fullmatch(pattern, obj)
            require(match and match[1] in tables and since_number >= tables[match[1]], "对象所有者或版本无效：" + item)
            identity = (key, match[1], match[2])
            require(identity not in local_objects, "数据库对象重复：" + obj)
            local_objects.add(identity)
    upgrades = csv(fields["upgradeFrom"])
    require(len(upgrades) == len({version_number(v) for v in upgrades if re.fullmatch(VERSION, v)}), "升级起点无效或数值版本重复")
    for version in upgrades:
        require(re.fullmatch(VERSION, version) and version_number(version) in versions
                and version_number(version) < max(versions), "升级起点不合法：" + version)
        require(any(since <= version_number(version) for since in tables.values()),
                "升级起点必须有可核验的表结构：" + version)
    schemas = {f"schema.{v}.{table}" for v in upgrades for table, since in tables.items() if version_number(v) >= since}
    require(set(descriptor) == schemas, "未支持的描述属性或获准起点缺少表结构指纹：" + name)
    require(all(re.fullmatch(DIGEST, val) for val in descriptor.values()), "结构摘要无效：" + name)
    return Module(name, source, raw, fields, scripts)


def ordered_modules(selection, modules):
    """应用选择必须与实际装配完全对应；无环依赖以选择顺序打破平局。"""
    require(set(selection) == set(modules), "应用实际装配与选择不同：" + str(sorted(set(selection) ^ set(modules))))
    seen, order = set(), []
    occupied, constraints, locations, locks = set(), set(), [], set()
    while len(order) < len(selection):
        name = next((n for n in selection if n not in seen and set(csv(modules[n].fields["requires"])) <= seen), None)
        require(name, "迁移依赖缺失或存在环")
        module = modules[name]
        fields = module.fields
        for obj in [fields["history"]] + [item.split("@")[0] for item in csv(fields["tables"])]:
            require(obj not in occupied, "表或历史表所有权冲突：" + obj)
            occupied.add(obj)
        for item in csv(fields["constraints"]):
            constraint = item.split(".", 1)[1].split(":")[0]
            require(constraint not in constraints, "数据库约束所有权冲突：" + constraint)
            constraints.add(constraint)
        prefix = fields["lockPrefix"]
        require(prefix not in locks, "模块部署锁冲突：" + prefix)
        locks.add(prefix)
        location = PurePosixPath(fields["location"])
        require(not any(p == location or p in location.parents or location in p.parents for p in locations),
                "模块资源目录重叠：" + str(location))
        locations.append(location)
        seen.add(name)
        order.append(module)
    return order
