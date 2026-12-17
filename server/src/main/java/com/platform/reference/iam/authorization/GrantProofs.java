package com.platform.reference.iam.authorization;

import java.io.ByteArrayOutputStream;
import java.nio.ByteBuffer;
import java.security.GeneralSecurityException;
import java.security.MessageDigest;
import java.security.SecureRandom;
import java.time.Duration;
import java.util.HexFormat;
import java.util.function.LongSupplier;
import java.util.regex.Pattern;
import javax.crypto.Mac;
import javax.crypto.spec.SecretKeySpec;

import com.platform.reference.iam.authorization.GrantService.Kind;
import com.platform.reference.iam.authorization.GrantService.Target;

import static com.platform.reference.iam.authorization.GrantResource.expected;
import static com.platform.reference.iam.authorization.GrantResource.invalid;

/** 每次服务启动独立生成密钥。短时前序、执行和处置校验严格隔离，均不能代替现权核验。 */
final class GrantProofs {
    private static final String VERSION = GrantFingerprint.VERSION;
    private static final Duration LIFETIME = Duration.ofMinutes(5);
    private static final HexFormat HEX = HexFormat.of();
    private static final Pattern ID = Pattern.compile("[0-9a-f]{32}");
    private static final Pattern HASH = Pattern.compile("[0-9a-f]{64}");
    private static final Pattern TICKET = Pattern.compile("[0-9a-f]{144}");
    static final String INITIAL = "0".repeat(32);

    private final SecureRandom random = new SecureRandom();
    private final SecretKeySpec key;
    private final LongSupplier wall;
    private final LongSupplier elapsed;
    private final long origin;

    /** 注入两种时钟，壁钟回拨不能扩展同一进程内的签发窗口。 */
    GrantProofs(LongSupplier wall, LongSupplier elapsed) {
        this.wall = wall;
        this.elapsed = elapsed;
        origin = elapsed.getAsLong();
        byte[] secret = new byte[32];
        random.nextBytes(secret);
        key = new SecretKeySpec(secret, "HmacSHA256");
    }

    /** 生成非全零的 128 位随机号。 */
    String randomId() {
        byte[] bytes = new byte[16];
        String id;
        do {
            random.nextBytes(bytes);
            id = HEX.formatHex(bytes);
        } while (INITIAL.equals(id));
        return id;
    }

    /** 操作号和登记键都要求规范、非保留值。 */
    static String id(String id) {
        if (id == null || !ID.matcher(id).matches() || INITIAL.equals(id)) {
            throw invalid();
        }
        return id;
    }

    /** 明确核对答案以外的登记参数。反向操作永远不接受风险指纹。 */
    static void validate(Target target, Kind kind, String fingerprint) {
        GrantResource.of(target);
        if (kind == null || (!expected(target.action()) && kind != Kind.NONE)
                || (kind == Kind.NONE ? fingerprint != null : fingerprint == null || !HASH.matcher(fingerprint).matches())) {
            throw invalid();
        }
    }

    /** 签发时间、到期时间、进程内相对纳秒和随机数均受 MAC 保护。 */
    String issue(Object... facts) {
        long start = wall.getAsLong();
        var prefix = ByteBuffer.allocate(40).putLong(start).putLong(start + LIFETIME.toMillis())
                .putLong(elapsed.getAsLong() - origin).put(HEX.parseHex(randomId())).array();
        return HEX.formatHex(prefix) + mac(signed(facts, prefix));
    }

    /** 前序和处置凭据均为半开区间，来源、时钟或被绑定的任一项不同均拒绝。 */
    void verify(String ticket, Object... facts) {
        validateTicket(ticket);
        var prefix = HEX.parseHex(ticket, 0, 80);
        var data = ByteBuffer.wrap(prefix);
        long start = data.getLong();
        long end = data.getLong();
        long issued = data.getLong();
        long age = elapsed.getAsLong() - origin - issued;
        long now = wall.getAsLong();
        // 伪造的前缀不一定能表示协议约定的非负整数，不把非法值送入规范编码。
        if (start < 0 || end <= start || issued < 0 || now < start || now >= end
                || age < 0 || age >= LIFETIME.toNanos() || !same(ticket.substring(80), mac(signed(facts, prefix)))) {
            throw GrantOperationConflict.stale();
        }
    }

    /** 即使重复登记也拒绝畸形凭据，避免未核实的大字段参与摘要。 */
    static void validateTicket(String ticket) {
        if (ticket == null || !TICKET.matcher(ticket).matches()) {
            throw invalid();
        }
    }

    /** 将相对签发时点和随机数共同作为唯一随机字段，保持前序规范字段顺序。 */
    private static Object[] signed(Object[] facts, byte[] prefix) {
        ByteBuffer data = ByteBuffer.wrap(prefix);
        Object[] fields = java.util.Arrays.copyOf(facts, facts.length + 3);
        fields[facts.length] = data.getLong();
        fields[facts.length + 1] = data.getLong();
        fields[facts.length + 2] = HEX.formatHex(prefix, 16, prefix.length);
        return fields;
    }

    /** 最近操作号仅参与服务端签名，不发送给预览人。 */
    static Object[] preview(Target target, long actor, Kind kind, String fingerprint, String previous) {
        return new Object[]{"grant-pre-v1", GrantResource.of(target).tuple(), actor, target.action().name(),
                expected(target.action()), kind.name(), VERSION, fingerprint, previous};
    }

    /** 受控摘要保留原前序对应性，不保存前序明文。 */
    static String parameters(Target target, long actor, Kind kind, String fingerprint, String ticket) {
        validateTicket(ticket);
        return hash("grant-register-v1", GrantOperations.PROTOCOL, actor, GrantResource.of(target).tuple(),
                target.action().name(), expected(target.action()), kind.name(), VERSION, fingerprint, ticket);
    }

    /** 同一会话在线续期后 sid 不变，换会话不能继续执行。 */
    String proof(String operation, String parameters, String session) {
        return mac(new Object[]{"grant-execute-v1", operation, parameters, session});
    }

    /** 对输出长度已固定的认证值作常量时间比较。 */
    static boolean same(String actual, String expected) {
        return actual != null && HASH.matcher(actual).matches()
                && MessageDigest.isEqual(HEX.parseHex(actual), HEX.parseHex(expected));
    }

    /** 参数摘要和处置依据均以单一规范编码生成。 */
    static String hash(Object... fields) {
        try {
            MessageDigest digest = MessageDigest.getInstance("SHA-256");
            new GrantEncoding(digest).value(fields);
            return HEX.formatHex(digest.digest());
        } catch (GeneralSecurityException failure) {
            throw new IllegalStateException("无法计算授权摘要", failure);
        }
    }

    /** 每次调用独立的 MAC 实例，密钥仅留内存。 */
    private String mac(Object[] fields) {
        try {
            var bytes = new ByteArrayOutputStream();
            new GrantEncoding(bytes).value(fields);
            Mac mac = Mac.getInstance("HmacSHA256");
            mac.init(key);
            return HEX.formatHex(mac.doFinal(bytes.toByteArray()));
        } catch (GeneralSecurityException failure) {
            throw new IllegalStateException("无法核对办理凭据", failure);
        }
    }
}
