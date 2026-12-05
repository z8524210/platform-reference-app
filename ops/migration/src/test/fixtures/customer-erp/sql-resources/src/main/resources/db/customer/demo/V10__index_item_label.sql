-- ERP 客户测试夹具：为按标签查找客户记录建立索引。
CREATE INDEX idx_demo_business_label ON demo_business_item (label);
