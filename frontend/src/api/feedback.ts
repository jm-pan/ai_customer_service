import { getAuthHeaders, requestJson } from './client';

export type FeedbackCreateRequest = {
  message_id: number;
  rating: 'like' | 'dislike';
  comment?: string | null;
};

export type FeedbackResponse = {
  feedback_id: number | null;
  message_id: number;
  rating: 'like' | 'dislike' | null;
  status: 'created' | 'updated' | 'deleted';
};

/**
 * 提交用户对 AI 回复的反馈。
 *
 * @param baseUrl 后端基础地址。
 * @param token 当前登录令牌。
 * @param payload 反馈请求体。
 * @returns 反馈最终状态。
 */
export async function submitFeedback(
  baseUrl: string,
  token: string | null,
  payload: FeedbackCreateRequest,
): Promise<FeedbackResponse> {
  return requestJson<FeedbackResponse>(`${baseUrl}/api/v1/feedback`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      ...getAuthHeaders(token),
    },
    body: JSON.stringify(payload),
  });
}
