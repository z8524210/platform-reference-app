package com.platform.reference.iam.bootstrap;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.LinkOption;
import java.nio.file.Path;
import java.nio.file.attribute.PosixFileAttributeView;
import java.nio.file.attribute.PosixFileAttributes;
import java.nio.file.attribute.PosixFilePermissions;
import java.util.Properties;

/**
 * 从部署控制面专属挂载读取批准的动作目标。部署进程还需独立开户数据库凭据。
 * @param actorId 已认证的部署主体
 * @param approvalId 本次审批编号
 * @param username 获准开户的登录名
 * @param nickname 首个账户的显示名
 */
record DeploymentApproval(long actorId, String approvalId, String username, String nickname) {
    /** 检查 POSIX 挂载权限；部署方负责投递、父目录防替换和作业身份认证。 */
    static DeploymentApproval read(Path directory) throws IOException {
        Path file = directory.resolve("approval.properties");
        var dir = attributes(directory);
        var input = attributes(file);
        String mode = PosixFilePermissions.toString(dir.permissions());
        String owner = System.getProperty("user.name");
        if (!directory.isAbsolute() || !dir.isDirectory() || !input.isRegularFile()
                || !(mode.equals("rwx------") || mode.equals("r-x------"))
                || !PosixFilePermissions.toString(input.permissions()).equals("r--------")
                || !owner.equals(dir.owner().getName()) || !owner.equals(input.owner().getName())
                || Files.size(file) > 4096) {
            throw new IllegalArgumentException("部署授权挂载无效");
        }
        var properties = new Properties();
        try (var reader = Files.newBufferedReader(file, StandardCharsets.UTF_8)) {
            properties.load(reader);
        }
        long actor = Long.parseLong(properties.getProperty("actorId", ""));
        String approval = properties.getProperty("approvalId", "");
        if (actor <= 0 || !approval.matches("[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}")) {
            throw new IllegalArgumentException("部署授权绑定无效");
        }
        return new DeploymentApproval(actor, approval, properties.getProperty("username"),
                properties.getProperty("nickname"));
    }

    /** 最终目录及文件都必须是实际受控对象。 */
    private static PosixFileAttributes attributes(Path path) throws IOException {
        var view = Files.getFileAttributeView(path, PosixFileAttributeView.class, LinkOption.NOFOLLOW_LINKS);
        if (view == null) throw new IOException("需要支持 POSIX 权限的部署挂载");
        return view.readAttributes();
    }
}
