package com.platform.bootstrap;

import java.util.concurrent.Callable;
import java.util.concurrent.ExecutionException;
import java.util.concurrent.FutureTask;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.TimeoutException;

/** 为可能阻塞的输入、连接及管道读取设置墙钟上限；超时任务不阻止 CLI 退出。 */
final class DeadlineTools {
    private DeadlineTools() {}

    /** 启动一次独立读取，调用者负责在作业结束时关闭对应流。 */
    static <T> FutureTask<T> start(Callable<T> work) {
        var task = new FutureTask<>(work);
        var thread = new Thread(task, "bootstrap-io");
        thread.setDaemon(true);
        thread.start();
        return task;
    }

    /** 不向终端传播包含外部输入的异常文本。 */
    static <T> T await(Callable<T> work, int seconds, Problem timeout, Problem failure) {
        var task = start(work);
        try {
            return task.get(seconds, TimeUnit.SECONDS);
        } catch (TimeoutException e) {
            throw timeout;
        } catch (ExecutionException e) {
            if (e.getCause() instanceof Problem problem) throw problem;
            throw failure;
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            throw new Problem("操作中断，尚未开户");
        } finally {
            task.cancel(true);
        }
    }
}
