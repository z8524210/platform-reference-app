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
        return job.execute(UUID.randomUUID().toString().toCharArray(), ("  " + UUID.randomUUID() + "  ").toCharArray());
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
            var result = ChildProcess.run(builder, ("  " + UUID.randomUUID() + "  \n").getBytes(UTF_8), 1);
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
            assertThrows(Problem.class, () -> job.execute(new char[0], new char[0]));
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
}
