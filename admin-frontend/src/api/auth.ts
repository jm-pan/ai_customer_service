import { getAuthHeaders, requestJson } from './client';

export type LoginRequest = {
  email?: string;
  phone?: string;
  password: string;
};

export type RegisterRequest = LoginRequest & {
  nickname: string;
};

export type TokenResponse = {
  token: string;
  expires_in: number;
};

export type CurrentUser = {
  id: number;
  email: string | null;
  phone: string | null;
  nickname: string;
  role: string;
  status: string;
};

/**
 * 调用后端登录接口。
 *
 * @param baseUrl 后端基础地址。
 * @param payload 登录请求体。
 * @returns 登录成功后的令牌信息。
 */
export async function login(baseUrl: string, payload: LoginRequest): Promise<TokenResponse> {
  return requestJson<TokenResponse>(`${baseUrl}/api/v1/auth/login`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
    },
    body: JSON.stringify(payload),
  });
}

/**
 * 调用后端注册接口，主要用于本地演示账号兜底创建。
 *
 * @param baseUrl 后端基础地址。
 * @param payload 注册请求体。
 * @returns 注册成功后的令牌信息。
 */
export async function register(baseUrl: string, payload: RegisterRequest): Promise<TokenResponse> {
  return requestJson<TokenResponse>(`${baseUrl}/api/v1/auth/register`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
    },
    body: JSON.stringify(payload),
  });
}

/**
 * 查询当前登录用户信息。
 *
 * @param baseUrl 后端基础地址。
 * @param token 当前登录令牌。
 * @returns 当前登录用户资料。
 */
export async function fetchCurrentUser(baseUrl: string, token: string | null): Promise<CurrentUser> {
  return requestJson<CurrentUser>(`${baseUrl}/api/v1/auth/me`, {
    headers: {
      ...getAuthHeaders(token),
    },
  });
}
