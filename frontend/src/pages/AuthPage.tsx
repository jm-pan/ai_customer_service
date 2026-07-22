import { ArrowRight, KeyRound, Shield, UserPlus } from 'lucide-react';
import { useState, type FormEvent } from 'react';

import {
  login,
  register,
  requestPasswordReset,
  resetPassword,
  type TokenResponse,
} from '../api/auth';
import { getAdminFrontendLoginUrl, getApiBaseUrl } from '../config';

const API_BASE_URL = getApiBaseUrl();
const ADMIN_LOGIN_URL = getAdminFrontendLoginUrl();

type AuthMode = 'login' | 'register' | 'forgot' | 'reset';

type AuthPageProps = {
  onAuthenticated: (tokenResponse: TokenResponse) => Promise<void>;
};

/**
 * 用户端认证页。
 *
 * @param props.onAuthenticated 登录或注册成功后的统一处理函数。
 * @returns 用户端起始认证页面。
 */
export function AuthPage({ onAuthenticated }: AuthPageProps) {
  const [mode, setMode] = useState<AuthMode>('login');
  const [email, setEmail] = useState('demo@example.com');
  const [nickname, setNickname] = useState('演示用户');
  const [password, setPassword] = useState('12345678');
  const [newPassword, setNewPassword] = useState('');
  const [resetToken, setResetToken] = useState('');
  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');
  const [isSubmitting, setIsSubmitting] = useState(false);

  /**
   * 处理登录或注册表单提交。
   *
   * @param event 表单提交事件。
   * @returns 无返回值，成功后通过父组件进入工作台。
   */
  async function handlePrimarySubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    try {
      setIsSubmitting(true);
      setError('');
      setNotice('');
      const tokenResponse =
        mode === 'register'
          ? await register(API_BASE_URL, { email, password, nickname })
          : await login(API_BASE_URL, { email, password });
      await onAuthenticated(tokenResponse);
    } catch (authError) {
      setError(authError instanceof Error ? authError.message : '认证失败');
    } finally {
      setIsSubmitting(false);
    }
  }

  /**
   * 申请密码重置令牌。
   *
   * @param event 表单提交事件。
   * @returns 无返回值，成功后提示用户进入修改密码流程。
   */
  async function handleForgotPassword(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    try {
      setIsSubmitting(true);
      setError('');
      const result = await requestPasswordReset(API_BASE_URL, { email });
      setNotice(result.reset_token ? `${result.message} 重置令牌：${result.reset_token}` : result.message);
      if (result.reset_token) {
        setResetToken(result.reset_token);
        setMode('reset');
      }
    } catch (forgotError) {
      setError(forgotError instanceof Error ? forgotError.message : '找回密码失败');
    } finally {
      setIsSubmitting(false);
    }
  }

  /**
   * 使用重置令牌修改密码。
   *
   * @param event 表单提交事件。
   * @returns 无返回值，成功后切回登录模式。
   */
  async function handleResetPassword(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    try {
      setIsSubmitting(true);
      setError('');
      const result = await resetPassword(API_BASE_URL, {
        reset_token: resetToken,
        new_password: newPassword,
      });
      setNotice(result.message);
      setMode('login');
      setPassword('');
      setNewPassword('');
    } catch (resetError) {
      setError(resetError instanceof Error ? resetError.message : '修改密码失败');
    } finally {
      setIsSubmitting(false);
    }
  }

  return (
    <main className="auth-shell">
      <header className="auth-topbar">
        <div className="brand-lockup">
          <span className="brand-mark">AI</span>
          <span>企业智能客服</span>
        </div>
        <a className="admin-link" href={ADMIN_LOGIN_URL}>
          <Shield size={16} />
          后台管理
        </a>
      </header>

      <section className="auth-panel">
        <div className="auth-copy">
          <span className="eyebrow">Customer Service Copilot</span>
          <h1>登录后进入智能客服工作台</h1>
          <p>售前、订单和物流问题统一在工作台处理。</p>
        </div>

        <div className="auth-card">
          <div className="auth-tabs" role="tablist" aria-label="认证功能切换">
            <AuthModeButton active={mode === 'login'} label="登录" onClick={() => setMode('login')} />
            <AuthModeButton active={mode === 'register'} label="注册" onClick={() => setMode('register')} />
            <AuthModeButton active={mode === 'forgot'} label="找回密码" onClick={() => setMode('forgot')} />
            <AuthModeButton active={mode === 'reset'} label="修改密码" onClick={() => setMode('reset')} />
          </div>

          {error ? <p className="inline-error">{error}</p> : null}
          {notice ? <p className="inline-notice">{notice}</p> : null}

          {mode === 'login' || mode === 'register' ? (
            <form className="auth-form" onSubmit={(event) => void handlePrimarySubmit(event)}>
              {mode === 'register' ? (
                <label>
                  昵称
                  <input value={nickname} onChange={(event) => setNickname(event.target.value)} placeholder="请输入昵称" />
                </label>
              ) : null}
              <label>
                邮箱
                <input value={email} onChange={(event) => setEmail(event.target.value)} placeholder="demo@example.com" />
              </label>
              <label>
                密码
                <input
                  type="password"
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                  placeholder="至少 8 位"
                />
              </label>
              <button type="submit" className="primary-action" disabled={isSubmitting}>
                {mode === 'register' ? <UserPlus size={18} /> : <ArrowRight size={18} />}
                {isSubmitting ? '处理中...' : mode === 'register' ? '创建账号' : '登录工作台'}
              </button>
            </form>
          ) : null}

          {mode === 'forgot' ? (
            <form className="auth-form" onSubmit={(event) => void handleForgotPassword(event)}>
              <label>
                账号邮箱
                <input value={email} onChange={(event) => setEmail(event.target.value)} placeholder="请输入注册邮箱" />
              </label>
              <button type="submit" className="primary-action" disabled={isSubmitting}>
                <KeyRound size={18} />
                {isSubmitting ? '生成中...' : '生成重置令牌'}
              </button>
            </form>
          ) : null}

          {mode === 'reset' ? (
            <form className="auth-form" onSubmit={(event) => void handleResetPassword(event)}>
              <label>
                重置令牌
                <input value={resetToken} onChange={(event) => setResetToken(event.target.value)} placeholder="请输入重置令牌" />
              </label>
              <label>
                新密码
                <input
                  type="password"
                  value={newPassword}
                  onChange={(event) => setNewPassword(event.target.value)}
                  placeholder="至少 8 位"
                />
              </label>
              <button type="submit" className="primary-action" disabled={isSubmitting}>
                <KeyRound size={18} />
                {isSubmitting ? '修改中...' : '修改密码'}
              </button>
            </form>
          ) : null}
        </div>
      </section>
    </main>
  );
}

/**
 * 认证模式切换按钮。
 *
 * @param props.active 当前按钮是否处于激活状态。
 * @param props.label 按钮展示文案。
 * @param props.onClick 点击后的切换动作。
 * @returns 认证模式按钮。
 */
function AuthModeButton({ active, label, onClick }: { active: boolean; label: string; onClick: () => void }) {
  return (
    <button type="button" className={active ? 'auth-tab active' : 'auth-tab'} onClick={onClick}>
      {label}
    </button>
  );
}
