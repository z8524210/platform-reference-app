import config from "./layout.json";

/** 布局偏好随本地构建加载，模板无需向外部配置服务发起请求。 */
export const getConfig = () => config;
export const responsiveStorageNameSpace = () => config.ResponsiveStorageNameSpace;
