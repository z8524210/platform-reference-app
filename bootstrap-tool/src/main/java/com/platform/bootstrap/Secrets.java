package com.platform.bootstrap;

import java.io.IOException;
import java.io.InputStream;
import java.nio.ByteBuffer;
import java.util.Arrays;

import static com.platform.bootstrap.Problem.require;
import static java.nio.charset.StandardCharsets.UTF_8;

/** 本轮内存持有的输入，保留空格和字面导航符，不提供输出或持久化。 */
final class Secrets implements AutoCloseable {
    private static final String INVALID = "秘密输入需按约定提供 UTF-8 单行、LF 和 EOF，每行最多 4096 字节，禁止 CR 和 NUL";
    char[] database = new char[0];
    char[] store = new char[0];
    char[] account = new char[0];

    /** 统一交互与自动化传输上限，具体业务规则交给客户应用。 */
    static char[] checked(String value) {
        byte[] encoded = value.getBytes(UTF_8);
        try {
            require(encoded.length <= 4096 && value.indexOf('\0') < 0 && value.indexOf('\r') < 0
                    && value.indexOf('\n') < 0 && UTF_8.newEncoder().canEncode(value), INVALID);
            return value.toCharArray();
        } finally {
            Arrays.fill(encoded, (byte) 0);
        }
    }

    /** 从受信管道读取数据库、可选 JKS 及开户密码，确认生产者已关闭。 */
    static Secrets pipe(InputStream source, boolean probe, boolean custom) {
        return DeadlineTools.await(() -> read(source, probe, custom), 10, new Problem("秘密输入超时，请在 10 秒内关闭管道"), new Problem(INVALID));
    }

    /** 无自备信任库时沿用原有协议。 */
    static Secrets read(InputStream source, boolean probe) throws IOException {
        return read(source, probe, false);
    }

    /** 限制字节读取，拒绝无效 UTF-8、额外行及未以 LF 结尾的输入。 */
    static Secrets read(InputStream source, boolean probe, boolean custom) throws IOException {
        int count = (probe ? 1 : 2) + (custom ? 1 : 0);
        byte[] bytes = source.readNBytes(count * 4097 + 1);
        var secrets = new Secrets();
        try {
            String[] lines = UTF_8.newDecoder().decode(ByteBuffer.wrap(bytes)).toString().split("\n", -1);
            require(lines.length == count + 1 && lines[lines.length - 1].isEmpty(), INVALID);
            secrets.database = checked(lines[0]);
            if (custom) secrets.store = checked(lines[1]);
            if (!probe) secrets.account = checked(lines[count - 1]);
            return secrets;
        } catch (IOException | RuntimeException e) {
            secrets.close();
            throw e;
        } finally {
            Arrays.fill(bytes, (byte) 0);
        }
    }

    /** 返回或退出时清空本工具可控的副本。 */
    @Override
    public void close() {
        Arrays.fill(database, '\0');
        Arrays.fill(store, '\0');
        Arrays.fill(account, '\0');
    }
}
