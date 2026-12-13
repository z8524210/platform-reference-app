package com.platform.bootstrap;

import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.attribute.BasicFileAttributes;
import java.security.DigestInputStream;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.HashSet;
import java.util.HexFormat;
import java.util.jar.JarFile;
import java.util.zip.CRC32;

import static com.platform.bootstrap.Problem.require;
import static java.nio.file.LinkOption.NOFOLLOW_LINKS;

/** 选定时的应用和当前 JVM 身份。只读取归档，不加载客户类。 */
record ApplicationJar(Path path, Object identity, String digest, Path java, String javaDigest) {
    /** 拒绝无协议的旧包和无有效入口的包；部署方另行核对可信来源和版本。 */
    static ApplicationJar inspect(String name) {
        require(Problem.printable(name) && name.endsWith(".jar"), "请提供应用 .jar 文件路径");
        try {
            Path path = Path.of(name).toAbsolutePath();
            var before = Files.readAttributes(path, BasicFileAttributes.class, NOFOLLOW_LINKS);
            require(before.isRegularFile() && before.fileKey() != null, "应用必须是普通文件，不能是软链接");
            try (var jar = new JarFile(path.toFile())) {
                var manifest = jar.getManifest();
                require(manifest != null, "缺少可执行 Manifest");
                var attributes = manifest.getMainAttributes();
                require("1".equals(attributes.getValue("Platform-Bootstrap-Protocol")),
                        "缺少开户协议 1 或版本不兼容，请核对发布包或使用受控原生入口");
                String main = attributes.getValue("Main-Class");
                require(main != null && main.matches("[\\p{javaJavaIdentifierStart}][\\p{javaJavaIdentifierPart}]*"
                        + "(?:\\.[\\p{javaJavaIdentifierStart}][\\p{javaJavaIdentifierPart}]*)*"), "Main-Class 无效");
                var entry = jar.getJarEntry(main.replace('.', '/') + ".class");
                require(entry != null && entry.getSize() > 8, "应用缺少可执行入口类");
                try (var input = jar.getInputStream(entry)) {
                    require(HexFormat.of().formatHex(input.readNBytes(4)).equals("cafebabe"), "入口类格式无效");
                }
                verifyArchive(jar);
            }
            String hash = digest(Files.newInputStream(path, NOFOLLOW_LINKS));
            var after = Files.readAttributes(path, BasicFileAttributes.class, NOFOLLOW_LINKS);
            require(before.fileKey().equals(after.fileKey()) && before.size() == after.size()
                    && before.lastModifiedTime().equals(after.lastModifiedTime()), "制品检查中发生变更，请重新选择");
            Path launcher = Path.of(System.getProperty("java.home"), "bin", "java").toRealPath();
            require(Files.isExecutable(launcher), "当前 JVM 启动器不可用");
            return new ApplicationJar(path, before.fileKey(), hash, launcher, digest(Files.newInputStream(launcher)));
        } catch (IOException | IllegalArgumentException | SecurityException e) {
            throw new Problem("无法读取应用或当前 JVM，请核对路径、权限、归档完整性及签名");
        }
    }

    /** 拒绝重复条目、内容损坏及超出本机工具读取预算的归档。 */
    private static void verifyArchive(JarFile jar) throws IOException {
        var names = new HashSet<String>();
        var entries = jar.entries();
        byte[] buffer = new byte[65536];
        long remaining = 2L << 30;
        while (entries.hasMoreElements()) {
            var entry = entries.nextElement();
            require(names.add(entry.getName()), "JAR 含重复条目");
            var crc = new CRC32();
            long size = 0;
            try (var input = jar.getInputStream(entry)) {
                int count;
                while ((count = input.read(buffer)) != -1) {
                    remaining -= count;
                    require(remaining >= 0, "JAR 展开内容超过 2 GiB");
                    crc.update(buffer, 0, count);
                    size += count;
                }
            }
            require(size == entry.getSize() && crc.getValue() == entry.getCrc(), "JAR 内容校验失败");
        }
    }

    /** 消费并关闭输入流，输出完整的十六进制 SHA-256。 */
    static String digest(InputStream source) throws IOException {
        try (var input = new DigestInputStream(source, MessageDigest.getInstance("SHA-256"))) {
            input.transferTo(OutputStream.nullOutputStream());
            return HexFormat.of().formatHex(input.getMessageDigest().digest());
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException(e);
        }
    }
}
