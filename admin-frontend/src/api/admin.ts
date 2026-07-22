import { getAuthHeaders, requestJson } from './client';

export type AdminMetricSummary = {
  user_count: number;
  session_count: number;
  message_count: number;
  feedback_count: number;
};

export type AdminFeedbackSummary = {
  total_count: number;
  like_count: number;
  dislike_count: number;
  dislike_rate: number;
};

export type AdminUsageTrendItem = {
  usage_date: string;
  question_count: number;
};

export type AdminSessionListItem = {
  id: number;
  title: string;
  user_id: number;
  user_nickname: string;
  user_identifier: string;
  message_count: number;
  last_user_message: string | null;
  last_assistant_message: string | null;
  created_at: string;
  last_message_at: string | null;
};

export type AdminSessionMessageItem = {
  id: number;
  role: 'user' | 'assistant' | 'system';
  content: string;
  intent?: string | null;
  intent_confidence?: number | null;
  intent_detail?: string | null;
  retrieval_status?: string | null;
  latency_ms?: number | null;
  created_at: string;
};

export type AdminSessionDetailResponse = {
  id: number;
  title: string;
  user_id: number;
  user_nickname: string;
  user_identifier: string;
  created_at: string;
  last_message_at: string | null;
  messages: AdminSessionMessageItem[];
};

export type AdminFeedbackItem = {
  id: number;
  message_id: number;
  user_id: number;
  user_nickname: string;
  rating: 'like' | 'dislike';
  comment: string | null;
  message_excerpt: string;
  created_at: string;
};

export type AdminSessionListResponse = {
  items: AdminSessionListItem[];
  page: number;
  page_size: number;
  total: number;
};

export type AdminDashboardResponse = {
  metrics: AdminMetricSummary;
  feedback_summary: AdminFeedbackSummary;
  usage_trend: AdminUsageTrendItem[];
  recent_sessions: AdminSessionListItem[];
  recent_feedbacks: AdminFeedbackItem[];
};

/**
 * 查询管理后台概览数据。
 *
 * @param baseUrl 后端基础地址。
 * @param token 当前登录令牌。
 * @returns 管理后台概览数据。
 */
export async function fetchAdminDashboard(baseUrl: string, token: string | null): Promise<AdminDashboardResponse> {
  return requestJson<AdminDashboardResponse>(`${baseUrl}/api/v1/admin/dashboard`, {
    headers: {
      ...getAuthHeaders(token),
    },
  });
}

/**
 * 查询全量会话分页列表。
 *
 * @param baseUrl 后端基础地址。
 * @param token 当前登录令牌。
 * @param page 页码。
 * @param pageSize 每页条数。
 * @returns 会话分页数据。
 */
export async function fetchAdminSessions(
  baseUrl: string,
  token: string | null,
  page = 1,
  pageSize = 50,
): Promise<AdminSessionListResponse> {
  const params = new URLSearchParams({
    page: String(page),
    page_size: String(pageSize),
  });
  return requestJson<AdminSessionListResponse>(`${baseUrl}/api/v1/admin/sessions?${params.toString()}`, {
    headers: {
      ...getAuthHeaders(token),
    },
  });
}

/**
 * 查询管理后台会话详情。
 *
 * @param baseUrl 后端基础地址。
 * @param token 当前登录令牌。
 * @param sessionId 会话 ID。
 * @returns 任意用户会话详情。
 */
export async function fetchAdminSessionDetail(
  baseUrl: string,
  token: string | null,
  sessionId: number,
): Promise<AdminSessionDetailResponse> {
  return requestJson<AdminSessionDetailResponse>(`${baseUrl}/api/v1/admin/sessions/${sessionId}`, {
    headers: {
      ...getAuthHeaders(token),
    },
  });
}
