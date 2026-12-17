package com.platform.reference.iam.authorization;

/** 登记协议的可公开冲突，不能与同协议的授权范围变化合并。 */
public final class GrantOperationConflict extends RuntimeException {
    private final String code;

    /** 由管理入口传入完整稳定码与固定提示，不得包含外部输入。 */
    public GrantOperationConflict(String reason, String message) {
        super(message);
        code = reason;
    }

    /** 供管理入口返回稳定的 409 错误码。 */
    public String code() {
        return code;
    }

    /** 丢回执、跨主体查号及查空均不披露是否存在或是否已生效。 */
    static GrantOperationConflict unavailable() {
        return new GrantOperationConflict("REFERENCE_GRANT_UNAVAILABLE", "当前无法核对此次办理，请保留待查状态。");
    }

    /** 同号异参或校验失败不能继续写入。 */
    static GrantOperationConflict mismatch() {
        return new GrantOperationConflict("REFERENCE_GRANT_MISMATCH", "办理参数或确认信息不一致，请核对原办理记录。");
    }

    /** 未受理项到期仍保持占用，须主动核对后停止。 */
    static GrantOperationConflict expired() {
        return new GrantOperationConflict("REFERENCE_GRANT_EXPIRED", "已超过受理期限，请核对待办并明确停止。");
    }

    /** 活动项或前序已变化，禁止覆盖新办理。 */
    static GrantOperationConflict changed() {
        return new GrantOperationConflict("REFERENCE_GRANT_CHANGED", "办理状态已变化，请重新核对。");
    }

    /** 前序失效或与当前事实不符。 */
    static GrantOperationConflict stale() {
        return new GrantOperationConflict("REFERENCE_GRANT_STALE", "办理前序已失效，请先查证，再重新核对。");
    }

    /** 资源维度只能保留一笔未决办理。 */
    static GrantOperationConflict active() {
        return new GrantOperationConflict("REFERENCE_GRANT_ACTIVE", "该目标有未决办理，请先核对或联系值守人员。");
    }
}
