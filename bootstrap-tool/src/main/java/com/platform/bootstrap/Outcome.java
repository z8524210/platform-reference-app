package com.platform.bootstrap;

import java.util.Map;
import java.util.regex.Pattern;

/** 一次提交请求的最终判断。仅精确的提交前密码拒绝允许操作者重新确认。 */
record Outcome(int code, String message, boolean retryPassword) {
    static final Outcome UNKNOWN = new Outcome(5, "开户结果未知，禁止重试。请 DBA 核对门闩、首账户、凭据及提交结果。", false);
    static final Outcome CANCEL = new Outcome(3, "已取消，未执行新的开户。已安装密钥保留。", false);
    private static final Map<String, String> RETRY = Map.of(
            "USER_PASSWORD_REQUIRED", "请输入新密码",
            "USER_PASSWORD_TOO_SHORT", "新密码长度不能少于15个字符",
            "USER_PASSWORD_TOO_LONG", "新密码不能超过1024字节",
            "USER_PASSWORD_INVALID_FORMAT", "新密码包含不支持的字符或无效编码",
            "USER_PASSWORD_REJECTED", "新密码不符合要求");
    private static final Map<String, String> STOP = Map.of(
            "USER_BOOTSTRAP_CLOSED", "首次账户引导不可用",
            "USER_CREDENTIAL_FAILURE", "凭据服务暂时不可用",
            "USER_PASSWORD_POLICY_FAILURE", "密码校验服务暂时不可用",
            "USER_INVALID_USERNAME", "用户名格式无效",
            "USER_INVALID_PROFILE", "用户资料格式无效",
            "USER_ACCESS_DENIED", "无权执行用户操作",
            "USER_USERNAME_TAKEN", "用户名已被使用");

    private static final Map<String, String> UNCERTAIN = Map.of(
            "USER_STORAGE_FAILURE", "用户服务暂时不可用",
            "REFERENCE_BOOTSTRAP_FAILED", "请核对部署授权、密码输入和数据库就绪状态");

    /** stdout 可含应用启动日志，成功行必须唯一且精确绑定批准编号。 */
    static Outcome classify(ChildProcess result, String id) {
        if (result == null) return UNKNOWN;
        var receipts = result.out().lines().filter(s -> s.startsWith("首次账户已创建")).toList();
        if (result.code() == 0 && receipts.size() == 1 && receipts.get(0).matches(
                "首次账户已创建 userId=[1-9][0-9]{0,18} approvalId=" + Pattern.quote(id))) {
            return new Outcome(0, "[PASS] " + receipts.get(0)
                    + "\n已提交，勿重跑。核对实例和回执，按应用指南部署后续 SQL、撤回开户权限和批准挂载，再以运行账号启动。", false);
        }
        if (result.code() == 1 && receipts.isEmpty()) {
            for (var table : java.util.List.of(RETRY, STOP, UNCERTAIN)) {
                for (var entry : table.entrySet()) {
                    if (result.err().equals("引导失败：" + entry.getValue() + "\n错误码：" + entry.getKey() + "\n")) {
                        String detail = entry.getKey() + " · " + entry.getValue();
                        if (table == UNCERTAIN) return new Outcome(5, detail + "\n" + UNKNOWN.message(), false);
                        return new Outcome(4, detail, table == RETRY);
                    }
                }
            }
        }
        return UNKNOWN;
    }
}
