package com.platform.bootstrap;

import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.io.StringReader;
import java.nio.ByteBuffer;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.Properties;

import static com.platform.bootstrap.Problem.require;
import static java.nio.charset.StandardCharsets.UTF_8;
import static java.nio.file.LinkOption.NOFOLLOW_LINKS;

/** 已核对的四字段快照。外部来源还绑定文件对象及原始字节，实际授权由部署方负责。 */
record Approval(String actor, String id, String username, String nickname, Path directory,
                Object directoryKey, Object fileKey, String digest) {
    private static final List<String> FIELDS = List.of("actorId", "approvalId", "username", "nickname");
    static final String FILE = "approval.properties";

    /** 验证本机输入，不在确认前落盘。 */
    static Approval local(String actor, String id, String username, String nickname) {
        require(actor.matches("[0-9]{1,19}"), "部署主体 ID 应为 1–19 位十进制正整数");
        var number = new java.math.BigInteger(actor);
        require(number.signum() > 0 && number.bitLength() < 64, "部署主体 ID 应为正整数且不超过 Long 上限");
        require(id.matches("[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}"), "审批编号需字母或数字开头，限 1–64 位字母、数字、点、横线、下划线");
        require(Problem.printable(username) && Problem.printable(nickname), "登录名和显示名不能为空或含控制字符");
        var approval = new Approval(actor, id, username, nickname, null, null, null, null);
        require(approval.encode().length <= 4096, "批准材料转义后超过 4096 字节，请核对登录名和显示名");
        return approval;
    }

    /** 转义 Properties 的反斜杠和空格，保持首尾空格与 UTF-8 中文。 */
    byte[] encode() {
        var values = List.of(actor, id, username, nickname);
        var payload = new StringBuilder();
        for (int i = 0; i < FIELDS.size(); i++) {
            payload.append(FIELDS.get(i)).append('=')
                    .append(values.get(i).replace("\\", "\\\\").replace(" ", "\\ ")).append('\n');
        }
        return payload.toString().getBytes(UTF_8);
    }

    /** 仅接受无歧义的四行子集，交由原生 Properties 解码。 */
    static Approval external(Path directory) {
        require(directory.isAbsolute() && Problem.printable(directory.toString()), "批准目录必须为可信绝对路径");
        try {
            Path file = directory.resolve(FILE);
            Object folderKey = PrivateFile.identity(directory, 0500);
            Object key = PrivateFile.identity(file, 0400);
            byte[] raw;
            try (var input = Files.newInputStream(file, NOFOLLOW_LINKS)) {
                raw = input.readNBytes(4097);
            }
            require(raw.length <= 4096, "approval.properties 超过 4096 字节");
            String text = UTF_8.newDecoder().decode(ByteBuffer.wrap(raw)).toString().replace("\r\n", "\n");
            var fields = new Properties();
            for (String line : text.replaceFirst("\\n\\z", "").split("\n", -1)) {
                int sep = line.indexOf('=');
                require(sep > 0 && FIELDS.contains(line.substring(0, sep))
                        && !fields.containsKey(line.substring(0, sep)), "批准文件需四行 key=value，字段未知、重复或缺失");
                String value = line.substring(sep + 1);
                require(!value.startsWith(" ") && value.matches("(?:[^\\\\\\p{Cc}]|\\\\[\\\\ :=#!])*+"),
                        "批准字段含控制符、未转义的前导空格或非法反斜杠");
                fields.load(new StringReader(line));
            }
            require(fields.size() == 4, "批准文件缺少 actorId、approvalId、username 或 nickname");
            var checked = local(fields.getProperty("actorId"), fields.getProperty("approvalId"),
                    fields.getProperty("username"), fields.getProperty("nickname"));
            require(folderKey.equals(PrivateFile.identity(directory, 0500)) && key.equals(PrivateFile.identity(file, 0400)),
                    "批准文件读取时被替换");
            return new Approval(checked.actor, checked.id, checked.username, checked.nickname, directory,
                    folderKey, key, ApplicationJar.digest(new ByteArrayInputStream(raw)));
        } catch (IOException e) {
            throw new Problem("无法读取 approval.properties，请检查目录、文件、本人权限及 UTF-8 编码");
        }
    }
}
