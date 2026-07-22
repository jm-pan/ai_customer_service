import { ArrowRight, Headphones, ShieldCheck } from 'lucide-react';
import { useState, type FormEvent } from 'react';

import { fetchCurrentUser, login, type TokenResponse } from '../api/auth';
import { getApiBaseUrl, getUserFrontendLoginUrl } from '../config';

const API_BASE_URL = getApiBaseUrl();
const USER_LOGIN_URL = getUserFrontendLoginUrl();

type AdminLoginPageProps = {
  onAuthenticated: (tokenResponse: TokenResponse) => Promise<void>;
};

/**
 * 管理后台登录页。
 *
 * @param props.onAuthenticated 登录成功后的统一处理函数。
 * @returns 后台独立登录页面。
 */
export function AdminLoginPage({ onAuthenticated }: AdminLoginPageProps) {
  const [email, setEmail] = useState('admin@example.com');
  const [password, setPassword] = useState('12345678');
  const [error, setError] = useState('');
  const [isSubmitting, setIsSubmitting] = useState(false);

  /**
   * 提交后台登录表单。
   *
   * @param event 表单提交事件。
   * @returns 无返回值，成功后进入后台主界面。
   */
  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    try {
      setError('');
      setIsSubmitting(true);
      const tokenResponse = await login(API_BASE_URL, { email, password });
      const currentUser = await fetchCurrentUser(API_BASE_URL, tokenResponse.token);
      if (currentUser.role !== 'admin') {
        throw new Error('当前账号不是后台管理员，请使用管理员账号登录');
      }
      await onAuthenticated(tokenResponse);
    } catch (adminError) {
      setError(adminError instanceof Error ? adminError.message : '后台登录失败');
    } finally {
      setIsSubmitting(false);
    }
  }

  return (
    <main className="admin-login-shell">
      <header className="admin-login-topbar">
        <span className="admin-badge">Admin Console</span>
        <a className="admin-workspace-link" href={USER_LOGIN_URL}>
          <Headphones size={16} />
          客服工作台
        </a>
      </header>
      <section className="admin-login-panel">
        <div>
          <ShieldCheck size={36} />
          <h1>智能客服管理后台</h1>
          <p>管理员登录后可查看全量会话、反馈统计和日均问答量。</p>
        </div>
        <form className="admin-login-card" onSubmit={(event) => void handleSubmit(event)}>
          <label>
            管理员邮箱
            <input value={email} onChange={(event) => setEmail(event.target.value)} placeholder="admin@example.com" />
          </label>
          <label>
            密码
            <input type="password" value={password} onChange={(event) => setPassword(event.target.value)} placeholder="至少 8 位" />
          </label>
          {error ? <p className="inline-error">{error}</p> : null}
          <button type="submit" disabled={isSubmitting}>
            <ArrowRight size={18} />
            {isSubmitting ? '登录中...' : '进入后台'}
          </button>
        </form>
      </section>
    </main>
  );
}
