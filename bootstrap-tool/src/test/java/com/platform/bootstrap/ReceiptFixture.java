package com.platform.bootstrap;

import java.io.OutputStream;
import java.io.PrintStream;
import java.nio.file.Files;
import java.nio.file.Path;

/** 仅在隔离副本中替换启动器，记录 PID 供中断验证，屏蔽标准输出模拟提交后回执丢失。 */
public class ReceiptFixture {
    public static void main(String[] args) throws Exception {
        Path work = Path.of(System.getenv("REFERENCE_DEPLOYMENT_DIR")).getParent();
        Files.writeString(work.resolve("child"), Long.toString(ProcessHandle.current().pid()));
        System.setOut(new PrintStream(OutputStream.nullOutputStream()));
        Class.forName("org.springframework.boot.loader.launch.JarLauncher")
                .getMethod("main", String[].class).invoke(null, (Object) args);
    }
}
