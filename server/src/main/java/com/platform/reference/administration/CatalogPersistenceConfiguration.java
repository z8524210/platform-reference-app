package com.platform.reference.administration;

import org.mybatis.spring.annotation.MapperScan;
import org.springframework.boot.autoconfigure.condition.ConditionalOnWebApplication;
import org.springframework.context.annotation.Configuration;

/** 仅在 Web 应用注册 L3 基础资料 Mapper，不把业务服务或平台内部接口交给扫描器。 */
@Configuration(proxyBeanMethods = false)
@ConditionalOnWebApplication(type = ConditionalOnWebApplication.Type.SERVLET)
@MapperScan({"com.platform.reference.product.mapper", "com.platform.reference.warehouse.mapper"})
class CatalogPersistenceConfiguration {}
