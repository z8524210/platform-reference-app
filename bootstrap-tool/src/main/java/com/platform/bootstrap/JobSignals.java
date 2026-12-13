package com.platform.bootstrap;

import org.jline.utils.Signals;

import java.util.HashMap;
import java.util.List;
import java.util.Map;

/** 子进程及其临时资源存续期间，信号只请求中断，让所有者完成回收。 */
final class JobSignals implements AutoCloseable {
    private final Map<String, Object> handlers = new HashMap<>();

    /** 在创建任何临时材料前接管信号。 */
    JobSignals() {
        Thread owner = Thread.currentThread();
        for (String signal : List.of("TERM", "INT", "HUP")) {
            handlers.put(signal, Signals.register(signal, owner::interrupt));
        }
    }

    /** 恢复外层作业或终端的原有处理。 */
    @Override
    public void close() {
        handlers.forEach(Signals::unregister);
    }
}
