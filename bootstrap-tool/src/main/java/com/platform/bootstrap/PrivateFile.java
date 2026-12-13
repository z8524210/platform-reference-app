package com.platform.bootstrap;

import com.sun.security.auth.module.UnixSystem;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.attribute.BasicFileAttributes;
import java.nio.file.attribute.PosixFilePermissions;
import java.util.Set;

import static com.platform.bootstrap.Problem.require;
import static java.nio.file.LinkOption.NOFOLLOW_LINKS;
import static java.nio.file.StandardOpenOption.*;

/** 一轮作业独占的一目录一文件。只删除创建时登记的对象，不递归、不跟随链接。 */
final class PrivateFile implements AutoCloseable {
    final Path directory;
    final Path file;
    private final Object directoryKey;
    private Object fileKey;

    /** 在受系统保护的临时根下创建 700 目录，记录设备和 inode。 */
    PrivateFile(String prefix, String name) throws IOException {
        directory = Files.createTempDirectory(Path.of("/tmp").toRealPath(), prefix,
                PosixFilePermissions.asFileAttribute(PosixFilePermissions.fromString("rwx------")));
        directoryKey = identity(directory, 0700);
        file = directory.resolve(name);
    }

    /** 仅新建 400 文件，已有的写描述符在写入完成后立即关闭。 */
    void write(byte[] content) throws IOException {
        try (var channel = Files.newByteChannel(file, Set.of(CREATE_NEW, WRITE, NOFOLLOW_LINKS),
                PosixFilePermissions.asFileAttribute(PosixFilePermissions.fromString("r--------")))) {
            fileKey = identity(file, 0400);
            var bytes = java.nio.ByteBuffer.wrap(content);
            while (bytes.hasRemaining()) channel.write(bytes);
        }
    }

    /** 按实际系统 UID 和完整权限位验证普通文件或目录，拒绝特殊权限及链接。 */
    static Object identity(Path path, int mode) throws IOException {
        var attributes = Files.readAttributes(path, BasicFileAttributes.class, NOFOLLOW_LINKS);
        int actual = (int) Files.getAttribute(path, "unix:mode", NOFOLLOW_LINKS) & 07777;
        int owner = (int) Files.getAttribute(path, "unix:uid", NOFOLLOW_LINKS);
        require(owner == new UnixSystem().getUid() && attributes.fileKey() != null, "需由当前作业用户持有");
        if (mode == 0400) {
            require(attributes.isRegularFile() && actual == mode, "文件必须是本人 400 普通文件，禁止链接");
        } else {
            require(attributes.isDirectory() && (actual == mode || mode == 0500 && actual == 0700),
                    "批准目录须为本人 700 或 500，禁止链接");
        }
        return attributes.fileKey();
    }

    /** 未知文件或对象被替换时保留现场，由调用者区分提交状态。 */
    @Override
    public void close() throws IOException {
        require(directoryKey.equals(identity(directory, 0700)), "临时目录身份变化");
        if (fileKey != null) {
            require(fileKey.equals(identity(file, 0400)), "临时文件身份变化");
            Files.delete(file);
        }
        Files.delete(directory);
    }
}
