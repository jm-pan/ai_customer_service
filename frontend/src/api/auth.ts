import { getAuthHeaders, requestJson } from './client';

export type LoginRequest = {
  email?: string | null;
  phone?: string | null;
  password: string;
};

export type RegisterRequest = {
  email?: string | null;
  phone?: string | null;
  password: string;
  nickname: string;
};

export type TokenResponse = {
  token: string;
  expires_in: number;
};

export type PasswordResetRequest = {
  email?: string | null;
  phone?: string | null;
};

export type PasswordResetRequestResponse = {
  message: string;
  reset_token: string | null;
  expires_in: number;
};

export type PasswordResetConfirmRequest = {
  reset_token: string;
  new_password: string;
};

export type ChangePasswordRequest = {
  current_password: string;
  new_password: string;
};

export type PasswordOperationResponse = {
  message: string;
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
 * 调用后端注册接口。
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

/**
 * 申请密码重置令牌。
 *
 * @param baseUrl 后端基础地址。
 * @param payload 找回密码请求体。
 * @returns 找回密码处理结果；本地开发环境会返回重置令牌。
 */
export async function requestPasswordReset(
  baseUrl: string,
  payload: PasswordResetRequest,
): Promise<PasswordResetRequestResponse> {
  return requestJson<PasswordResetRequestResponse>(`${baseUrl}/api/v1/auth/forgot-password`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
    },
    body: JSON.stringify(payload),
  });
}

/**
 * 使用重置令牌设置新密码。
 *
 * @param baseUrl 后端基础地址。
 * @param payload 重置密码请求体。
 * @returns 密码重置结果。
 */
export async function resetPassword(
  baseUrl: string,
  payload: PasswordResetConfirmRequest,
): Promise<PasswordOperationResponse> {
  return requestJson<PasswordOperationResponse>(`${baseUrl}/api/v1/auth/reset-password`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
    },
    body: JSON.stringify(payload),
  });
}

/**
 * 修改当前登录用户密码。
 *
 * @param baseUrl 后端基础地址。
 * @param token 当前登录令牌。
 * @param payload 修改密码请求体。
 * @returns 密码修改结果。
 */
export async function changePassword(
  baseUrl: string,
  token: string | null,
  payload: ChangePasswordRequest,
): Promise<PasswordOperationResponse> {
  return requestJson<PasswordOperationResponse>(`${baseUrl}/api/v1/auth/change-password`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      ...getAuthHeaders(token),
    },
    body: JSON.stringify(payload),
  });
}
