-- 参考应用已执行 SD01__add_audited_deleted.sql 后，移除原固定禁删约束并更新字段说明。停写并备份，首错停止。

ALTER TABLE reference_product
    DROP CHECK ck_reference_product_deleted,
    MODIFY COLUMN deleted TINYINT NOT NULL DEFAULT 0 COMMENT '逻辑删除标记，0未删除，1已删除';

ALTER TABLE reference_warehouse
    DROP CHECK ck_reference_warehouse_deleted,
    MODIFY COLUMN deleted TINYINT NOT NULL DEFAULT 0 COMMENT '逻辑删除标记，0未删除，1已删除';
