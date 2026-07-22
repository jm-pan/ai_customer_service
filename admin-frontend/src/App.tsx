import { Headphones, LogOut } from 'lucide-react';
import { useEffect, useState } from 'react';
import { BrowserRouter, Navigate, Route, Routes, useNavigate } from 'react-router-dom';

import { fetchCurrentUser, type CurrentUser, type TokenResponse } from './api/auth';
import { getApiBaseUrl, getUserFrontendLoginUrl } from './config';
import { AdminDashboard } from './pages/AdminDashboard';
import { AdminLoginPage } from './pages/AdminLoginPage';

const API_BASE_URL = getApiBaseUrl();
const USER_FRONTEND_LOGIN_URL = getUserFrontendLoginUrl();
const ADMIN_TOKEN_KEY = 'ai_customer_service_admin_token';

/**
 * 管理后台应用根组件。
 *
 * @returns 带路由能力的独立后台站点。
 */
function App() {
  return (
    <BrowserRouter>
      <AdminRoutes />
    </BrowserRouter>
  );
}

/**
 * 管理后台路由配置。
 *
 * @returns 后台登录页、后台主界面和默认跳转规则。
 */
function AdminRoutes() {
  const navigate = useNavigate();
  const [user, setUser] = useState<CurrentUser | null>(null);
  const [token, setToken] = useState<string | null>(null);
  const [isBootstrapping, setIsBootstrapping] = useState(true);

  useEffect(() => {
    const cachedToken = window.localStorage.getItem(ADMIN_TOKEN_KEY);
    if (!cachedToken) {
      setIsBootstrapping(false);
      return;
    }
    setToken(cachedToken);
    void fetchCurrentUser(API_BASE_URL, cachedToken)
      .then(setUser)
      .catch(() => {
        window.localStorage.removeItem(ADMIN_TOKEN_KEY);
        setToken(null);
        setUser(null);
      })
      .finally(() => {
        setIsBootstrapping(false);
      });
  }, []);

  /**
   * 写入后台登录态并进入管理主界面。
   *
   * @param tokenResponse 后端返回的访问令牌。
   * @returns 无返回值。
   */
  async function handleAuthenticated(tokenResponse: TokenResponse) {
    window.localStorage.setItem(ADMIN_TOKEN_KEY, tokenResponse.token);
    setToken(tokenResponse.token);
    const currentUser = await fetchCurrentUser(API_BASE_URL, tokenResponse.token);
    setUser(currentUser);
    navigate('/dashboard', { replace: true });
  }

  /**
   * 退出后台登录态。
   *
   * 返回:
   *     无返回值，函数内部负责清理本地令牌并返回登录页。
   */
  function handleLogout() {
    window.localStorage.removeItem(ADMIN_TOKEN_KEY);
    setToken(null);
    setUser(null);
    navigate('/login', { replace: true });
  }

  if (isBootstrapping) {
    return (
      <main className="admin-boot-screen">
        <span>正在恢复后台登录态...</span>
      </main>
    );
  }

  const isAuthenticated = Boolean(token && user);

  return (
    <Routes>
      <Route
        path="/login"
        element={isAuthenticated ? <Navigate to="/dashboard" replace /> : <AdminLoginPage onAuthenticated={handleAuthenticated} />}
      />
      <Route
        path="/dashboard"
        element={
          isAuthenticated && token && user ? (
            <main className="admin-shell">
              <nav className="admin-global-nav" aria-label="跨端入口">
                <a className="admin-workspace-link" href={USER_FRONTEND_LOGIN_URL}>
                  <Headphones size={16} />
                  客服工作台
                </a>
              </nav>
              <header className="admin-topbar">
                <div>
                  <span className="admin-badge">Admin Console</span>
                  <h1>智能客服管理后台</h1>
                </div>
                <div className="admin-actions">
                  <span className="user-chip">当前管理员：{user.nickname}</span>
                  <button type="button" onClick={handleLogout}>
                    <LogOut size={16} />
                    退出后台
                  </button>
                </div>
              </header>
              <AdminDashboard token={token} />
            </main>
          ) : (
            <Navigate to="/login" replace />
          )
        }
      />
      <Route path="*" element={<Navigate to={isAuthenticated ? '/dashboard' : '/login'} replace />} />
    </Routes>
  );
}

export default App;
