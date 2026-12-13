package com.platform.bootstrap;

import java.io.IOException;
import java.net.URLEncoder;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.attribute.BasicFileAttributes;
import java.security.GeneralSecurityException;
import java.security.KeyStore;
import java.util.Collections;

import static java.nio.charset.StandardCharsets.UTF_8;
import static java.nio.file.LinkOption.NOFOLLOW_LINKS;

/** 远程 TLS 信任来源快照。自备库仅含公开证书，密码由 Secrets 独立持有。 */
record TrustStore(Path path, Object identity, String digest, boolean custom) {
    /** 只认当前 JVM 默认库或明确指定的独立 JKS，拒绝父进程单方面覆盖 JSSE 信任来源。 */
    static TrustStore inspect(String location) {
        try {
            boolean custom = location != null;
            Path source;
            if (custom) {
                source = Path.of(location);
                if (!source.isAbsolute() || !Problem.printable(location) || Files.isSymbolicLink(source)) {
                    throw invalid();
                }
            } else {
                for (String suffix : new String[]{"", "Type", "Password", "Provider"}) {
                    if (System.getProperty("javax.net.ssl.trustStore" + suffix) != null) {
                        throw new Problem("DB_TRUST_INVALID", "请移除 JVM 自定义信任参数，私有 CA 请使用 --trust-store");
                    }
                }
                Path security = Path.of(System.getProperty("java.home"), "lib", "security");
                Path preferred = security.resolve("jssecacerts");
                source = Files.exists(preferred) ? preferred : security.resolve("cacerts");
            }
            Path file = source.toRealPath();
            var before = Files.readAttributes(file, BasicFileAttributes.class, NOFOLLOW_LINKS);
            if (!before.isRegularFile() || before.fileKey() == null || before.size() > 16 * 1024 * 1024
                    || ((int) Files.getAttribute(file, "unix:mode", NOFOLLOW_LINKS) & 0022) != 0) {
                throw invalid();
            }
            String hash = ApplicationJar.digest(Files.newInputStream(file, NOFOLLOW_LINKS));
            if (!before.fileKey().equals(Files.readAttributes(file, BasicFileAttributes.class, NOFOLLOW_LINKS).fileKey())) {
                throw invalid();
            }
            return new TrustStore(custom ? source : file, before.fileKey(), hash, custom);
        } catch (IOException | IllegalArgumentException | SecurityException e) {
            throw invalid();
        }
    }

    /** 与预检前绑定的文件对象及内容比较，也检查 JVM 默认库的选择是否变化。 */
    void recheck() {
        if (!equals(inspect(custom ? path.toString() : null))) {
            throw new Problem("DB_TRUST_INVALID", "信任库已变化，请重新核对、预检并确认");
        }
    }

    /** 预先检查 JKS 完整性、非空密码及证书条目，禁止把客户端私钥交给驱动。 */
    void validate(char[] password) {
        recheck();
        if (!custom) return;
        try {
            if (password.length == 0) throw invalid();
            var store = KeyStore.getInstance(path.toFile(), password);
            if (!"JKS".equalsIgnoreCase(store.getType()) || store.size() == 0) throw invalid();
            for (String alias : Collections.list(store.aliases())) {
                if (!store.isCertificateEntry(alias)) throw invalid();
            }
            recheck();
        } catch (IOException | GeneralSecurityException e) {
            throw invalid();
        }
    }

    /** 仅文件 URL 和非秘密驱动选项进入 JDBC URL，路径整体编码，避免分隔符被二次解释。 */
    String parameters() {
        if (!custom) return "";
        return "&fallbackToSystemTrustStore=false&trustCertificateKeyStoreType=JKS&trustCertificateKeyStoreUrl="
                + URLEncoder.encode(path.toUri().toASCIIString(), UTF_8);
    }

    /** 显示公开摘要供部署方与独立来源核对。 */
    String summary() {
        return (custom ? "独立 JKS" : "JVM 默认信任库") + " · SHA-256 " + digest;
    }

    /** 不输出私有路径、密码或原生异常。 */
    private static Problem invalid() {
        return new Problem("DB_TRUST_INVALID", "请核对信任库绝对路径、权限、JKS 证书条目及密码");
    }
}
