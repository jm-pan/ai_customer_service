import { useEffect, useMemo, useState } from 'react';

import {
  fetchAdminDashboard,
  fetchAdminSessionDetail,
  fetchAdminSessions,
  type AdminDashboardResponse,
  type AdminSessionDetailResponse,
  type AdminSessionListItem,
} from '../api/admin';
import { getApiBaseUrl } from '../config';

const API_BASE_URL = getApiBaseUrl();

const ADMIN_DOCUMENT_LABELS: Record<string, string> = {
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

const ADMIN_DOCUMENT_NAME_PATTERNS: Array<{ pattern: RegExp; displayName: string }> = [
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

type UsageChartPoint = {
  x: number;
  y: number;
  label: string;
  shortLabel: string;
  value: number;
  tooltipX: number;
  tooltipY: number;
};

/**
 * 管理后台核心页面。
 *
 * @param props.token 当前后台登录令牌。
 * @returns 后台统计、会话审计和反馈概览。
 */
export function AdminDashboard({ token }: { token: string | null }) {
  const [dashboard, setDashboard] = useState<AdminDashboardResponse | null>(null);
  const [sessions, setSessions] = useState<AdminSessionListItem[]>([]);
  const [selectedSession, setSelectedSession] = useState<AdminSessionDetailResponse | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    void loadAdminData(token);
  }, [token]);

  const chartPoints = useMemo(() => buildChartPoints(dashboard?.usage_trend ?? []), [dashboard]);

  /**
   * 加载后台概览和会话审计数据。
   *
   * @param currentToken 当前后台登录令牌。
   * @returns 无返回值，函数内部负责刷新页面状态。
   */
  async function loadAdminData(currentToken: string | null) {
    if (!currentToken) {
      setDashboard(null);
      setSessions([]);
      setSelectedSession(null);
      return;
    }
    try {
      setIsLoading(true);
      setError('');
      const [dashboardResult, sessionResult] = await Promise.all([
        fetchAdminDashboard(API_BASE_URL, currentToken),
        fetchAdminSessions(API_BASE_URL, currentToken, 1, 50),
      ]);
      setDashboard(dashboardResult);
      setSessions(sessionResult.items);
      if (sessionResult.items.length > 0) {
        const detail = await fetchAdminSessionDetail(API_BASE_URL, currentToken, sessionResult.items[0].id);
        setSelectedSession(detail);
      } else {
        setSelectedSession(null);
      }
    } catch (loadError) {
      setError(loadError instanceof Error ? loadError.message : '加载管理后台失败');
    } finally {
      setIsLoading(false);
    }
  }

  /**
   * 选择会话并加载完整对话记录。
   *
   * @param sessionId 会话 ID。
   * @returns 无返回值。
   */
  async function handleSelectSession(sessionId: number) {
    if (!token) {
      setError('请先登录后台');
      return;
    }
    try {
      setError('');
      const detail = await fetchAdminSessionDetail(API_BASE_URL, token, sessionId);
      setSelectedSession(detail);
    } catch (selectError) {
      setError(selectError instanceof Error ? selectError.message : '加载会话详情失败');
    }
  }

  if (!token) {
    return (
      <section className="empty-state">
        <h2>请登录后台</h2>
        <p>登录后可查看会话审计、反馈统计和问答量趋势。</p>
      </section>
    );
  }

  return (
    <section className="dashboard">
      <div className="dashboard-toolbar">
        <h2>运营概览</h2>
        <button type="button" className="secondary" onClick={() => void loadAdminData(token)} disabled={isLoading}>
          {isLoading ? '刷新中...' : '刷新数据'}
        </button>
      </div>

      {error ? <p className="inline-error">{error}</p> : null}

      {dashboard ? (
        <>
          <div className="metrics">
            <MetricBlock label="用户数" value={dashboard.metrics.user_count} />
            <MetricBlock label="会话数" value={dashboard.metrics.session_count} />
            <MetricBlock label="消息数" value={dashboard.metrics.message_count} />
            <MetricBlock label="反馈数" value={dashboard.metrics.feedback_count} />
          </div>

          <section className="panel-section">
            <div className="section-heading">
              <h3>反馈统计</h3>
              <span>
                点赞 {dashboard.feedback_summary.like_count} / 点踩 {dashboard.feedback_summary.dislike_count} / 点踩率{' '}
                {formatPercent(dashboard.feedback_summary.dislike_rate)}
              </span>
            </div>
            <div className="feedback-bars" aria-label="反馈统计条形图">
              <div style={{ width: `${feedbackWidth(dashboard.feedback_summary.like_count, dashboard.feedback_summary.total_count)}%` }}>
                赞
              </div>
              <div style={{ width: `${feedbackWidth(dashboard.feedback_summary.dislike_count, dashboard.feedback_summary.total_count)}%` }}>
                踩
              </div>
            </div>
          </section>

          <section className="panel-section">
            <div className="section-heading">
              <h3>日均问答量</h3>
              <span>最近 14 天</span>
            </div>
            <svg className="usage-chart" viewBox="0 0 640 220" role="img" aria-label="每日问答量折线图">
              <polyline points={chartPoints.polyline} fill="none" stroke="#2563eb" strokeWidth="4" strokeLinecap="round" strokeLinejoin="round" />
              {chartPoints.points.map((point) => (
                <UsageChartPointMarker key={point.label} point={point} />
              ))}
              {chartPoints.points.map((point) => (
                <text key={`${point.label}-text`} x={point.x} y={204} textAnchor="middle">
                  {point.shortLabel}
                </text>
              ))}
            </svg>
          </section>
        </>
      ) : null}

      <section className="panel-section">
        <div className="section-heading">
          <h3>全量会话记录</h3>
          <span>{sessions.length} 条</span>
        </div>
        <div className="session-layout">
          <div className="session-list">
            {sessions.map((session) => (
              (() => {
                const sessionTitle = normalizeAdminDisplayText(session.title, '历史会话');
                const sessionPreview = normalizeAdminDisplayText(session.last_user_message, '暂无用户消息');

                return (
                  <button
                    key={session.id}
                    type="button"
                    className={selectedSession?.id === session.id ? 'session-row active' : 'session-row'}
                    onClick={() => void handleSelectSession(session.id)}
                    title={sessionTitle}
                  >
                    <strong>{sessionTitle}</strong>
                    <span>{normalizeAdminDisplayText(session.user_nickname, '未知用户')} · {session.message_count} 条消息</span>
                    <small title={sessionPreview}>{sessionPreview}</small>
                  </button>
                );
              })()
            ))}
          </div>
          <div className="session-detail">
            {selectedSession ? (
              <>
                <h4>{normalizeAdminDisplayText(selectedSession.title, '历史会话')}</h4>
                <p>
                  {selectedSession.user_nickname} · {selectedSession.user_identifier} · {formatDateTime(selectedSession.last_message_at)}
                </p>
                <div className="message-list">
                  {selectedSession.messages.map((message) => (
                    <article key={message.id} className={`audit-message ${message.role}`}>
                      <div>
                        <strong>{message.role}</strong>
                        {message.intent ? <span>{message.intent}</span> : null}
                        {message.retrieval_status ? <span>{message.retrieval_status}</span> : null}
                      </div>
                      <p>{message.content}</p>
                    </article>
                  ))}
                </div>
              </>
            ) : (
              <p>暂无会话详情。</p>
            )}
          </div>
        </div>
      </section>

      {dashboard?.recent_feedbacks.length ? (
        <section className="panel-section">
          <div className="section-heading">
            <h3>近期反馈</h3>
            <span>{dashboard.recent_feedbacks.length} 条</span>
          </div>
          <div className="feedback-list">
            {dashboard.recent_feedbacks.map((feedback) => (
              <article key={feedback.id}>
                <strong>{feedback.rating === 'like' ? '点赞' : '点踩'} · {feedback.user_nickname}</strong>
                <p>{feedback.comment || feedback.message_excerpt}</p>
                <small>{formatDateTime(feedback.created_at)}</small>
              </article>
            ))}
          </div>
        </section>
      ) : null}
    </section>
  );
}

/**
 * 指标块组件。
 *
 * @param props.label 指标名称。
 * @param props.value 指标数值。
 * @returns 管理后台指标块。
 */
function MetricBlock({ label, value }: { label: string; value: number }) {
  return (
    <div className="metric-block">
      <span>{label}</span>
      <strong>{value}</strong>
    </div>
  );
}

/**
 * 问答量折线图散点组件。
 *
 * @param props.point 当前散点的坐标和业务数值。
 * @returns 可鼠标悬停、键盘聚焦的 SVG 散点。
 */
function UsageChartPointMarker({ point }: { point: UsageChartPoint }) {
  return (
    <g className="usage-chart-point-group">
      <circle
        className="usage-chart-hit-area"
        cx={point.x}
        cy={point.y}
        r="14"
        tabIndex={0}
        focusable="true"
        role="img"
        aria-label={formatUsageTooltip(point)}
      >
        <title>{formatUsageTooltip(point)}</title>
      </circle>
      <circle className="usage-chart-point" cx={point.x} cy={point.y} r="4">
        <title>{formatUsageTooltip(point)}</title>
      </circle>
      <g className="usage-chart-tooltip" pointerEvents="none" aria-hidden="true">
        <rect x={point.tooltipX - 78} y={point.tooltipY - 24} width="156" height="32" rx="8" />
        <text x={point.tooltipX} y={point.tooltipY - 3} textAnchor="middle">
          {formatUsageTooltip(point)}
        </text>
      </g>
    </g>
  );
}

/**
 * 生成 SVG 折线图坐标。
 *
 * @param trend 每日问答量趋势。
 * @returns 折线字符串和散点坐标。
 */
function buildChartPoints(trend: Array<{ usage_date: string; question_count: number }>): { points: UsageChartPoint[]; polyline: string } {
  const width = 600;
  const height = 150;
  const left = 20;
  const top = 24;
  const maxValue = Math.max(...trend.map((item) => item.question_count), 1);
  const step = trend.length > 1 ? width / (trend.length - 1) : 0;
  const points = trend.map((item, index) => {
    const x = left + step * index;
    const y = top + height - (item.question_count / maxValue) * height;
    return {
      x,
      y,
      label: item.usage_date,
      shortLabel: item.usage_date.slice(5),
      value: item.question_count,
      tooltipX: Math.min(Math.max(x, 86), 554),
      tooltipY: Math.max(y - 18, 36),
    };
  });
  return {
    points,
    polyline: points.map((point) => `${point.x},${point.y}`).join(' '),
  };
}

/**
 * 格式化问答量散点提示文案。
 *
 * @param point 当前图表散点。
 * @returns 包含完整日期和问答次数的中文提示。
 */
function formatUsageTooltip(point: UsageChartPoint): string {
  return `${point.label}：${point.value} 次`;
}

/**
 * 计算反馈条形图宽度。
 *
 * @param count 当前反馈数量。
 * @param total 反馈总数。
 * @returns 百分比宽度，保证 0 数据时仍能看到图例。
 */
function feedbackWidth(count: number, total: number): number {
  if (total <= 0) {
    return 4;
  }
  return Math.max(4, (count / total) * 100);
}

/**
 * 规范化后台列表展示文本，避免旧测试数据中的乱码、内部文件名和多余空白影响审计列表观感。
 *
 * @param value 原始展示文本。
 * @param fallback 文本不可读或为空时使用的兜底文案。
 * @returns 面向后台运营人员的规整展示文本。
 */
function normalizeAdminDisplayText(value: string | null | undefined, fallback: string): string {
  let normalized = (value ?? '').replace(/\s+/g, ' ').trim();
  Object.entries(ADMIN_DOCUMENT_LABELS).forEach(([documentName, displayName]) => {
    normalized = normalized.split(documentName).join(displayName);
  });
  ADMIN_DOCUMENT_NAME_PATTERNS.forEach(({ pattern, displayName }) => {
    normalized = normalized.replace(pattern, displayName);
  });
  Object.values(ADMIN_DOCUMENT_LABELS).forEach((displayName) => {
    normalized = normalized.split(`《${displayName}”`).join(`《${displayName}》”`);
  });
  if (!normalized || /^\?{4,}/.test(normalized)) {
    return fallback;
  }
  return normalized;
}

/**
 * 格式化百分比。
 *
 * @param value 0 到 1 之间的小数。
 * @returns 百分比展示文本。
 */
function formatPercent(value: number): string {
  return `${Math.round(value * 100)}%`;
}

/**
 * 格式化日期时间。
 *
 * @param value ISO 日期字符串。
 * @returns 本地化日期时间；为空时返回占位文案。
 */
function formatDateTime(value: string | null): string {
  if (!value) {
    return '暂无时间';
  }
  return new Date(value).toLocaleString();
}
