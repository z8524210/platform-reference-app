package com.platform.reference.iam.authorization;

/** 仅承载获准展示的业务冲突与纠正方法；禁止传入异常原文或凭据。 */
public final class PolicyConflict extends RuntimeException {
    /** 提示仅在操作者已通过对应管理授权后返回。 */
    public PolicyConflict(String message) {
        super(message);
    }
}
