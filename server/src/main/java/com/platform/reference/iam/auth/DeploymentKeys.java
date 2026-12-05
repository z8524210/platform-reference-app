package com.platform.reference.iam.auth;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.GeneralSecurityException;
import java.security.KeyFactory;
import java.security.interfaces.RSAPrivateKey;
import java.security.interfaces.RSAPublicKey;
import java.security.spec.PKCS8EncodedKeySpec;
import java.security.spec.X509EncodedKeySpec;
import java.time.Instant;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Properties;
import java.util.regex.Pattern;

import com.platform.capability.auth.api.spi.AuthSigningKeys;

/** 每次读取受控挂载中的原子清单。部署者先发布不可变 DER 文件，最后切换清单。 */
record DeploymentKeys(Path directory) implements AuthSigningKeys {
    private static final Pattern KEY_ID = Pattern.compile("[A-Za-z0-9_.-]{1,64}");

    /** 当前私钥、所有可信公钥和可选退役截止时间作为一组交给 Auth 验证及使用。 */
    @Override
    public KeySet snapshot() {
        try {
            Properties manifest = new Properties();
            try (var stream = Files.newInputStream(directory.resolve("keys.properties"))) {
                manifest.load(stream);
            }
            var factory = KeyFactory.getInstance("RSA");
            String current = keyId(manifest.getProperty("current"));
            String[] trusted = manifest.getProperty("trusted", "").split(",", -1);
            if (trusted.length > 32) {
                throw new IllegalArgumentException();
            }
            var verification = new ArrayList<VerificationKey>(trusted.length);
            for (String name : trusted) {
                String id = keyId(name.strip());
                var encoded = Files.readAllBytes(directory.resolve(id + ".der"));
                var publicKey = (RSAPublicKey) factory.generatePublic(new X509EncodedKeySpec(encoded));
                String cutoff = manifest.getProperty("until." + id);
                verification.add(new VerificationKey(id, publicKey, cutoff == null ? null : Instant.parse(cutoff)));
            }
            byte[] encoded = Files.readAllBytes(directory.resolve(current + ".pk8"));
            try {
                var privateKey = (RSAPrivateKey) factory.generatePrivate(new PKCS8EncodedKeySpec(encoded));
                return new KeySet(new SigningKey(current, privateKey), verification);
            } finally {
                Arrays.fill(encoded, (byte) 0);
            }
        } catch (IOException | GeneralSecurityException | RuntimeException failure) {
            // 文件系统错误常含私有挂载路径，对外只传播稳定的故障类别。
            throw new IllegalStateException("认证密钥不可用");
        }
    }

    /** 仅允许 Auth 接受的单个 key id 参与文件名构造。 */
    private static String keyId(String value) {
        if (value == null || !KEY_ID.matcher(value).matches()) {
            throw new IllegalArgumentException();
        }
        return value;
    }
}
