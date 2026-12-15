package com.platform.bootstrap;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.ByteBuffer;
import java.util.Arrays;
import java.util.concurrent.TimeUnit;
import java.util.function.Consumer;

import static java.nio.charset.StandardCharsets.UTF_8;

/** 有界收集两条管道。输出只能供协议解析，绝不直接回显。 */
record ChildProcess(int code, String out, String err) {
    /** 由父进程直接观察的采集失败，固定枚举不含子进程输出。 */
    enum Failure { TIMEOUT, INTERRUPTED, LIMIT, PIPE }

    /** 区分协议上限和其他管道错误，不带出原文或字节。 */
    private static final class OutputLimit extends IOException {
        private static final long serialVersionUID = 1L;
    }

    /** 沿用密钥工具和普通调用者的无提示模式。 */
    static ChildProcess run(ProcessBuilder builder, byte[] input, int seconds) throws IOException {
        return run(builder, input, seconds, ignored -> {});
    }

    /** 启动后即存在业务提交可能，失败仍返回 null。诊断接收方不能参与退出状态或回执判定。 */
    static ChildProcess run(ProcessBuilder builder, byte[] input, int seconds, Consumer<Failure> diagnostic) throws IOException {
        Process child = builder.start();
        Failure failure = null;
        try {
            var stdout = DeadlineTools.start(() -> read(child.getInputStream()));
            var stderr = DeadlineTools.start(() -> read(child.getErrorStream()));
            var writer = DeadlineTools.start(() -> {
                try (var stream = child.getOutputStream()) {
                    stream.write(input);
                } finally {
                    Arrays.fill(input, (byte) 0);
                }
                return true;
            });
            if (!child.waitFor(seconds, TimeUnit.SECONDS)) {
                failure = Failure.TIMEOUT;
                return null;
            }
            writer.get(2, TimeUnit.SECONDS);
            return new ChildProcess(child.exitValue(), stdout.get(2, TimeUnit.SECONDS), stderr.get(2, TimeUnit.SECONDS));
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            failure = Failure.INTERRUPTED;
            return null;
        } catch (java.util.concurrent.ExecutionException e) {
            failure = e.getCause() instanceof OutputLimit ? Failure.LIMIT : Failure.PIPE;
            return null;
        } catch (java.util.concurrent.TimeoutException e) {
            failure = Failure.PIPE;
            return null;
        } finally {
            if (child.isAlive()) stop(child);
            // 先回收进程，避免慢终端延长开户作业的实际运行时间。
            if (failure != null) report(diagnostic, failure);
        }
    }

    /** 诊断失败不得阻止子进程回收或改变原有未知结果。 */
    private static void report(Consumer<Failure> diagnostic, Failure failure) {
        try {
            diagnostic.accept(failure);
        } catch (RuntimeException ignored) {
            // 不向故障终端递归写入。
        }
    }

    /** 给脚本自身清理机会，然后回收仍在运行的进程。 */
    private static void stop(Process child) {
        boolean interrupted = Thread.interrupted();
        try {
            child.destroy();
            if (!child.waitFor(4, TimeUnit.SECONDS)) child.destroyForcibly().waitFor();
        } catch (InterruptedException e) {
            child.destroyForcibly().onExit().join();
            interrupted = true;
        } finally {
            if (interrupted) Thread.currentThread().interrupt();
        }
    }

    /** 超限后继续排空以免子进程阻塞，整份输出视为不可信。 */
    private static String read(InputStream source) throws IOException {
        try (source) {
            var buffer = new ByteArrayOutputStream();
            byte[] chunk = new byte[8192];
            int count;
            while ((count = source.read(chunk)) >= 0) {
                if (buffer.size() + count > 1024 * 1024) {
                    source.transferTo(java.io.OutputStream.nullOutputStream());
                    throw new OutputLimit();
                }
                buffer.write(chunk, 0, count);
            }
            return UTF_8.newDecoder().decode(ByteBuffer.wrap(buffer.toByteArray())).toString();
        }
    }
}
