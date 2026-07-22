const DEFAULT_API_BASE_URL = 'http://localhost:8000';
const DEFAULT_ADMIN_FRONTEND_LOGIN_URL = 'http://127.0.0.1:5174/login';

/**
 * 读取后端 API 基础地址。
 *
 * 返回:
 *     优先使用 Vite 环境变量中的地址；未配置时回退到本地 FastAPI 默认端口。
 */
export function getApiBaseUrl(): string {
  const configuredBaseUrl = import.meta.env.VITE_API_BASE_URL as string | undefined;
  return (configuredBaseUrl || DEFAULT_API_BASE_URL).replace(/\/$/, '');
}

/**
 * 读取管理后台登录页地址。
 *
 * 返回:
 *     优先使用 Vite 环境变量；未配置时回退到本地独立后台默认登录页。
 */
export function getAdminFrontendLoginUrl(): string {
  const configuredUrl = import.meta.env.VITE_ADMIN_FRONTEND_LOGIN_URL as string | undefined;
  return configuredUrl || DEFAULT_ADMIN_FRONTEND_LOGIN_URL;
}
