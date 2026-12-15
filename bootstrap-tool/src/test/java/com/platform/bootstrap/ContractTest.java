package com.platform.bootstrap;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.attribute.PosixFilePermissions;
import java.sql.SQLException;
import java.util.UUID;
import java.util.concurrent.atomic.AtomicReference;
import java.util.jar.JarEntry;
import java.util.jar.JarOutputStream;
import java.util.jar.Manifest;

import static java.nio.charset.StandardCharsets.UTF_8;
import static org.junit.jupiter.api.Assertions.*;

/** 协议、保密、对象归属和失败保护；真实业务终态由隔离实库入口验证。 */
class ContractTest {
    @TempDir Path folder;

    private Path customer(String version) throws Exception {
        Path jar = folder.resolve("北区 商店.jar");
        var manifest = new Manifest();
        var attributes = manifest.getMainAttributes();
        attributes.putValue("Manifest-Version", "1.0");
        attributes.putValue("Main-Class", CustomerEntry.class.getName());
        if (version != null) attributes.putValue("Platform-Bootstrap-Protocol", version);
        try (var stream = new JarOutputStream(Files.newOutputStream(jar), manifest);
             var source = CustomerEntry.class.getResourceAsStream("CustomerEntry.class")) {
            stream.putNextEntry(new JarEntry(CustomerEntry.class.getName().replace('.', '/') + ".class"));
            source.transferTo(stream);
        }
        return jar;
    }

    @Test
    void onlyVersionedExecutableIsEligible() throws Exception {
        for (String version : new String[]{null, "2"}) {
            Path path = customer(version);
            assertThrows(Problem.class, () -> ApplicationJar.inspect(path.toString()));
        }
        var path = customer("1");
        var app = ApplicationJar.inspect(path.toString());
        var alias = Files.createSymbolicLink(folder.resolve("alias.jar"), path);
        assertThrows(Problem.class, () -> ApplicationJar.inspect(alias.toString()));
        var changedJava = new ApplicationJar(app.path(), app.identity(), app.digest(), app.java(), "0".repeat(64));
        assertThrows(Problem.class, () -> execute(changedJava, "OK"));
        Files.move(path, folder.resolve("previous"));
        customer("1");
        assertThrows(Problem.class, () -> execute(app, "OK"));
        Files.writeString(path, "invalid");
        assertThrows(Problem.class, () -> ApplicationJar.inspect(path.toString()));
    }

    private Outcome execute(ApplicationJar app, String id) {
        var job = new BootstrapJob(app, new Database("3306", "qa", "bootstrap"), new KeyTool("skip", null),
                Approval.local("1", id, "qa.first", " 中文\\ #!:= "));
        return job.execute(UUID.randomUUID().toString().toCharArray(), ("  " + UUID.randomUUID() + "  ").toCharArray(), new char[0]);
    }

    /** 由实际子 JVM 校验父进程的有效时区和启动参数，无需继承 TZ。 */
    @Test
    void childUsesEffectiveZoneOfBootstrapProcess() throws Exception {
        var app = ApplicationJar.inspect(customer("1").toString());
        var expected = java.time.ZoneId.systemDefault().getId();
        var job = new BootstrapJob(app, new Database("3306", "qa", "bootstrap"), new KeyTool("skip", null),
                Approval.local("1", "zone", "qa.first", expected));
        var result = job.execute(UUID.randomUUID().toString().toCharArray(),
                ("  " + UUID.randomUUID() + "  ").toCharArray(), new char[0]);
        assertEquals(0, result.code());
    }

    @Test
    void independentCustomerAndCleanup() throws Exception {
        var app = ApplicationJar.inspect(customer("1").toString());
        assertEquals(0, execute(app, "OK").code());
        assertEquals(5, execute(app, "lost").code());
        var outcome = execute(app, "mixed");
        assertEquals(6, outcome.code());
        Path dir = Path.of(outcome.message().substring(outcome.message().lastIndexOf("/tmp/")));
        assertFalse(Files.exists(dir.resolve(Approval.FILE)));
        Files.delete(dir.resolve("other"));
        Files.delete(dir);
    }

    /** 真实子 JVM 保留两路独立上限。关闭失败、超限及清理失败分别按原有终态裁决。 */
    @Test
    void diagnosticsNeverReplaceReceiptOrCleanupRules() throws Exception {
        var app = ApplicationJar.inspect(customer("1").toString());
        assertEquals(0, execute(app, "limit").code());
        assertEquals(0, execute(app, "extraStage").code());
        for (var id : new String[]{"overOut", "overErr", "closeFailure"}) {
            var result = execute(app, id);
            assertEquals(Outcome.UNKNOWN, result);
            assertFalse(result.retryPassword());
        }
        var denied = execute(app, "invalidStage");
        assertEquals(4, denied.code());
        assertTrue(denied.retryPassword());
        var uncleared = execute(app, "deniedMixed");
        assertEquals(5, uncleared.code());
        assertFalse(uncleared.retryPassword());
        Path dir = Path.of(uncleared.message().substring(uncleared.message().lastIndexOf("/tmp/")));
        assertFalse(Files.exists(dir.resolve(Approval.FILE)));
        Files.delete(dir.resolve("other"));
        Files.delete(dir);
    }

    /** 只翻译已知单行标记，不接受拼接、重复、冲突或额外字段。 */
    @Test
    void translatesOnlyOneExactStage() {
        String stage = "REFERENCE_BOOTSTRAP_STAGE=";
        String unknown = BootstrapJob.stageHint("");
        assertTrue(BootstrapJob.stageHint(stage + "START\n").contains("初始化"));
        assertTrue(BootstrapJob.stageHint("other\n" + stage + "CLOSE\n").contains("关闭"));
        for (String input : new String[]{"private-marker", "prefix" + stage + "INPUT", stage + "USER private-marker",
                stage + "INPUT\n" + stage + "INPUT", stage + "START\n" + stage + "CLOSE"}) {
            assertEquals(unknown, BootstrapJob.stageHint(input));
        }
    }

    /** 只识别本轮内嵌 init 的完整提交声明，不以输出片段、其他操作或采集失败推断已提交。 */
    @Test
    void keepsPublishedKeyManifestAdviceWithoutEchoingChildOutput() {
        var init = new KeyTool("init", folder);
        var check = new KeyTool("check", folder);
        String marker = "清单已提交，后续步骤失败。先 check 核实状态，不得盲目重试或恢复旧信任。\n";
        var published = new ChildProcess(1, "", "private-marker\n" + marker);
        var failure = assertThrows(Problem.class, () -> init.checkExit(published));
        assertTrue(failure.getMessage().contains("清单已提交"));
        assertFalse(failure.getMessage().contains("private-marker"));
        assertFalse(assertThrows(Problem.class, () -> check.checkExit(published)).getMessage().contains("已提交"));
        var partial = new ChildProcess(1, "", "prefix" + marker);
        assertFalse(assertThrows(Problem.class, () -> init.checkExit(partial)).getMessage().contains("已提交"));
        assertFalse(assertThrows(Problem.class, () -> init.checkExit(null)).getMessage().contains("已提交"));
    }

    /** 诊断接收方本身失败也不得阻止回收或将超时解释为可重试。 */
    @Test
    void childTimeoutIsUnknownAndReaped() throws Exception {
        var app = ApplicationJar.inspect(customer("1").toString());
        try (var approval = new PrivateFile("bj-test-", Approval.FILE)) {
            approval.write(Approval.local("1", "slow", "qa", "测试").encode());
            var builder = new ProcessBuilder(app.java().toString(), "-jar", app.path().toString(), "--bootstrap-admin");
            builder.environment().clear();
            var env = builder.environment();
            env.put("REFERENCE_DEPLOYMENT_DIR", approval.directory.toString());
            env.put("SPRING_PROFILES_ACTIVE", "local");
            env.put("SPRING_SQL_INIT_MODE", "never");
            env.put("SPRING_CONFIG_LOCATION", "classpath:/");
            String secret = UUID.randomUUID().toString();
            for (String prefix : new String[]{"SPRING_DATASOURCE_", "SPRING_DATASOURCE_HIKARI_"}) {
                env.put(prefix + "USERNAME", "bootstrap");
                env.put(prefix + "PASSWORD", secret);
                env.put(prefix + (prefix.contains("HIKARI") ? "JDBCURL" : "URL"), "sslMode=REQUIRED");
            }
            var observed = new AtomicReference<ChildProcess.Failure>();
            var result = ChildProcess.run(builder, ("  " + UUID.randomUUID() + "  \n").getBytes(UTF_8), 1,
                    failure -> {
                        observed.set(failure);
                        throw new IllegalStateException();
                    });
            assertEquals(ChildProcess.Failure.TIMEOUT, observed.get());
            assertNull(result);
            assertEquals(5, Outcome.classify(result, "slow").code());
        }
    }

    @Test
    void onlyExactPrecommitFailurePermitsRetry() {
        String receipt = "首次账户已创建 userId=8 approvalId=OK\n";
        String denial = "引导失败：请输入新密码\n错误码：USER_PASSWORD_REQUIRED\n";
        assertTrue(Outcome.classify(new ChildProcess(1, "", denial), "OK").retryPassword());
        var storage = Outcome.classify(new ChildProcess(1, "", "引导失败：用户服务暂时不可用\n错误码：USER_STORAGE_FAILURE\n"), "OK");
        assertEquals(5, storage.code());
        assertFalse(storage.retryPassword());
        for (var result : new ChildProcess[]{new ChildProcess(0, "", ""), new ChildProcess(1, receipt, denial),
                new ChildProcess(0, receipt + receipt, ""), new ChildProcess(1, "", "noise\n" + denial),
                new ChildProcess(-15, "", denial), new ChildProcess(1, "", denial.replace("REQUIRED","FAILURE")),
                new ChildProcess(0, receipt.replace("OK", "NO"), "")}) {
            assertEquals(Outcome.UNKNOWN, Outcome.classify(result, "OK"));
        }
    }

    @Test
    void approvalRoundTripAndRevalidation() throws Exception {
        var local = Approval.local("1", "A.42", "qa.first", " 张=三 : #!\\x ");
        var app = ApplicationJar.inspect(customer("1").toString());
        try (var input = new PrivateFile("bj-test-", Approval.FILE)) {
            input.write(local.encode());
            var original = Approval.external(input.directory);
            assertEquals(local.nickname(), original.nickname());
            var job = new BootstrapJob(app, new Database("3306","qa","bootstrap"), new KeyTool("skip", null), original);
            Files.setPosixFilePermissions(input.file, PosixFilePermissions.fromString("rw-------"));
            assertThrows(Problem.class, () -> Approval.external(input.directory));
            Files.writeString(input.file, new String(local.encode(), UTF_8).replace("张", "李"));
            Files.setPosixFilePermissions(input.file, PosixFilePermissions.fromString("r--------"));
            assertThrows(Problem.class, () -> job.execute(new char[0], new char[0], new char[0]));
            assertTrue(Files.exists(input.file));
        }
        for (String bad : new String[]{"\nactorId=2", "\0", "\r", "文".repeat(1500), "\u202e"}) {
            assertThrows(Problem.class, () -> Approval.local("1", "A", "user", bad));
        }
    }

    @Test
    void ambiguousAndLinkedApprovalRejected() throws IOException {
        Files.setPosixFilePermissions(folder, PosixFilePermissions.fromString("rwx------"));
        var path = folder.resolve(Approval.FILE);
        var prefix = "actorId=1\napprovalId=A\nusername=qa\nnickname=";
        for (String suffix : new String[]{"\\u000A", " first", "a\nactorId=2", "\\", "x".repeat(4096)}) {
            Files.writeString(path, prefix + suffix);
            Files.setPosixFilePermissions(path, PosixFilePermissions.fromString("r--------"));
            assertThrows(Problem.class, () -> Approval.external(folder));
            Files.delete(path);
        }
        Files.createSymbolicLink(path, folder.resolve("other"));
        assertThrows(Problem.class, () -> Approval.external(folder));
    }

    @Test
    void twoLineProtocolAndBoundaries() throws Exception {
        try (var pair = Secrets.read(new ByteArrayInputStream(("测\n" + "a".repeat(4096) + "\n").getBytes(UTF_8)), false)) {
            assertEquals(4096, pair.account.length);
        }
        for (String raw : new String[]{"one\n", "one\ntwo", "one\n\0two\n", "one\ntwo\nthree\n",
                "one\r\ntwo\n", "文".repeat(1366) + "\ntwo\n"}) {
            assertThrows(Problem.class, () -> Secrets.read(new ByteArrayInputStream(raw.getBytes(UTF_8)), false));
        }
        assertThrows(IOException.class, () -> Secrets.read(new ByteArrayInputStream(new byte[]{-1,10,10}), false));
    }

    @Test
    void databaseLimitsAndClassification() {
        for (String user : new String[]{"root", "DBA", "runtime", "reference_runtime", "a?"})
            assertThrows(Problem.class, () -> new Database("3306", "qa", user));
        assertThrows(Problem.class, () -> new Database("3306", "qa?x=y", "test"));
        assertThrows(Problem.class, () -> new Database("65536", "qa", "test"));
        assertEquals("DB_QUERY_FAILED", Database.diagnose(new SQLException(), true).code);
        assertEquals("DB_CHECK_FAILED", Database.diagnose(new SQLException(), false).code);
        assertThrows(Problem.class, () -> BootstrapCli.parse(new String[]{"--confirm", "--confirm"}));
    }

    /** DNS 即使含 localhost 或 IP 前缀，也不能使用本机专享的 REQUIRED。 */
    @Test
    void profileAndAddressAreSingleValidatedComponents() {
        for (String invalid : new String[]{"", " prod", "a,b", "a|b", "!qa", "prod\n", "a/b", "p=x", "${x}", ".."}) {
            assertThrows(Problem.class, () -> Database.validProfile(invalid));
        }
        for (String invalid : new String[]{"", "127.1", "1.2.3.256", "01.0.0.1", "localhost:3306", "a,b",
                "a/b", "a?x=y", "a%3Fb", "jdbc:mysql://host", "a#b", "a&b", "x@y", "::1", "a..b",
                "a ".repeat(2), "-x", "x-", "a".repeat(64) + ".test"}) {
            assertThrows(Problem.class, () -> Database.validHost(invalid));
        }
        for (String host : new String[]{"localhost", "localhost.example", "127.0.0.2", "172.18.0.3", "db", "abc-2.dc"}) {
            var plan = Database.plan("customer-a", host, "65535", "test", "bootstrap", null);
            assertTrue(plan.url().startsWith("jdbc:mysql://" + host + ":65535/test?sslMode=VERIFY_IDENTITY&"));
        }
        assertThrows(Problem.class, () -> Database.plan("dev", Database.LOCAL, "3306", "qa", "test", "/tmp/test"));
    }

    /** 添加 JKS 后必须精确多一行，退出清除副本，不接受无信任库模式的行数。 */
    @Test
    void storePasswordHasItsOwnBoundedLine() throws Exception {
        var secret = UUID.randomUUID().toString();
        for (boolean probe : new boolean[]{true, false}) {
            String lines = UUID.randomUUID() + "\n" + secret + "\n" + (probe ? "" : UUID.randomUUID() + "\n");
            char[] copy;
            try (var input = Secrets.read(new ByteArrayInputStream(lines.getBytes(UTF_8)), probe, true)) {
                copy = input.store;
                assertTrue(java.util.Arrays.equals(secret.toCharArray(), copy));
                assertEquals(probe, input.account.length == 0);
            }
            assertTrue(java.util.Arrays.equals(new char[copy.length], copy));
            for (String invalid : new String[]{lines + "\n", lines.replace(secret + "\n", ""), lines.replace(secret, "a".repeat(4097))}) {
                assertThrows(Problem.class, () -> Secrets.read(new ByteArrayInputStream(invalid.getBytes(UTF_8)), probe, true));
            }
        }
    }

    /** 即使同一 inode，内容变化也终止，文件路径不能追加连接属性。 */
    @Test
    void storeChangesAndLinksAreRejected() throws Exception {
        Path file = Files.writeString(folder.resolve("私有 CA&sslMode=DISABLED.jks"), "first");
        Files.setPosixFilePermissions(file, PosixFilePermissions.fromString("rw-------"));
        var trust = TrustStore.inspect(file.toString());
        assertFalse(trust.parameters().contains("&sslMode="));
        var link = Files.createSymbolicLink(folder.resolve("link"), file);
        assertThrows(Problem.class, () -> TrustStore.inspect(link.toString()));
        Files.writeString(file, "other");
        assertThrows(Problem.class, trust::recheck);
        Files.setPosixFilePermissions(file, PosixFilePermissions.fromString("rw-rw-r--"));
        assertThrows(Problem.class, () -> TrustStore.inspect(file.toString()));
    }
}
