export class ApiError extends Error {
  status: number;
  detail: unknown;

  /**
   * 构造 API 请求错误。
   *
   * @param message 展示给调用方的错误消息。
   * @param status HTTP 状态码。
   * @param detail 后端返回的原始错误详情。
   */
  constructor(message: string, status: number, detail: unknown) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.detail = detail;
  }
}

/**
 * 发送 JSON 请求并解析响应。
 *
 * @param input 请求地址或 Request 对象。
 * @param init fetch 初始化配置。
 * @returns 后端返回的 JSON 数据。
 */
export async function requestJson<T>(input: RequestInfo | URL, init?: RequestInit): Promise<T> {
  const response = await fetch(input, init);
  if (!response.ok) {
    const { message, detail } = await readErrorMessage(response);
    throw new ApiError(message, response.status, detail);
  }
  return (await response.json()) as T;
}

/**
 * 生成鉴权请求头。
 *
 * @param token 当前登录令牌，为空时返回空请求头。
 * @returns 可直接合并到 fetch headers 的鉴权头。
 */
export function getAuthHeaders(token: string | null): HeadersInit {
  return token ? { Authorization: `Bearer ${token}` } : {};
}

/**
 * 读取后端错误响应中的可展示消息。
 *
 * @param response 非 2xx 的 fetch 响应。
 * @returns 规范化后的错误消息和原始详情。
 */
async function readErrorMessage(response: Response): Promise<{ message: string; detail: unknown }> {
  try {
    const data = (await response.json()) as { detail?: unknown; message?: unknown };
    const detail = data.detail ?? data.message;
    if (typeof detail === 'string') {
      return { message: detail, detail };
    }
    return { message: `请求失败：${response.status}`, detail };
  } catch {
    return { message: `请求失败：${response.status}`, detail: null };
  }
}
