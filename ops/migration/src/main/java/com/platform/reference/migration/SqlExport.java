package com.platform.reference.migration;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.FileAlreadyExistsException;
import java.nio.file.FileSystems;
import java.nio.file.Files;
import java.nio.file.LinkOption;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;
import java.nio.file.attribute.PosixFilePermissions;
import java.nio.file.attribute.UserPrincipal;
import java.util.Locale;

/** 仅使用共享清单中已校验的内存字节生成 DBA 交付目录，整个路径无需数据库设置。 */
final class SqlExport {
    private static final String GUIDE = """
            ## 执行前核对

            适用于 MySQL 8.4.x。此包保存应用各版本的原始 SQL。已有库需要先核对实际结构、版本和数据，
            此包无法生成针对现有数据库的差异脚本。先核实目标 schema、备份及恢复方案，审核迁移窗口和执行人。
            请使用独立部署账号，按下列原始 SQL 涉及的目标表核准 DDL 与数据变更权限。检查既有对象需要目标库 SELECT。
            业务运行账号和迁移账号应分别管理。

            """;

    /** 写入指定的新目录；输出完成前保留 INCOMPLETE 标志。父目录须为部署人员控制的真实目录。 */
    static void write(MigrationPlan plan, Path output) throws IOException {
        for (Path part : output) {
            if (part.toString().equals("..")) {
                throw new IllegalArgumentException("输出路径不能包含 ..");
            }
        }
        Path root = output.toAbsolutePath().normalize();
        Path parent = root.getParent();
        if (parent == null) {
            throw new IllegalArgumentException("输出必须是已存在父目录下的全新子目录");
        }
        verifyParents(parent);
        try {
            createPrivateDirectory(root);
        } catch (FileAlreadyExistsException e) {
            throw new IllegalArgumentException("输出目标已存在，请指定全新目录");
        }
        Path marker = root.resolve("INCOMPLETE");
        writeText(marker, "导出尚未完成。请勿交付或执行此目录中的文件。\n");
        var readme = new StringBuilder("# 原始版本化 SQL 交付说明\n\n应用版本 ").append(plan.appVersion())
                .append("，平台版本 ").append(plan.platformVersion()).append("。\n\n");
        var manifest = new StringBuilder("app.version=").append(plan.appVersion()).append("\nplatform.version=")
                .append(plan.platformVersion()).append("\nmodules=")
                .append(String.join(",", plan.modules().stream().map(MigrationPlan.Module::name).toList()))
                .append("\nmodule\thistory\tsource\tresource\toutput\tversion\tsha256\n");
        var checksums = new StringBuilder();
        if (plan.modules().isEmpty()) {
            readme.append("当前应用没有需要导出的正式 SQL。无需执行数据库操作。\n");
        } else {
            readme.append(GUIDE).append("""
                    ## 执行顺序

                    全新空库应满足下列模块各自的前置条件并确认保留名称无冲突。
                    先核对 manifest.txt 中来源，再在本目录执行 `shasum -a 256 -c checksums.sha256`
                    （Linux 也可用 `sha256sum -c checksums.sha256`）。按列出顺序在选定 schema 的 Navicat
                    中逐个运行 SQL 文件，或在 mysql 客户端中逐个使用 SOURCE。每个文件执行后核对结果。
                    存量库只执行经结构、数据和历史审核确认的待执行版本，禁止整包重放。

                    """);
        }
        int index = 0;
        for (var module : plan.modules()) {
            String dirname = String.format(Locale.ROOT, "%02d-%s", ++index, module.name());
            Path moduleDir = root.resolve(dirname);
            createPrivateDirectory(moduleDir);
            readme.append("### ").append(dirname).append("\n\n前置模块：")
                    .append(module.requires().isEmpty() ? "无" : String.join(", ", module.requires()))
                    .append("。Flyway 历史表：`").append(module.history()).append("`。\n\n");
            if ("user".equals(module.name())) {
                readme.append("User V1、V2 需在其目标表上授予 CREATE、ALTER、INSERT、REFERENCES。\n\n");
            }
            int order = 0;
            for (var script : module.scripts()) {
                String relative = dirname + "/" + script.filename();
                Files.write(moduleDir.resolve(script.filename()), script.bytes(), StandardOpenOption.CREATE_NEW);
                readme.append(++order).append(". `").append(relative).append("`\n");
                manifest.append(module.name()).append('\t').append(module.history()).append('\t')
                        .append(module.source()).append('\t').append(module.location()).append('/')
                        .append(script.filename()).append('\t').append(relative).append('\t')
                        .append(script.version()).append('\t').append(script.sha256()).append('\n');
                checksums.append(script.sha256()).append("  ").append(relative).append('\n');
            }
            readme.append('\n');
        }
        if (!plan.modules().isEmpty()) {
            readme.append("""
                ## 失败处理与版本管理

                一旦执行错误，立即停止后续文件，保留报错、文件摘要及实际结构和数据，交 DBA 审核恢复。
                MySQL DDL 可能已部分提交，请勿盲目重试。手动执行不会记录 Flyway 历史。切换到 Flyway
                须先核实结构、数据及版本，并取得明确的迁移基线审核。请勿补造历史或自动 repair。
                """);
        }
        writeText(root.resolve("checksums.sha256"), checksums);
        writeText(root.resolve("manifest.txt"), manifest);
        writeText(root.resolve("README.md"), readme);
        Files.delete(marker);
        System.out.println(plan.modules().isEmpty() ? "当前应用没有需要导出的正式 SQL，已生成交付说明。"
                : "SQL 导出完成，模块数=" + plan.modules().size());
    }

    /**
     * 从根向下建立信任：每一级须由系统或当前账号拥有，其他账号不能替换下一组件。
     * sticky 共享目录允许新建，但只有目录或条目的所有者能移走下一组件。目标目录本身原子独占创建。
     */
    private static void verifyParents(Path parent) throws IOException {
        Path current = parent.getRoot();
        UserPrincipal system = Files.getOwner(current);
        UserPrincipal caller = FileSystems.getDefault().getUserPrincipalLookupService()
                .lookupPrincipalByName(System.getProperty("user.name"));
        for (Path part : parent) {
            current = current.resolve(part);
            var attributes = Files.readAttributes(current, "unix:mode,owner,isDirectory", LinkOption.NOFOLLOW_LINKS);
            int mode = (int) attributes.get("mode");
            Object owner = attributes.get("owner");
            if (!Boolean.TRUE.equals(attributes.get("isDirectory")) || !(owner.equals(system) || owner.equals(caller))
                    || ((mode & 0022) != 0 && (mode & 01000) == 0)) {
                throw new IllegalArgumentException("输出父目录经过链接或其他账号可替换的目录，请使用可信的真实目录");
            }
        }
    }

    /** 目标必须原先不存在，目录创建时仅授权当前用户，防止其他账号植入文件或链接。 */
    private static void createPrivateDirectory(Path directory) throws IOException {
        Files.createDirectory(directory, PosixFilePermissions.asFileAttribute(PosixFilePermissions.fromString("rwx------")));
    }

    /** 所有交付说明使用 UTF-8 和独占新建。原始 SQL 经独立的字节写入路径保存。 */
    private static void writeText(Path path, CharSequence text) throws IOException {
        Files.writeString(path, text, StandardCharsets.UTF_8, StandardOpenOption.CREATE_NEW);
    }

    /** 工具类无需实例。 */
    private SqlExport() {}
}
