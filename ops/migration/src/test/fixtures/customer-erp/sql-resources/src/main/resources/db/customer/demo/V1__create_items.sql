-- ERP 客户测试夹具：创建客户自有记录表及首条记录，供后续升级验证数据保留。
CREATE TABLE demo_business_item (
    id INT NOT NULL COMMENT '客户记录编号',
    PRIMARY KEY (id)
) ENGINE=InnoDB COMMENT='客户业务记录';
INSERT INTO demo_business_item (id) VALUES (1);
