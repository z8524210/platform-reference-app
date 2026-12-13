package com.platform.bootstrap;

import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.attribute.PosixFilePermissions;
import java.util.Arrays;
import java.util.Properties;

/** 独立客户夹具。只核验启动协议及隔离，不能创建账户。 */
public class CustomerEntry {
    public static void main(String[] args) throws Exception {
        var env = System.getenv();
        var dir = Path.of(env.get("REFERENCE_DEPLOYMENT_DIR"));
        Path file = dir.resolve("approval.properties");
        var properties = new Properties();
        try (var reader = Files.newBufferedReader(file)) {
            properties.load(reader);
        }
        var input = new String(System.in.readAllBytes(), java.nio.charset.StandardCharsets.UTF_8);
        String db = env.get("SPRING_DATASOURCE_PASSWORD");
        String url = env.get("SPRING_DATASOURCE_URL");
        if (!Arrays.equals(args, new String[]{"--bootstrap-admin"})
                || !PosixFilePermissions.toString(Files.getPosixFilePermissions(dir)).equals("rwx------")
                || !PosixFilePermissions.toString(Files.getPosixFilePermissions(file)).equals("r--------")
                || !input.startsWith("  ") || !input.endsWith("  \n")
                || env.toString().contains(input.strip()) || Files.readString(file).contains(db)
                || Files.readString(file).contains(input.strip())
                || !env.get("SPRING_PROFILES_ACTIVE").equals("local")
                || !env.get("SPRING_SQL_INIT_MODE").equals("never")
                || !env.get("SPRING_CONFIG_LOCATION").equals("classpath:/")
                || !url.contains("sslMode=REQUIRED") || !url.equals(env.get("SPRING_DATASOURCE_HIKARI_JDBCURL"))
                || !db.equals(env.get("SPRING_DATASOURCE_HIKARI_PASSWORD"))
                || !env.get("SPRING_DATASOURCE_USERNAME").equals(env.get("SPRING_DATASOURCE_HIKARI_USERNAME"))
                || env.containsKey("JAVA_TOOL_OPTIONS") || env.containsKey("SPRING_APPLICATION_JSON")
                || env.containsKey("HOME")) throw new IllegalStateException();
        var id = properties.getProperty("approvalId");
        if (id.equals("zone")) {
            String expected = properties.getProperty("nickname");
            var options = java.lang.management.ManagementFactory.getRuntimeMXBean().getInputArguments();
            if (env.containsKey("TZ") || !options.contains("-Duser.timezone=" + expected)
                    || !java.time.ZoneId.systemDefault().getId().equals(expected)) {
                throw new IllegalStateException("开户子进程时区或环境隔离不符");
            }
        }
        if (id.equals("lost")) return;
        if (id.equals("slow")) Thread.sleep(30000);
        if (id.equals("mixed")) Files.createFile(dir.resolve("other"));
        System.out.println("首次账户已创建 userId=8 approvalId=" + id);
    }
}
