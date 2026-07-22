/**
 * 获取后端 API 基础地址。
 *
 * @returns 后端 API 基础地址，未配置时使用本地开发默认值。
 */
export function getApiBaseUrl(): string {
  return import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000';
}

/**
 * 获取用户端登录页地址。
 *
 * @returns 用户端登录页地址，未配置时使用本地开发默认值。
 */
export function getUserFrontendLoginUrl(): string {
  return import.meta.env.VITE_USER_FRONTEND_LOGIN_URL || 'http://127.0.0.1:5173/login';
}
