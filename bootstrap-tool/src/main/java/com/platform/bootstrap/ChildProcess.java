package com.platform.bootstrap;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.ByteBuffer;
import java.util.Arrays;
import java.util.concurrent.TimeUnit;

import static java.nio.charset.StandardCharsets.UTF_8;

/** 有界收集两条管道。输出只能供协议解析，绝不直接回显。 */
record ChildProcess(int code, String out, String err) {
    /** 启动后即存在业务提交可能；超时、中断及协议损坏都不推断未提交。 */
    static ChildProcess run(ProcessBuilder builder, byte[] input, int seconds) throws IOException {
        Process child = builder.start();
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
            if (!child.waitFor(seconds, TimeUnit.SECONDS)) return null;
            writer.get(2, TimeUnit.SECONDS);
            return new ChildProcess(child.exitValue(), stdout.get(2, TimeUnit.SECONDS), stderr.get(2, TimeUnit.SECONDS));
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            return null;
        } catch (java.util.concurrent.ExecutionException | java.util.concurrent.TimeoutException e) {
            return null;
        } finally {
            if (child.isAlive()) stop(child);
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
                    throw new IOException();
                }
                buffer.write(chunk, 0, count);
            }
            return UTF_8.newDecoder().decode(ByteBuffer.wrap(buffer.toByteArray())).toString();
        }
    }
}
