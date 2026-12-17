package com.platform.reference.iam.authorization;

import java.io.ByteArrayOutputStream;
import java.util.List;
import java.util.concurrent.atomic.AtomicLong;

import org.junit.jupiter.api.Test;

import static com.platform.capability.permission.api.enums.PermissionAction.*;
import static com.platform.reference.iam.authorization.GrantService.Kind.*;
import static org.assertj.core.api.Assertions.*;

/** 独立固定时间与进程测试。真实数据库另核受理、动作、回滚与同号排他。 */
class GrantProofsTest {
    private final AtomicLong elapsed = new AtomicLong(1_000_000);
    private final AtomicLong wall = new AtomicLong(1000);
    private final GrantProofs signer = new GrantProofs(wall::get, elapsed::get);
    private final GrantService.Target bind = new GrantService.Target(BIND_PERMISSION, null, 41L, 81L);

    /** 同一资源的另一方向、换人、改目标、改前序、降级或进程重启都不能重用签发。 */
    @Test
    void scopesEveryIntentionAndRechecksSession() {
        String initial = GrantProofs.INITIAL;
        var facts = GrantProofs.preview(bind, 1, NONE, null, initial);
        String issued = signer.issue(facts);
        assertThat(issued).matches("[0-9a-f]{144}");
        signer.verify(issued, facts);
        assertThatThrownBy(() -> signer.verify("f".repeat(144), facts)).isInstanceOf(GrantOperationConflict.class);
        var unbind = new GrantService.Target(UNBIND_PERMISSION, null, 41L, 81L);
        var other = new GrantService.Target(BIND_PERMISSION, null, 41L, 82L);
        assertThat(GrantResource.of(bind)).isEqualTo(GrantResource.of(unbind));
        for (var changed : List.of(GrantProofs.preview(unbind, 1, NONE, null, initial),
                GrantProofs.preview(bind, 2, NONE, null, initial),
                GrantProofs.preview(other, 1, NONE, null, initial),
                GrantProofs.preview(bind, 1, TEXT, "a".repeat(64), initial),
                GrantProofs.preview(bind, 1, NONE, null, signer.randomId()))) {
            assertThatThrownBy(() -> signer.verify(issued, changed)).isInstanceOf(GrantOperationConflict.class);
        }
        var restarted = new GrantProofs(wall::get, elapsed::get);
        assertThatThrownBy(() -> restarted.verify(issued, facts)).isInstanceOf(GrantOperationConflict.class);
        String id = signer.randomId();
        String parameters = GrantProofs.parameters(bind, 1, NONE, null, issued);
        String proof = signer.proof(id, parameters, "session-a");
        assertThat(GrantProofs.same(proof, signer.proof(id, parameters, "session-a"))).isTrue();
        assertThat(GrantProofs.same(proof, signer.proof(id, parameters, "session-b"))).isFalse();
        assertThat(GrantProofs.same(proof, signer.proof(signer.randomId(), parameters, "session-a"))).isFalse();
        assertThat(GrantProofs.same(proof, restarted.proof(id, parameters, "session-a"))).isFalse();
    }

    /** 两个时钟独立限期，恰到五分钟、壁钟回拨和单调时钟超期都不可继续。 */
    @Test
    void boundsBothClocksWithoutGrantingAnotherLifetime() {
        var facts = GrantProofs.preview(bind, 1, NONE, null, GrantProofs.INITIAL);
        String issued = signer.issue(facts);
        elapsed.addAndGet(299_999_999_999L);
        wall.set(300999);
        signer.verify(issued, facts);
        wall.set(301000);
        assertThatThrownBy(() -> signer.verify(issued, facts)).isInstanceOf(GrantOperationConflict.class);
        wall.set(999);
        assertThatThrownBy(() -> signer.verify(issued, facts)).isInstanceOf(GrantOperationConflict.class);
        wall.set(2000);
        elapsed.incrementAndGet();
        assertThatThrownBy(() -> signer.verify(issued, facts)).isInstanceOf(GrantOperationConflict.class);
    }

    /** 二进制字段边界独立于 Java 字符长度和平台默认编码。 */
    @Test
    void distinguishesNullAbsentEmptyAndNonBmp() {
        var stream = new ByteArrayOutputStream();
        var codec = new GrantEncoding(stream);
        codec.open().value(null).absent().value("").value(0).value(true).value("读😀:").value(List.of()).close();
        assertThat(stream.toString(java.nio.charset.StandardCharsets.UTF_8)).isEqualTo("[nxs0:i1:0b1s8:读😀:[]]");
        assertThatThrownBy(() -> codec.value("\uD800")).isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(() -> codec.value(-1L)).isInstanceOf(IllegalArgumentException.class);
    }
}
