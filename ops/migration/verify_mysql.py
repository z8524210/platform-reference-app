#!/usr/bin/env python3
"""启动独享的临时 MySQL 8.4.13，使用部署制品及真实权限逐项验收。需要 Docker、JDK 和已打包的作业。"""
import os
from pathlib import Path
import secrets
import subprocess
import time
import zipfile

ROOT = Path(__file__).resolve().parent
JOB = ROOT / "target/reference-migration-0.1.0-SNAPSHOT.jar"
IMAGE = "mysql:8.4.13"
MAIN = "com.platform.reference.migration.MigrationJob"


def command(args, *, env=None, data=None):
    """捕获输出用于断言；凭据仅通过子进程环境和标准输入传入。"""
    return subprocess.run(args, env=env, input=data, capture_output=True, text=True, check=False)


def expect(result, description, *, success=True, contains=None):
    """失败仅显示可公开的检查名称和退出码，避免泄露原始 SQL 与连接设置。"""
    if (result.returncode == 0) != success or (contains and contains not in result.stdout + result.stderr):
        detail = next((line for line in result.stderr.splitlines() if line.startswith("迁移失败（")), "")
        raise RuntimeError(f"{description}，实际退出码 {result.returncode} {detail}")
    return result.stdout.strip()


class Fixture:
    """所有调用操作本次创建的单个容器；没有连接外部目标或复用既有容器的参数。"""

    def __init__(self, classpath):
        self.name = "reference-t02-" + secrets.token_hex(8)
        self.container_id = None
        self.passwords = {role: secrets.token_hex(24) for role in ("root", "migrator", "runtime")}
        self.classpath = str(JOB) + os.pathsep + classpath

    def start(self):
        """仅将宿主回环地址的随机端口映射到内存数据卷；新库不承载持久数据。"""
        self.container_id = expect(command(["docker", "run", "--rm", "-d", "--name", self.name, "--tmpfs", "/var/lib/mysql",
                        "-p", "127.0.0.1::3306", "-e", "MYSQL_ROOT_PASSWORD", IMAGE],
                       env={**os.environ, "MYSQL_ROOT_PASSWORD": self.passwords["root"]}), "创建独享容器")
        endpoint = expect(command(["docker", "port", self.container_id, "3306/tcp"]), "读取随机端口")
        self.port = int(endpoint.rsplit(":", 1)[1])
        for _ in range(120):
            result = self.sql("SELECT VERSION()")
            if result.returncode == 0:
                expect(result, "验证数据库版本", contains="8.4.13")
                return
            time.sleep(1)
        raise RuntimeError("MySQL 8.4.13 启动超时")

    def sql(self, statement, schema=None, role="root"):
        """用容器内客户端实测账号授权，不在命令行及输出中展开口令。"""
        args = ["docker", "exec", "-i", "-e", "MYSQL_PWD", self.container_id, "mysql",
                "--protocol=TCP", "-h127.0.0.1", "-u" + role, "-Ns", "--default-character-set=utf8mb4"]
        if schema:
            args.append(schema)
        return command(args, env={**os.environ, "MYSQL_PWD": self.passwords[role]}, data=statement)

    def url(self, schema):
        """测试的明文连接仅用于回环接口；部署方使用自己的 JDBC TLS 配置。"""
        return f"jdbc:mysql://127.0.0.1:{self.port}/{schema}?sslMode=DISABLED&allowPublicKeyRetrieval=true"

    def job(self, schema, *args, fixture=False, main=MAIN):
        """生产验证只使用作业 JAR 和依赖。仅显式测试 L3 历史时附加测试资源。"""
        cp = self.classpath
        if fixture:
            cp = str(ROOT / "target/test-classes") + os.pathsep + cp
        java = str(Path(os.environ["JAVA_HOME"]) / "bin/java") if "JAVA_HOME" in os.environ else "java"
        return command([java, "-cp", cp, main, *args], env={
            **os.environ, "MIGRATION_URL": self.url(schema), "MIGRATION_SCHEMA": schema,
            "MIGRATION_USERNAME": "migrator", "MIGRATION_PASSWORD": self.passwords["migrator"]})

    def scalar(self, schema, sql, expected, name, role="root"):
        """检查查询的完整标准输出，避免仅凭 SQL 退出码判定状态正确。"""
        actual = expect(self.sql(sql, schema, role), name)
        if actual != expected:
            raise RuntimeError(name + "，数据库终态不符")

    def prepare(self):
        """仅在全新容器的预先列举的测试库授权；业务账号在建表后单独授权。"""
        statements = [f"CREATE USER '{role}'@'%' IDENTIFIED BY '{self.passwords[role]}'"
                      for role in ("migrator", "runtime")]
        for schema in ("t02empty", "t02shared", "t02view", "t02table", "t02history", "t02constraint", "t02checksum", "t02partial",
                       "t02_explicit"):
            grant_name = schema.replace("_", "\\_")
            statements.extend([f"CREATE DATABASE {schema}", f"GRANT SELECT ON `{grant_name}`.* TO 'migrator'@'%'"])
            # Flyway 读取历史时使用锁定读，因此两个专属历史表需要 UPDATE。
            for table in ("flyway_user_history", "flyway_reference_history"):
                statements.append(f"GRANT CREATE, INSERT, UPDATE, INDEX ON {schema}.{table} TO 'migrator'@'%'")
            for table in ("user_account", "user_credential", "user_bootstrap"):
                statements.append(f"GRANT CREATE, ALTER, INSERT, REFERENCES ON {schema}.{table} TO 'migrator'@'%'")
        expect(self.sql(";\n".join(statements)), "建立隔离库与迁移账号")

    def runtime(self):
        """T02 后端只需只读数据库连接；只授权一张历史表，不预授后续业务权限。"""
        schema = "t02empty"
        expect(self.sql("GRANT SELECT ON t02empty.flyway_user_history TO 'runtime'@'%'"), "授权业务运行账号")
        self.scalar(schema, "SELECT CURRENT_USER()", "runtime@%", "确认实际连接身份", "runtime")
        self.scalar(schema, "SELECT COUNT(*) FROM flyway_user_history WHERE success=1", "2", "业务账号只读历史", "runtime")
        for sql in ("CREATE TABLE ddl_probe (id INT)", "ALTER TABLE user_account ADD COLUMN ddl_probe INT",
                    "DROP TABLE user_credential", "UPDATE flyway_user_history SET success=0 WHERE 1=0",
                    "SELECT 1 FROM user_account", "UPDATE user_bootstrap SET closed_at=NULL WHERE 1=0"):
            expect(self.sql(sql, schema, "runtime"), "运行账号越权操作被拒", success=False, contains="1142")

    def verify(self):
        """检查空库、共库、冲突前后数据和历史、独立 L3 资源、校验和及分权。"""
        history = ("SELECT GROUP_CONCAT(CONCAT(version, ':', type, ':', success) ORDER BY installed_rank) "
                   "FROM flyway_user_history")
        ok_history = "1:SQL:1,2:SQL:1"
        expect(self.job("t02empty", "user", "migrate"), "空库安装", contains="执行脚本数=2")
        self.scalar("t02empty", history, ok_history, "空库 SQL 历史")
        expect(self.job("t02empty", "user", "migrate"), "空库重复执行", contains="执行脚本数=0")
        expect(self.job("t02empty", "user", "validate"), "独立历史校验")
        expect(self.job("t02empty", "reference", "migrate"), "正式 L3 空迁移", contains="未创建历史")
        self.scalar("t02empty", "SHOW TABLES", "flyway_user_history\nuser_account\nuser_bootstrap\nuser_credential",
                    "实际业务和历史清单")
        self.scalar("t02empty", "SELECT COUNT(*) FROM information_schema.columns WHERE table_schema=DATABASE() "
                    "AND table_name IN ('user_account','user_credential','user_bootstrap') AND column_comment<>''",
                    "22", "V2 的 22 个列注释")
        self.runtime()
        print("PASS 空库 V1/V2、重复执行、独立 validate、L3 无业务表、运行账号只读历史且拒绝 DDL/业务访问", flush=True)

        expect(self.sql("CREATE TABLE customer_note(id INT PRIMARY KEY, content VARCHAR(32)); "
                        "INSERT INTO customer_note VALUES (11, 'preserve')", "t02shared"), "准备既有客户数据")
        expect(self.job("t02shared", "user", "migrate"), "共库未经审批拒绝", success=False, contains="需要审核")
        expect(self.job("t02shared", "user", "baseline-0", "T02-USER"),
               "共库审批后显式基线", contains="执行脚本数=2")
        expect(self.job("t02shared", "user", "migrate"), "共库幂等", contains="执行脚本数=0")
        expect(self.job("t02shared", "user", "validate"), "共库校验")
        self.scalar("t02shared", history, "0:BASELINE:1," + ok_history, "共库历史")
        self.scalar("t02shared", "SELECT GROUP_CONCAT(checksum ORDER BY version) FROM flyway_user_history WHERE type='SQL'",
                    expect(self.sql("SELECT GROUP_CONCAT(checksum ORDER BY version) FROM flyway_user_history", "t02empty"),
                           "空库原始校验和"), "共库与空库原始校验和一致")
        expect(self.job("t02shared", "reference", "baseline-0", "T02-L3", fixture=True),
               "测试资源共库独立历史", contains="执行脚本数=1")
        expect(self.job("t02shared", "reference", "validate", fixture=True), "测试资源独立校验")
        expect(self.job("t02shared", "reference", "migrate", fixture=True), "测试资源幂等", contains="执行脚本数=0")
        expect(self.job("t02shared", "reference", "migrate"), "正式制品不接管测试资源的历史",
               success=False, contains="无 L3 迁移资源")
        self.scalar("t02shared", history, "0:BASELINE:1," + ok_history, "User 历史完整")
        self.scalar("t02shared", history.replace("flyway_user_history", "flyway_reference_history"),
                    "0:BASELINE:1,1:SQL:1", "L3 历史独立")
        self.scalar("t02shared", "SELECT id,content FROM customer_note", "11\tpreserve", "既有客户数据完整")
        print("PASS 共库审批 baseline 0、客户记录与原始校验和完整、L3 测试历史独立", flush=True)

        for schema, definition, reason in (
                ("t02view", "CREATE VIEW user_account AS SELECT 42 AS id", "命名冲突"),
                ("t02table", "CREATE TABLE user_credential AS SELECT 42 AS id", "命名冲突"),
                ("t02history", "CREATE VIEW flyway_user_history AS SELECT 42 AS id", "历史表名称"),
                ("t02constraint", "CREATE TABLE customer_rule (id INT, CONSTRAINT ck_user_account_version CHECK(id>0))",
                 "约束名称")):
            expect(self.sql(definition, schema), "准备异主命名冲突")
            before = expect(self.sql("SHOW TABLES", schema), "保存既有对象列表")
            expect(self.job(schema, "user", "baseline-0", "T02-CONFLICT"), "命名冲突拒绝", success=False, contains=reason)
            self.scalar(schema, "SHOW TABLES", before, "拒绝后无新增对象及历史")
            if schema != "t02constraint":
                self.scalar(schema, "SELECT id FROM " + before, "42", "保留原有冲突对象和行")
        print("PASS 同名业务表、业务视图、历史视图及异主约束均在写历史前失败", flush=True)

        expect(self.job("t02checksum", "user", "migrate"), "创建一次性历史负例")
        expect(self.sql("UPDATE flyway_user_history SET checksum=17 WHERE version='1'", "t02checksum"), "注入伪造校验和")
        expect(self.job("t02checksum", "user", "validate"), "错误校验和被拒绝", success=False)
        expect(self.job("t02checksum", "user", "migrate"), "重复迁移拒绝坏历史", success=False)
        self.scalar("t02checksum", "SELECT checksum FROM flyway_user_history WHERE version='1'", "17", "没有自动修复历史")
        print("PASS 篡改校验和阻断 validate/migrate，失败历史保留", flush=True)
        expect(self.job("t02partial", fixture=True, main="com.platform.reference.migration.PreviousUserVersion"),
               "使用原始制品构造完整 V1")
        self.scalar("t02partial", history, "1:SQL:1", "旧版本历史")
        expect(self.job("t02partial", "user", "migrate"), "旧版本升级须另行审核", success=False, contains="存量升级")
        self.scalar("t02partial", history, "1:SQL:1", "拒绝后仍是 V1")
        self.scalar("t02partial", "SELECT COUNT(*) FROM information_schema.columns WHERE table_schema=DATABASE() "
                    "AND table_name='user_account' AND column_comment<>''", "0", "没有提前执行 V2")
        expect(self.sql("UPDATE flyway_user_history SET success=0 WHERE version='1'", "t02partial"), "注入失败历史")
        expect(self.job("t02partial", "user", "migrate"), "失败历史须人工恢复", success=False, contains="失败的 User 历史")
        self.scalar("t02partial", history, "1:SQL:0", "失败记录保留")
        print("PASS 真实旧 V1 安全停机、失败历史不自动恢复", flush=True)
        expect(self.job("t02_explicit", "user", "migrate"), "转义授权的下划线库可迁移", contains="执行脚本数=2")
        self.scalar("t02_explicit", history, ok_history, "下划线库有完整历史")
        # 默认模式下 MySQL 的通配授权实际能访问相似库，仍不能当成部署审批所需的明确授权。
        expect(self.sql("CREATE DATABASE t02xscope; CREATE DATABASE t02_scope; "
                        "GRANT SELECT ON `t02_scope`.* TO 'migrator'@'%'"), "准备通配授权负例")
        expect(self.job("t02xscope", "reference", "migrate"), "不接受匹配到其他库的通配授权",
               success=False, contains="直接 SELECT 授权")
        expect(self.job("t02_scope", "reference", "migrate"), "不接受恰与目标名同形的通配授权",
               success=False, contains="直接 SELECT 授权")
        # 此开关只改变本次容器。开启后同一条 GRANT 成为字面授权，只能批准精确同名库。
        expect(self.sql("SET GLOBAL partial_revokes=ON; "
                        "GRANT CREATE ON t02xscope.connection_probe TO 'migrator'@'%'"), "准备字面库名授权")
        expect(self.job("t02_scope", "reference", "migrate"), "开启 partial_revokes 后字面下划线有效",
               contains="未创建历史")
        expect(self.job("t02xscope", "reference", "migrate"), "相似库只有表级权限时拒绝",
               success=False, contains="直接 SELECT 授权")
        print("PASS 含下划线库名的精确授权、两种 partial_revokes 模式及通配/相似授权拒绝", flush=True)
        print("User V1/V2 校验和", expect(self.sql("SELECT GROUP_CONCAT(checksum ORDER BY version) "
                                              "FROM flyway_user_history", "t02empty"), "读取实际校验和"), flush=True)


def main():
    with zipfile.ZipFile(JOB) as jar:
        if any(name.endswith(".sql") for name in jar.namelist()):
            raise RuntimeError("T02 正式作业不应携带 SQL，User SQL 来自原始制品")
    cp = (ROOT / "target/runtime-classpath.txt").read_text().strip()
    fixture = Fixture(cp)
    try:
        fixture.start()
        fixture.prepare()
        fixture.verify()
    finally:
        if fixture.container_id:
            # 只停止本进程独占创建的容器，内存卷随容器销毁。
            expect(command(["docker", "stop", fixture.container_id]), "停止本次临时内存实例")


if __name__ == "__main__":
    main()
