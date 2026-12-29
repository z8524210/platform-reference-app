-- L3 商品和仓库 · MySQL 8.4 · SD01 逻辑删除字段增量。
-- 仅用于 2026-12-28 未含 deleted 的 UX-R3 后 V001 基线。停写并备份后执行一次，首错停止。

ALTER TABLE reference_product
    ADD COLUMN deleted TINYINT NOT NULL DEFAULT 0 COMMENT '逻辑删除标记，本表不开放删除，固定为 0' AFTER update_by,
    ADD CONSTRAINT ck_reference_product_deleted CHECK (deleted = 0);

ALTER TABLE reference_warehouse
    ADD COLUMN deleted TINYINT NOT NULL DEFAULT 0 COMMENT '逻辑删除标记，本表不开放删除，固定为 0' AFTER update_by,
    ADD CONSTRAINT ck_reference_warehouse_deleted CHECK (deleted = 0);
