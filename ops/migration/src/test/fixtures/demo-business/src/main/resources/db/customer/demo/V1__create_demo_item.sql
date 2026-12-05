-- 客户测试业务的独立 V1。新建自有记录表并保留一条初始化记录。
CREATE TABLE demo_business_item (
    id INT NOT NULL COMMENT '客户测试记录编号',
    PRIMARY KEY (id)
) ENGINE=InnoDB COMMENT='客户独立迁移验收记录';

INSERT INTO demo_business_item (id) VALUES (1);
