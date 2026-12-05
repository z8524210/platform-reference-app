-- ERP 客户测试夹具：新增可空标签，兼容已有业务记录。
ALTER TABLE demo_business_item ADD COLUMN label VARCHAR(32) NULL COMMENT '客户记录标签';
