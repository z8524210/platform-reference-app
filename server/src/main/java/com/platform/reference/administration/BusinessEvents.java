package com.platform.reference.administration;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.transaction.support.TransactionSynchronization;
import org.springframework.transaction.support.TransactionSynchronizationManager;

/** 应用办理事实。仅传入固定的动作、状态或已核验的平台枚举，不记录请求、人员资料或权限集合。 */
public final class BusinessEvents {
    private static final Logger LOG = LoggerFactory.getLogger(BusinessEvents.class);

    private BusinessEvents() {}

    /** 记录已经观察到的阶段。写入、保护和后续独立步骤不得互相替代。 */
    public static void record(String module, String action, String result) {
        try {
            if ("failed".equals(result)) {
                LOG.error("应用处理异常 module={} action={} result={}", module, action, result);
            } else {
                LOG.info("应用办理 module={} action={} result={}", module, action, result);
            }
        } catch (RuntimeException unavailable) {
            // 日志后端不可用不改变业务或回调结果。
        }
    }

    /** 只在数据库确认提交后报告成功。无同步上下文时不推测提交结果。 */
    public static void afterCommit(String module, String action, long id) {
        try {
            if (!TransactionSynchronizationManager.isActualTransactionActive()
                    || !TransactionSynchronizationManager.isSynchronizationActive() || !LOG.isInfoEnabled()) {
                return;
            }
            TransactionSynchronizationManager.registerSynchronization(new TransactionSynchronization() {
                @Override
                public void afterCommit() {
                    try {
                        LOG.info("业务变更已提交 module={} action={} id={} result=committed", module, action, id);
                    } catch (RuntimeException unavailable) {
                        // 不得把已经提交的变更误报为办理失败。
                    }
                }
            });
        } catch (RuntimeException unavailable) {
            // 不为日志启动或重试事务。
        }
    }
}
