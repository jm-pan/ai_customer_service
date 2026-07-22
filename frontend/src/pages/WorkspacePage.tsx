import {
  BookOpen,
  Bot,
  History,
  LogOut,
  MessageSquareText,
  PanelLeftClose,
  PanelLeftOpen,
  PanelRightClose,
  PanelRightOpen,
  Plus,
  Search,
  Send,
  ThumbsDown,
  ThumbsUp,
  UserRound,
} from 'lucide-react';
import { useEffect, useMemo, useRef, useState, type KeyboardEvent } from 'react';

import { connectChatStream, type ChatReference } from '../api/chat';
import { submitFeedback } from '../api/feedback';
import { createSession, fetchSessionDetail, fetchSessions, type SessionItem } from '../api/session';
import { getApiBaseUrl } from '../config';
import type { CurrentUser } from '../api/auth';
import type { ChatMessage } from '../types/chat';
import { KnowledgePage } from './KnowledgePage';

const API_BASE_URL = getApiBaseUrl();

type WorkspaceSection = 'chat' | 'knowledge';

type WorkspacePageProps = {
  token: string;
  user: CurrentUser;
  onLogout: () => void;
};

/**
 * 用户端工作台页面。
 *
 * @param props.token 当前登录令牌。
 * @param props.user 当前登录用户。
 * @param props.onLogout 退出登录回调。
 * @returns ChatGPT 风格的客服工作台页面。
 */
export function WorkspacePage({ token, user, onLogout }: WorkspacePageProps) {
  const [activeSection, setActiveSection] = useState<WorkspaceSection>('chat');
  const [isSidebarCollapsed, setIsSidebarCollapsed] = useState(false);
  const [sessions, setSessions] = useState<SessionItem[]>([]);
  const [sessionSearch, setSessionSearch] = useState('');
  const [selectedSessionId, setSelectedSessionId] = useState<number | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [question, setQuestion] = useState('');
  const [isSending, setIsSending] = useState(false);
  const [streamingMessageId, setStreamingMessageId] = useState<number | null>(null);
  const [feedbackMessage, setFeedbackMessage] = useState('');
  const [feedbackBusyMessageId, setFeedbackBusyMessageId] = useState<number | null>(null);
  const [isRecentPopoverOpen, setIsRecentPopoverOpen] = useState(false);
  const [isAccountPopoverOpen, setIsAccountPopoverOpen] = useState(false);
  const [error, setError] = useState('');
  const recentPopoverAnchorRef = useRef<HTMLDivElement | null>(null);
  const recentPopoverRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    void refreshSessions();
  }, [token]);

  useEffect(() => {
    if (!isRecentPopoverOpen) {
      return undefined;
    }

    /**
     * 鼠标离开最近聊天按钮和弹层后自动关闭弹层。
     *
     * @param event 页面级鼠标移动事件。
     * @returns 无返回值。
     */
    function handleDocumentMouseMove(event: MouseEvent) {
      const target = event.target;
      if (!(target instanceof Node)) {
        return;
      }
      if (recentPopoverAnchorRef.current?.contains(target) || recentPopoverRef.current?.contains(target)) {
        return;
      }
      setIsRecentPopoverOpen(false);
    }

    document.addEventListener('mousemove', handleDocumentMouseMove);
    return () => document.removeEventListener('mousemove', handleDocumentMouseMove);
  }, [isRecentPopoverOpen]);

  const filteredSessions = useMemo(
    () =>
      sessions.filter((session) => {
        const keyword = sessionSearch.trim().toLowerCase();
        if (!keyword) {
          return true;
        }
        const searchableText = `${session.title} ${session.last_user_message ?? ''} ${session.last_assistant_message ?? ''}`.toLowerCase();
        return searchableText.includes(keyword);
      }),
    [sessionSearch, sessions],
  );

  const latestAssistantMessageId = useMemo(() => {
    const latestAssistant = [...messages].reverse().find((message) => message.role === 'assistant');
    return latestAssistant?.id ?? null;
  }, [messages]);

  const lastAssistantReferences = useMemo(() => {
    const assistant = [...messages].reverse().find((message) => message.role === 'assistant');
    return assistant?.references ?? [];
  }, [messages]);

  const recentSessions = useMemo(() => filteredSessions.slice(0, 12), [filteredSessions]);

  const currentSessionTitle = useMemo(() => {
    if (!selectedSessionId) {
      const firstUserMessage = messages.find((message) => message.role === 'user');
      return normalizeDisplayText(firstUserMessage?.content, '新会话');
    }
    const selectedSession = sessions.find((session) => session.id === selectedSessionId);
    return normalizeDisplayText(selectedSession?.title, '新会话');
  }, [messages, selectedSessionId, sessions]);

  /**
   * 刷新会话列表，不自动切换当前会话。
   *
   * 返回:
   *     无返回值，函数内部负责更新侧边栏会话历史。
   */
  async function refreshSessions() {
    try {
      setError('');
      setSessions(await fetchSessions(API_BASE_URL, token));
    } catch (loadError) {
      setError(loadError instanceof Error ? loadError.message : '加载会话列表失败');
    }
  }

  /**
   * 将后端会话消息规范化为前端消息结构。
   *
   * @param sessionMessages 后端返回的会话消息。
   * @returns 前端渲染使用的消息列表。
   */
  function normalizeMessages(sessionMessages: ChatMessage[]): ChatMessage[] {
    return sessionMessages.map((message) => ({
      id: message.id,
      role: message.role,
      content: message.content,
      intent: message.intent,
      retrieval_status: message.retrieval_status,
      created_at: message.created_at,
      references: message.references ?? [],
      suggestions: message.suggestions ?? [],
      feedback_rating: message.feedback_rating ?? null,
    }));
  }

  /**
   * 根据问题生成新会话标题。
   *
   * @param rawQuestion 用户原始问题。
   * @returns 适合侧边栏展示的会话标题。
   */
  function buildSessionTitle(rawQuestion: string): string {
    const normalized = rawQuestion.replace(/\s+/g, ' ').trim();
    if (!normalized) {
      return '新会话';
    }
    return normalized.length > 22 ? `${normalized.slice(0, 22)}...` : normalized;
  }

  /**
   * 确保当前存在可发送问题的会话。
   *
   * @param currentQuestion 当前准备发送的问题。
   * @returns 可用会话 ID。
   */
  async function ensureActiveSession(currentQuestion: string): Promise<number> {
    if (selectedSessionId) {
      return selectedSessionId;
    }
    const created = await createSession(API_BASE_URL, token, buildSessionTitle(currentQuestion));
    setSelectedSessionId(created.session_id);
    setSessions((current) => [
      {
        id: created.session_id,
        title: created.title,
        message_count: 0,
        last_user_message: null,
        last_assistant_message: null,
        last_message_at: null,
      },
      ...current,
    ]);
    return created.session_id;
  }

  /**
   * 选择历史会话并加载详情。
   *
   * @param sessionId 会话 ID。
   * @returns 无返回值。
   */
  async function handleSelectSession(sessionId: number) {
    try {
      setActiveSection('chat');
      setError('');
      setSelectedSessionId(sessionId);
      const detail = await fetchSessionDetail(API_BASE_URL, token, sessionId);
      setMessages(normalizeMessages(detail.messages));
    } catch (detailError) {
      setError(detailError instanceof Error ? detailError.message : '加载会话详情失败');
    }
  }

  /**
   * 打开空白新会话界面。
   *
   * 返回:
   *     无返回值，函数内部负责清空当前对话状态。
   */
  function handleOpenNewChat() {
    setActiveSection('chat');
    setSelectedSessionId(null);
    setMessages([]);
    setQuestion('');
    setError('');
    setIsRecentPopoverOpen(false);
    setIsAccountPopoverOpen(false);
  }

  /**
   * 切换侧边栏展开状态，并关闭折叠态下的浮层。
   *
   * 返回:
   *     无返回值，函数内部负责同步侧边栏状态。
   */
  function handleToggleSidebar() {
    setIsSidebarCollapsed((current) => !current);
    setIsRecentPopoverOpen(false);
    setIsAccountPopoverOpen(false);
  }

  /**
   * 切换到知识库工作区。
   *
   * 返回:
   *     无返回值，函数内部负责关闭折叠态浮层并切换主区域。
   */
  function handleOpenKnowledge() {
    setActiveSection('knowledge');
    setIsRecentPopoverOpen(false);
    setIsAccountPopoverOpen(false);
  }

  /**
   * 从折叠态最近会话浮层中选择会话。
   *
   * @param sessionId 会话 ID。
   * @returns 无返回值，函数内部负责关闭浮层并加载会话。
   */
  async function handleSelectRecentSession(sessionId: number) {
    setIsRecentPopoverOpen(false);
    setIsAccountPopoverOpen(false);
    await handleSelectSession(sessionId);
  }

  /**
   * 判断消息是否是当前流式输出中的助手消息。
   *
   * @param message 待判断消息。
   * @param temporaryMessageId 前端临时消息 ID。
   * @param actualMessageId 后端真实消息 ID。
   * @returns 命中时返回 true。
   */
  function isStreamingAssistantMessage(message: ChatMessage, temporaryMessageId: number, actualMessageId?: number): boolean {
    return message.id === temporaryMessageId || (typeof actualMessageId === 'number' && message.id === actualMessageId);
  }

  /**
   * 更新最近一条用户消息的意图。
   *
   * @param messageId 后端持久化后的消息 ID。
   * @param intent 后端识别的意图。
   * @param userContent 本次发送的问题文本。
   * @returns 无返回值。
   */
  function updateUserMessageIntent(messageId: number, intent: string, userContent: string) {
    setMessages((current) => {
      let targetIndex = -1;
      for (let index = current.length - 1; index >= 0; index -= 1) {
        const message = current[index];
        if (message.role === 'user' && message.content === userContent) {
          targetIndex = index;
          break;
        }
      }
      if (targetIndex < 0) {
        return current;
      }
      return current.map((message, index) => (index === targetIndex ? { ...message, id: messageId, intent } : message));
    });
  }

  /**
   * 发送问题并接收流式回答。
   *
   * 返回:
   *     无返回值，函数内部负责创建会话、追加消息、处理 SSE 事件和刷新会话摘要。
   */
  async function handleSendQuestion() {
    const userContent = question.trim();
    if (!userContent || isSending) {
      return;
    }

    let activeSessionId: number;
    try {
      activeSessionId = await ensureActiveSession(userContent);
    } catch (sessionError) {
      setError(sessionError instanceof Error ? sessionError.message : '创建会话失败');
      return;
    }

    setError('');
    setFeedbackMessage('');
    setIsSending(true);
    const userMessage: ChatMessage = {
      id: Date.now(),
      role: 'user',
      content: userContent,
      intent: null,
      retrieval_status: null,
      created_at: new Date().toISOString(),
      references: [],
      suggestions: [],
      feedback_rating: null,
    };
    const temporaryAssistantId = Date.now() + 1;
    setMessages((current) => [
      ...current,
      userMessage,
      {
        id: temporaryAssistantId,
        role: 'assistant',
        content: '',
        retrieval_status: 'hit',
        created_at: new Date().toISOString(),
        references: [],
        suggestions: [],
        feedback_rating: null,
      },
    ]);
    setQuestion('');
    setStreamingMessageId(temporaryAssistantId);

    connectChatStream(API_BASE_URL, token, activeSessionId, userContent, {
      onIntent: (messageId, intent) => {
        updateUserMessageIntent(messageId, intent, userContent);
      },
      onDelta: (delta, messageId) => {
        if (typeof messageId === 'number') {
          setStreamingMessageId(messageId);
        }
        setMessages((current) =>
          current.map((message) =>
            isStreamingAssistantMessage(message, temporaryAssistantId, messageId)
              ? {
                  ...message,
                  id: messageId ?? message.id,
                  content: `${message.content}${delta}`,
                }
              : message,
          ),
        );
      },
      onReferences: (references: ChatReference[], messageId) => {
        setMessages((current) =>
          current.map((message) =>
            isStreamingAssistantMessage(message, temporaryAssistantId, messageId)
              ? {
                  ...message,
                  id: messageId ?? message.id,
                  references,
                }
              : message,
          ),
        );
      },
      onSuggestions: (suggestions, messageId) => {
        setMessages((current) =>
          current.map((message) =>
            isStreamingAssistantMessage(message, temporaryAssistantId, messageId)
              ? {
                  ...message,
                  id: messageId ?? message.id,
                  suggestions,
                }
              : message,
          ),
        );
      },
      onDone: () => {
        setIsSending(false);
        setStreamingMessageId(null);
        void refreshSessions();
      },
      onError: (message, messageId) => {
        setMessages((current) =>
          current.map((item) =>
            isStreamingAssistantMessage(item, temporaryAssistantId, messageId)
              ? {
                  ...item,
                  id: messageId ?? item.id,
                  content: message,
                  retrieval_status: 'error',
                }
              : item,
          ),
        );
        setIsSending(false);
        setStreamingMessageId(null);
      },
    });
  }

  /**
   * 处理输入框快捷键。
   *
   * @param event 键盘事件。
   * @returns 无返回值。
   */
  function handleQuestionKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key !== 'Enter' || event.shiftKey) {
      return;
    }
    event.preventDefault();
    void handleSendQuestion();
  }

  /**
   * 将追问建议填入输入框。
   *
   * @param suggestion 被点击的追问建议。
   * @returns 无返回值。
   */
  function handleSuggestionClick(suggestion: string) {
    setQuestion(suggestion);
  }

  /**
   * 切换单条助手回复的赞踩状态。
   *
   * @param messageId 消息 ID。
   * @param rating 目标反馈类型。
   * @returns 无返回值。
   */
  async function handleFeedback(messageId: number, rating: 'like' | 'dislike') {
    try {
      setFeedbackMessage('');
      setFeedbackBusyMessageId(messageId);
      const result = await submitFeedback(API_BASE_URL, token, {
        message_id: messageId,
        rating,
        comment: null,
      });
      setMessages((current) =>
        current.map((message) =>
          message.id === messageId
            ? {
                ...message,
                feedback_rating: result.rating,
              }
            : message,
        ),
      );
      setFeedbackMessage(result.rating ? '反馈已更新' : '反馈已取消');
    } catch (feedbackError) {
      setFeedbackMessage(feedbackError instanceof Error ? feedbackError.message : '提交反馈失败');
    } finally {
      setFeedbackBusyMessageId(null);
      void refreshSessions();
    }
  }

  return (
    <main className={isSidebarCollapsed ? 'workspace-shell collapsed' : 'workspace-shell'}>
      <aside className="workspace-sidebar">
        <div className="sidebar-header">
          {isSidebarCollapsed ? (
            <button type="button" className="collapsed-brand-toggle" onClick={handleToggleSidebar} aria-label="展开边栏">
              <span className="collapsed-brand-label">AI</span>
              <PanelLeftOpen className="collapsed-brand-hover-icon" size={18} />
            </button>
          ) : (
            <>
              <div className="brand-lockup compact">
                <span className="brand-mark">AI</span>
                <span>智能客服</span>
              </div>
              <button type="button" className="icon-button" onClick={handleToggleSidebar} aria-label="收起边栏">
                <PanelLeftClose size={18} />
              </button>
            </>
          )}
        </div>

        <div className="sidebar-actions">
          <button type="button" className="sidebar-action" onClick={handleOpenNewChat} aria-label={isSidebarCollapsed ? '新建聊天' : undefined}>
            <Plus size={18} />
            {!isSidebarCollapsed ? <span>新建聊天</span> : null}
          </button>
          <button
            type="button"
            className={activeSection === 'knowledge' ? 'sidebar-action active' : 'sidebar-action'}
            onClick={handleOpenKnowledge}
            aria-label={isSidebarCollapsed ? '知识库' : undefined}
          >
            <BookOpen size={18} />
            {!isSidebarCollapsed ? <span>知识库</span> : null}
          </button>
          {isSidebarCollapsed ? (
            <div className="collapsed-popover-anchor" ref={recentPopoverAnchorRef} onMouseLeave={() => setIsRecentPopoverOpen(false)}>
              <button
                type="button"
                className="sidebar-action"
                onClick={() => {
                  setIsRecentPopoverOpen((current) => !current);
                  setIsAccountPopoverOpen(false);
                }}
                aria-label="最近聊天"
                aria-expanded={isRecentPopoverOpen}
              >
                <History size={18} />
              </button>
              {isRecentPopoverOpen ? (
                <div
                  className="collapsed-recent-popover"
                  ref={recentPopoverRef}
                  role="dialog"
                  aria-label="最近聊天列表"
                  onMouseLeave={() => setIsRecentPopoverOpen(false)}
                >
                  <strong>最近聊天</strong>
                  <div className="collapsed-recent-list">
                    {recentSessions.length === 0 ? (
                      <span className="collapsed-empty-text">暂无会话</span>
                    ) : (
                      recentSessions.map((session) => {
                        const sessionTitle = normalizeDisplayText(session.title, '新会话');
                        const sessionPreview = normalizeDisplayText(session.last_user_message || session.last_assistant_message, '暂无消息');

                        return (
                          <button key={session.id} type="button" onClick={() => void handleSelectRecentSession(session.id)} title={sessionTitle}>
                            <span>{sessionTitle}</span>
                            <small>{sessionPreview}</small>
                          </button>
                        );
                      })
                    )}
                  </div>
                </div>
              ) : null}
            </div>
          ) : null}
        </div>

        {!isSidebarCollapsed ? (
          <label className="sidebar-search">
            <Search size={16} />
            <input value={sessionSearch} onChange={(event) => setSessionSearch(event.target.value)} placeholder="搜索聊天记录" />
          </label>
        ) : null}

        {!isSidebarCollapsed ? (
          <nav className="session-history" aria-label="聊天会话">
            <span className="sidebar-section-title">最近</span>
            {filteredSessions.map((session) => {
              const sessionTitle = normalizeDisplayText(session.title, '新会话');
              const sessionPreview = normalizeDisplayText(session.last_user_message || session.last_assistant_message, '暂无消息');

              return (
                <button
                  key={session.id}
                  type="button"
                  className={selectedSessionId === session.id && activeSection === 'chat' ? 'history-item active' : 'history-item'}
                  onClick={() => void handleSelectSession(session.id)}
                  title={sessionTitle}
                >
                  <MessageSquareText size={16} />
                  <span>
                    <strong>{sessionTitle}</strong>
                    <small>{sessionPreview}</small>
                  </span>
                </button>
              );
            })}
          </nav>
        ) : null}

        <div className="sidebar-account">
          {isSidebarCollapsed ? (
            <div className="collapsed-account-shell">
              <button
                type="button"
                className="collapsed-account-button"
                onClick={() => {
                  setIsAccountPopoverOpen((current) => !current);
                  setIsRecentPopoverOpen(false);
                }}
                aria-label="账户菜单"
                aria-expanded={isAccountPopoverOpen}
              >
                <UserRound size={17} />
              </button>
              {isAccountPopoverOpen ? (
                <div className="collapsed-account-popover" role="dialog" aria-label="账户信息">
                  <strong>{user.nickname}</strong>
                  <span>{user.email || user.phone || `用户 ${user.id}`}</span>
                  <button type="button" onClick={onLogout}>
                    <LogOut size={15} />
                    退出登录
                  </button>
                </div>
              ) : null}
            </div>
          ) : (
            <>
              <div className="account-avatar">
                <UserRound size={16} />
              </div>
              <div>
                <strong>{user.nickname}</strong>
                <span>{user.email || user.phone || `用户 ${user.id}`}</span>
              </div>
              <button type="button" className="icon-button" onClick={onLogout} aria-label="退出登录">
                <LogOut size={16} />
              </button>
            </>
          )}
        </div>
      </aside>

      <section className="workspace-main">
        {activeSection === 'chat' ? (
          <ChatPanel
            error={error}
            feedbackMessage={feedbackMessage}
            feedbackBusyMessageId={feedbackBusyMessageId}
            isSending={isSending}
            latestAssistantMessageId={latestAssistantMessageId}
            lastAssistantReferences={lastAssistantReferences}
            messages={messages}
            question={question}
            sessionTitle={currentSessionTitle}
            streamingMessageId={streamingMessageId}
            onFeedback={handleFeedback}
            onQuestionChange={setQuestion}
            onQuestionKeyDown={handleQuestionKeyDown}
            onSendQuestion={handleSendQuestion}
            onSuggestionClick={handleSuggestionClick}
          />
        ) : (
          <KnowledgePage token={token} />
        )}
      </section>
    </main>
  );
}

const REFERENCE_DOCUMENT_LABELS: Record<string, string> = {
  'presales_product_info_guide.md': '售前咨询 · 产品信息',
  'presales_pricing_policy.txt': '售前咨询 · 价格政策',
  'presales_purchase_process_guide.pdf': '售前咨询 · 购买流程',
  'order_query_guide.md': '订单管理 · 订单查询',
  'order_modify_guide.txt': '订单管理 · 订单修改',
  'order_cancel_policy.pdf': '订单管理 · 订单取消',
  'logistics_query_guide.md': '物流配送 · 物流查询',
  'logistics_delivery_time_policy.txt': '物流配送 · 配送时效',
  'logistics_exception_troubleshooting.pdf': '物流配送 · 物流异常',
};

const REFERENCE_DOCUMENT_NAME_PATTERNS: Array<{ pattern: RegExp; displayName: string }> = [
  { pattern: /presales_product(?:_info_guide)?(?:\.\.\.)?(?:\.md)?/gi, displayName: '售前咨询 · 产品信息' },
  { pattern: /presales_pric(?:ing_policy)?(?:\.\.\.)?(?:\.txt)?/gi, displayName: '售前咨询 · 价格政策' },
  { pattern: /presales_purchase(?:_process_guide)?(?:\.\.\.)?(?:\.pdf)?/gi, displayName: '售前咨询 · 购买流程' },
  { pattern: /order_query(?:_guide)?(?:\.\.\.)?(?:\.md)?/gi, displayName: '订单管理 · 订单查询' },
  { pattern: /order_modify(?:_guide)?(?:\.\.\.)?(?:\.txt)?/gi, displayName: '订单管理 · 订单修改' },
  { pattern: /order_cancel(?:_policy)?(?:\.\.\.)?(?:\.pdf)?/gi, displayName: '订单管理 · 订单取消' },
  { pattern: /logistics_query(?:_guide)?(?:\.\.\.)?(?:\.md)?/gi, displayName: '物流配送 · 物流查询' },
  { pattern: /logistics_deliver(?:y_time_policy)?(?:\.\.\.)?(?:\.txt)?/gi, displayName: '物流配送 · 配送时效' },
  { pattern: /logistics_exception(?:_troubleshooting)?(?:\.\.\.)?(?:\.pdf)?/gi, displayName: '物流配送 · 物流异常' },
];

/**
 * 规范化前端列表展示文案，避免标题前置空格或空值破坏侧边栏排版。
 *
 * @param value 原始展示文本。
 * @param fallback 文本为空时使用的兜底文案。
 * @returns 去除多余空白后的展示文本。
 */
function normalizeDisplayText(value: string | null | undefined, fallback: string): string {
  let normalized = (value ?? '').replace(/\s+/g, ' ').trim();
  Object.entries(REFERENCE_DOCUMENT_LABELS).forEach(([documentName, displayName]) => {
    normalized = normalized.split(documentName).join(displayName);
  });
  REFERENCE_DOCUMENT_NAME_PATTERNS.forEach(({ pattern, displayName }) => {
    normalized = normalized.replace(pattern, displayName);
  });
  Object.values(REFERENCE_DOCUMENT_LABELS).forEach((displayName) => {
    normalized = normalized.split(`《${displayName}”`).join(`《${displayName}》”`);
  });
  if (/^\?{4,}/.test(normalized)) {
    return fallback;
  }
  return normalized || fallback;
}

/**
 * 将内部知识库文件名转换为用户可理解的中文业务分类。
 *
 * @param documentName 后端返回的知识库文件名。
 * @returns 中文化后的引用来源标题。
 */
function formatReferenceDocumentName(documentName: string): string {
  const normalizedName = documentName.trim();
  return REFERENCE_DOCUMENT_LABELS[normalizedName] ?? '业务知识库文档';
}

/**
 * 清洗引用片段中的 Markdown 标记和多余空白，避免把内部文档格式暴露给客服用户。
 *
 * @param snippet 后端返回的原始引用片段。
 * @returns 适合前端直接展示的片段摘要。
 */
function formatReferenceSnippet(snippet: string): string {
  return snippet
    .replace(/^#{1,6}\s*/gm, '')
    .replace(/[#`>*_]/g, '')
    .replace(/\s+/g, ' ')
    .trim();
}

/**
 * 格式化引用片段匹配度，给用户一个可读的来源排序依据。
 *
 * @param score 后端返回的相似度或置信度分数。
 * @returns 百分比形式的匹配度文案。
 */
function formatReferenceScore(score: number): string {
  if (!Number.isFinite(score)) {
    return '匹配度未知';
  }
  return `匹配度 ${Math.round(Math.max(0, Math.min(1, score)) * 100)}%`;
}

type ChatPanelProps = {
  error: string;
  feedbackMessage: string;
  feedbackBusyMessageId: number | null;
  isSending: boolean;
  latestAssistantMessageId: number | null;
  lastAssistantReferences: ChatReference[];
  messages: ChatMessage[];
  question: string;
  sessionTitle: string;
  streamingMessageId: number | null;
  onFeedback: (messageId: number, rating: 'like' | 'dislike') => Promise<void>;
  onQuestionChange: (value: string) => void;
  onQuestionKeyDown: (event: KeyboardEvent<HTMLTextAreaElement>) => void;
  onSendQuestion: () => Promise<void>;
  onSuggestionClick: (suggestion: string) => void;
};

/**
 * 聊天主面板。
 *
 * @param props 聊天消息、输入框和反馈状态。
 * @returns 聊天工作台主内容。
 */
function ChatPanel(props: ChatPanelProps) {
  const {
    error,
    feedbackMessage,
    feedbackBusyMessageId,
    isSending,
    latestAssistantMessageId,
    lastAssistantReferences,
    messages,
    question,
    sessionTitle,
    streamingMessageId,
    onFeedback,
    onQuestionChange,
    onQuestionKeyDown,
    onSendQuestion,
    onSuggestionClick,
  } = props;
  const [isReferenceDrawerOpen, setIsReferenceDrawerOpen] = useState(true);

  return (
    <div className={isReferenceDrawerOpen ? 'chatgpt-workbench reference-visible' : 'chatgpt-workbench'}>
      <button
        type="button"
        className="reference-toggle-button reference-edge-toggle"
        onClick={() => setIsReferenceDrawerOpen((current) => !current)}
        aria-label={isReferenceDrawerOpen ? '收起引用来源' : '展开引用来源'}
        title={isReferenceDrawerOpen ? '收起引用来源' : '展开引用来源'}
      >
        {isReferenceDrawerOpen ? <PanelRightClose size={17} /> : <PanelRightOpen size={17} />}
      </button>
      <header className="workspace-titlebar">
        <div>
          <span className="eyebrow">Chat Workbench</span>
          <h1>{sessionTitle}</h1>
        </div>
      </header>

      <div className={isReferenceDrawerOpen ? 'conversation-shell reference-open' : 'conversation-shell reference-closed'}>
        <section className="chat-column">
          <div className="conversation-scroll">
            {messages.length === 0 ? (
              <section className="empty-chat">
                <Bot size={32} />
                <h2>今天想咨询什么？</h2>
                <p>可以询问产品、价格、订单、物流和异常处理，系统会返回引用来源。</p>
              </section>
            ) : (
              messages.map((message) => (
                <article key={message.id} className={`conversation-message ${message.role}`}>
                  <div className="message-avatar">{message.role === 'user' ? '我' : 'AI'}</div>
                  <div className="message-bubble">
                    <div className="message-meta">
                      <strong>{message.role === 'user' ? '用户' : '客服助手'}</strong>
                      {message.role === 'user' && message.intent ? <span className="intent-badge">{message.intent}</span> : null}
                    </div>
                    <div className="message-content">{message.content || (message.id === streamingMessageId ? '正在生成回答...' : '')}</div>
                    {message.role === 'assistant' && message.id === latestAssistantMessageId && message.suggestions?.length ? (
                      <div className="suggestion-list">
                        {message.suggestions.map((suggestion) => (
                          <button
                            key={suggestion}
                            type="button"
                            className="suggestion-button"
                            onClick={() => onSuggestionClick(suggestion)}
                            disabled={isSending}
                          >
                            {suggestion}
                          </button>
                        ))}
                      </div>
                    ) : null}
                    {message.role === 'assistant' && message.retrieval_status !== 'error' && message.id > 0 ? (
                      <div className="message-actions">
                        <button
                          type="button"
                          className={message.feedback_rating === 'like' ? 'feedback-button like active' : 'feedback-button like'}
                          aria-pressed={message.feedback_rating === 'like'}
                          onClick={() => void onFeedback(message.id, 'like')}
                          disabled={feedbackBusyMessageId === message.id || isSending}
                        >
                          <ThumbsUp size={15} />
                          赞
                        </button>
                        <button
                          type="button"
                          className={message.feedback_rating === 'dislike' ? 'feedback-button dislike active' : 'feedback-button dislike'}
                          aria-pressed={message.feedback_rating === 'dislike'}
                          onClick={() => void onFeedback(message.id, 'dislike')}
                          disabled={feedbackBusyMessageId === message.id || isSending}
                        >
                          <ThumbsDown size={15} />
                          踩
                        </button>
                      </div>
                    ) : null}
                  </div>
                </article>
              ))
            )}
          </div>

          <footer className="composer-zone">
            {error ? <p className="inline-error">{error}</p> : null}
            {feedbackMessage ? <p className="inline-notice">{feedbackMessage}</p> : null}
            <div className="composer">
              <textarea
                value={question}
                onChange={(event) => onQuestionChange(event.target.value)}
                onKeyDown={onQuestionKeyDown}
                placeholder="有问题，尽管问"
              />
              <button type="button" className="send-button" onClick={() => void onSendQuestion()} disabled={isSending || !question.trim()}>
                <Send size={18} />
              </button>
            </div>
          </footer>
        </section>

        {isReferenceDrawerOpen ? (
          <aside className="reference-drawer">
            <div className="reference-drawer-header">
              <h3>引用来源</h3>
            </div>
            {lastAssistantReferences.length === 0 ? (
              <p>当前消息还没有引用来源。</p>
            ) : (
              <ul>
                {lastAssistantReferences.map((reference) => (
                  <li key={reference.chunk_id}>
                    <strong>{formatReferenceDocumentName(reference.document_name)}</strong>
                    <em>{formatReferenceScore(reference.score)}</em>
                    <span>{formatReferenceSnippet(reference.snippet)}</span>
                  </li>
                ))}
              </ul>
            )}
          </aside>
        ) : null}
      </div>
    </div>
  );
}
