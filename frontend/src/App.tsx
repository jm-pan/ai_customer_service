import { useEffect, useState } from 'react';
import { BrowserRouter, Navigate, Route, Routes, useNavigate } from 'react-router-dom';

import { fetchCurrentUser, type CurrentUser, type TokenResponse } from './api/auth';
import { getApiBaseUrl } from './config';
import { AuthPage } from './pages/AuthPage';
import { WorkspacePage } from './pages/WorkspacePage';

const API_BASE_URL = getApiBaseUrl();
const USER_TOKEN_KEY = 'ai_customer_service_token';

/**
 * 用户端应用根组件。
 *
 * @returns 带路由能力的用户端应用。
 */
function App() {
  return (
    <BrowserRouter>
      <AppRoutes />
    </BrowserRouter>
  );
}

/**
 * 用户端页面路由。
 *
 * @returns 登录页、工作台页和默认跳转规则。
 */
function AppRoutes() {
  const navigate = useNavigate();
  const [user, setUser] = useState<CurrentUser | null>(null);
  const [token, setToken] = useState<string | null>(null);
  const [isBootstrapping, setIsBootstrapping] = useState(true);

  useEffect(() => {
    const cachedToken = window.localStorage.getItem(USER_TOKEN_KEY);
    if (!cachedToken) {
      setIsBootstrapping(false);
      return;
    }
    setToken(cachedToken);
    void fetchCurrentUser(API_BASE_URL, cachedToken)
      .then((currentUser) => {
        setUser(currentUser);
      })
      .catch(() => {
        window.localStorage.removeItem(USER_TOKEN_KEY);
        setToken(null);
        setUser(null);
      })
      .finally(() => {
        setIsBootstrapping(false);
      });
  }, []);

  /**
   * 处理登录或注册成功后的状态写入。
   *
   * @param tokenResponse 后端返回的访问令牌。
   * @returns 无返回值，函数内部负责刷新用户信息并跳转工作台。
   */
  async function handleAuthenticated(tokenResponse: TokenResponse) {
    window.localStorage.setItem(USER_TOKEN_KEY, tokenResponse.token);
    setToken(tokenResponse.token);
    const currentUser = await fetchCurrentUser(API_BASE_URL, tokenResponse.token);
    setUser(currentUser);
    navigate('/workspace', { replace: true });
  }

  /**
   * 退出当前用户并回到登录页。
   *
   * 返回:
   *     无返回值，函数内部负责清理本地令牌和用户状态。
   */
  function handleLogout() {
    window.localStorage.removeItem(USER_TOKEN_KEY);
    setToken(null);
    setUser(null);
    navigate('/login', { replace: true });
  }

  if (isBootstrapping) {
    return (
      <main className="boot-screen">
        <span>正在恢复登录态...</span>
      </main>
    );
  }

  const isAuthenticated = Boolean(token && user);

  return (
    <Routes>
      <Route
        path="/login"
        element={isAuthenticated ? <Navigate to="/workspace" replace /> : <AuthPage onAuthenticated={handleAuthenticated} />}
      />
      <Route
        path="/workspace"
        element={
          isAuthenticated && token && user ? (
            <WorkspacePage token={token} user={user} onLogout={handleLogout} />
          ) : (
            <Navigate to="/login" replace />
          )
        }
      />
      <Route path="*" element={<Navigate to={isAuthenticated ? '/workspace' : '/login'} replace />} />
    </Routes>
  );
}

export default App;
