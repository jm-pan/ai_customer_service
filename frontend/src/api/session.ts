import { getAuthHeaders, requestJson } from './client';

export type SessionItem = {
  id: number;
  title: string;
  message_count: number;
  last_user_message: string | null;
  last_assistant_message: string | null;
  last_message_at: string | null;
};

export type SessionMessageItem = {
  id: number;
  role: 'user' | 'assistant' | 'system';
  content: string;
  intent?: string | null;
  retrieval_status: string | null;
  created_at: string;
  references: Array<{
    document_id: number;
    document_name: string;
    chunk_id: string;
    chunk_index: number;
    snippet: string;
    score: number;
  }>;
  suggestions: string[];
  feedback_rating: 'like' | 'dislike' | null;
};

export type SessionDetailResponse = {
  id: number;
  title: string;
  last_message_at: string | null;
  messages: SessionMessageItem[];
};

/**
 * 查询当前用户的会话列表。
 *
 * @param baseUrl 后端基础地址。
 * @param token 当前登录令牌。
 * @returns 会话列表。
 */
export async function fetchSessions(baseUrl: string, token: string | null): Promise<SessionItem[]> {
  const response = await requestJson<{ items: SessionItem[] }>(`${baseUrl}/api/v1/sessions`, {
    headers: {
      ...getAuthHeaders(token),
    },
  });
  return response.items;
}

/**
 * 查询指定会话的消息详情。
 *
 * @param baseUrl 后端基础地址。
 * @param token 当前登录令牌。
 * @param sessionId 会话 ID。
 * @returns 会话详情和完整消息列表。
 */
export async function fetchSessionDetail(
  baseUrl: string,
  token: string | null,
  sessionId: number,
): Promise<SessionDetailResponse> {
  return requestJson<SessionDetailResponse>(`${baseUrl}/api/v1/sessions/${sessionId}`, {
    headers: {
      ...getAuthHeaders(token),
    },
  });
}

/**
 * 创建新的聊天会话。
 *
 * @param baseUrl 后端基础地址。
 * @param token 当前登录令牌。
 * @param title 会话标题，未传时使用“新会话”。
 * @returns 创建成功后的会话 ID 和标题。
 */
export async function createSession(
  baseUrl: string,
  token: string | null,
  title = '新会话',
): Promise<{ session_id: number; title: string }> {
  return requestJson<{ session_id: number; title: string }>(`${baseUrl}/api/v1/sessions`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      ...getAuthHeaders(token),
    },
    body: JSON.stringify({ title }),
  });
}
