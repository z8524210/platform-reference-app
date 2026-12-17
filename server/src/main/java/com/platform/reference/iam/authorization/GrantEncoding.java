package com.platform.reference.iam.authorization;

import java.io.IOException;
import java.io.OutputStream;
import java.io.UncheckedIOException;
import java.nio.charset.StandardCharsets;
import java.security.DigestOutputStream;
import java.security.MessageDigest;
import java.util.List;

/** 授权协议的规范字节序列。调用者确定字段顺序和集合排序，不采用对象字符串或默认字符集。 */
final class GrantEncoding {
    private final OutputStream output;

    /** 直接累计摘要，不保留成员全集的规范字节。 */
    GrantEncoding(MessageDigest digest) {
        this(new DigestOutputStream(OutputStream.nullOutputStream(), digest));
    }

    /** 参数摘要、签名或独立样本可共享同一编码。输出流由调用者持有。 */
    GrantEncoding(OutputStream output) {
        this.output = output;
    }

    /** 开始一段可分批产生的有序序列。 */
    GrantEncoding open() {
        return write("[");
    }

    /** 结束序列，不关闭底层流。 */
    GrantEncoding close() {
        return write("]");
    }

    /** 分支未发生，与显式空值区分。 */
    GrantEncoding absent() {
        return write("x");
    }

    /** 仅允许约定类型。拒绝负数及不合法的代理项，避免有损替换引起签名混同。 */
    GrantEncoding value(Object value) {
        if (value == null) {
            return write("n");
        }
        if (value instanceof Boolean flag) {
            return write(flag ? "b1" : "b0");
        }
        if (value instanceof Long || value instanceof Integer) {
            long number = ((Number) value).longValue();
            if (number >= 0) {
                String digits = Long.toString(number);
                return write("i" + digits.length() + ":" + digits);
            }
        } else if (value instanceof String text) {
            if (!StandardCharsets.UTF_8.newEncoder().canEncode(text)) {
                throw new IllegalArgumentException("授权参数字符不完整");
            }
            byte[] data = text.getBytes(StandardCharsets.UTF_8);
            return write("s" + data.length + ":").write(data);
        } else if (value instanceof List<?> list) {
            open();
            list.forEach(this::value);
            return close();
        } else if (value instanceof Object[] elements) {
            open();
            for (var element : elements) {
                value(element);
            }
            return close();
        }
        throw new IllegalArgumentException("授权参数类型无效");
    }

    /** 标记与数字固定为 ASCII。 */
    private GrantEncoding write(String ascii) {
        return write(ascii.getBytes(StandardCharsets.US_ASCII));
    }

    /** 摘要写入失败时整笔中止。 */
    private GrantEncoding write(byte[] bytes) {
        try {
            output.write(bytes);
            return this;
        } catch (IOException failure) {
            throw new UncheckedIOException(failure);
        }
    }
}
