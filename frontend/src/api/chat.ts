import { getAuthHeaders } from './client';

export type ChatReference = {
  document_id: number;
  document_name: string;
  chunk_id: string;
  chunk_index: number;
  snippet: string;
  score: number;
};

export type ChatStreamHandlers = {
  onIntent?: (messageId: number, intent: string) => void;
  onDelta: (delta: string, messageId?: number) => void;
  onReferences: (references: ChatReference[], messageId?: number) => void;
  onSuggestions?: (suggestions: string[], messageId?: number) => void;
  onDone: () => void;
  onError: (message: string, messageId?: number) => void;
};

/**
 * 通过 fetch 读取 `text/event-stream`，以兼容 POST 请求的 SSE 流式问答。
 *
 * 说明：
 * 这里仍然使用 SSE 事件格式，只是客户端不用 EventSource，而是通过 fetch 读取流数据并解析 SSE 协议。
 * 这种方式保留了 SSE 的服务端推送语义，也能满足后端 `POST /chat/stream` 的接口设计。
 *
 * @param baseUrl 后端基础地址。
 * @param token 登录令牌。
 * @param sessionId 会话 ID。
 * @param question 用户问题。
 * @param handlers 流式事件回调。
 * @returns 用于中止请求的清理函数。
 */
export function connectChatStream(
  baseUrl: string,
  token: string | null,
  sessionId: number,
  question: string,
  handlers: ChatStreamHandlers,
): () => void {
  const abortController = new AbortController();

  void (async () => {
    try {
      const response = await fetch(`${baseUrl}/api/v1/chat/stream`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          ...getAuthHeaders(token),
        },
        body: JSON.stringify({ session_id: sessionId, question }),
        signal: abortController.signal,
      });

      if (!response.ok || !response.body) {
        throw new Error(await readStreamError(response));
      }

      const reader = response.body.getReader();
      const decoder = new TextDecoder('utf-8');
      let buffer = '';

      while (true) {
        const { done, value } = await reader.read();
        if (done) {
          break;
        }

        buffer += decoder.decode(value, { stream: true });
        const events = buffer.split('\n\n');
        buffer = events.pop() ?? '';

        for (const rawEvent of events) {
          const parsed = parseSseEvent(rawEvent);
          if (!parsed) {
            continue;
          }

          if (parsed.event === 'answer.delta') {
            const data = parsed.data as { delta?: string; message_id?: number };
            handlers.onDelta(data.delta ?? '', data.message_id);
          }

          if (parsed.event === 'question.intent') {
            const data = parsed.data as { message_id?: number; intent?: string };
            if (typeof data.message_id === 'number' && typeof data.intent === 'string') {
              handlers.onIntent?.(data.message_id, data.intent);
            }
          }

          if (parsed.event === 'answer.references') {
            const data = parsed.data as { message_id?: number; references?: ChatReference[] };
            handlers.onReferences(data.references ?? [], data.message_id);
          }

          if (parsed.event === 'answer.suggestions') {
            const data = parsed.data as { message_id?: number; suggestions?: string[] };
            handlers.onSuggestions?.(data.suggestions ?? [], data.message_id);
          }

          if (parsed.event === 'answer.done') {
            handlers.onDone();
          }

          if (parsed.event === 'answer.error') {
            const data = parsed.data as { message?: string; message_id?: number };
            handlers.onError(data.message ?? '流式连接失败', data.message_id);
          }
        }
      }
    } catch (error: unknown) {
      if (error instanceof DOMException && error.name === 'AbortError') {
        return;
      }
      handlers.onError(error instanceof Error ? error.message : '请求失败');
    }
  })();

  return () => abortController.abort();
}

/**
 * 解析单个 SSE 事件块。
 *
 * @param rawEvent 原始事件块文本。
 * @returns 解析后的事件对象；若格式不正确则返回 null。
 */
function parseSseEvent(rawEvent: string): { event: string; data: unknown } | null {
  const lines = rawEvent.split(/\r?\n/);
  const eventLine = lines.find((line) => line.startsWith('event: '));
  const dataLines = lines.filter((line) => line.startsWith('data: '));

  if (!eventLine || dataLines.length === 0) {
    return null;
  }

  const event = eventLine.slice('event: '.length).trim();
  const dataText = dataLines.map((line) => line.slice('data: '.length)).join('\n').trim();

  try {
    return {
      event,
      data: JSON.parse(dataText),
    };
  } catch {
    return null;
  }
}

/**
 * 从流式接口失败响应中提取错误消息。
 *
 * @param response 后端返回的非成功响应。
 * @returns 可展示给用户的错误消息。
 */
async function readStreamError(response: Response): Promise<string> {
  try {
    const data = (await response.json()) as { detail?: unknown; message?: unknown };
    const detail = data.detail ?? data.message;
    return typeof detail === 'string' ? detail : `请求失败：${response.status}`;
  } catch {
    return `请求失败：${response.status}`;
  }
}
