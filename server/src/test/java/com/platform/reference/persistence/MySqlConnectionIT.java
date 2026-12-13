package com.platform.reference.persistence;

import java.sql.SQLException;

import com.baomidou.mybatisplus.extension.plugins.MybatisPlusInterceptor;
import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Select;
import org.apache.ibatis.session.SqlSessionFactory;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;

import static org.assertj.core.api.Assertions.assertThat;

/** 使用外部注入的运行账号连接真实 MySQL；只在明确选择此测试时执行。 */
@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.NONE,
        properties = {"platform.user.enabled=false", "platform.auth.enabled=false", "platform.permission.enabled=false",
                "platform.organization.enabled=false", "platform.capability.audit.enabled=false"})
class MySqlConnectionIT {

    @Autowired
    private SqlSessionFactory sessions;

    /** 从应用实际装配的会话工厂验证数据库类型、插件绑定和 Mapper 只读查询。 */
    @Test
    void readsFromMySqlThroughConfiguredMybatisFactory() throws SQLException {
        assertThat(sessions.getConfiguration().getInterceptors())
                .anyMatch(MybatisPlusInterceptor.class::isInstance);
        try (var session = sessions.openSession()) {
            assertThat(session.getConnection().getMetaData().getDatabaseProductName()).isEqualTo("MySQL");
            assertThat(session.getMapper(ProbeMapper.class).readOne()).isEqualTo(1);
        }
    }

    /** 测试专用 Mapper，查询常量以验证部署的数据源、驱动和 MyBatis，无需业务表。 */
    @Mapper
    interface ProbeMapper {

        /** 返回数据库执行 SELECT 1 得到的整数，连接或查询失败时由 MyBatis 抛出异常。 */
        @Select("SELECT 1")
        int readOne();
    }
}
