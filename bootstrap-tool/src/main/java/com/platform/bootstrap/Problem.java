package com.platform.bootstrap;

/** 只允许向终端展示本工具生成的固定诊断，不转发驱动、文件系统或子进程的异常文本。 */
final class Problem extends RuntimeException {
    final String code;

    /** 描述可由操作者纠正的配置或环境条件。 */
    Problem(String message) {
        this("DB_CONFIG_INVALID", message);
    }

    /** 独立预检输出稳定错误码，禁止从外部异常文案推断机器状态。 */
    Problem(String code, String message) {
        super(message);
        this.code = code;
    }

    /** 在要求不满足时中止本次操作。 */
    static void require(boolean condition, String message) {
        if (!condition) throw new Problem(message);
    }

    /** 排除控制字符、方向控制符及行分隔符，避免摘要和批准记录产生歧义。 */
    static boolean printable(String text) {
        return !text.isBlank() && text.codePoints().noneMatch(c -> switch (Character.getType(c)) {
            case Character.CONTROL, Character.FORMAT, Character.LINE_SEPARATOR,
                    Character.PARAGRAPH_SEPARATOR, Character.SURROGATE -> true;
            default -> false;
        });
    }
}
