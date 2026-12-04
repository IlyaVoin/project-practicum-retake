import { useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { Bell, LogOut, UserRound } from 'lucide-react';
import { BrowserRouter, Link, Navigate, NavLink, Route, Routes, useLocation, useNavigate } from 'react-router-dom';
import { api, ApiError, errorMessage } from './api';
import { Activity, AuthForm, MyEvents, Notifications, Profile } from './account';
import { Catalog, EventPage, Home } from './catalog';
import { Management } from './management';
import { Alert, Brand, Loading, PageHeading } from './ui';
import './styles.css';

const SESSION_KEY = 'campusevents-token';

function useSession() {
  const [token, setToken] = useState(() => sessionStorage.getItem(SESSION_KEY));
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(Boolean(token));
  const [error, setError] = useState(null);

  useEffect(() => {
    if (!token || user) return undefined;
    const controller = new AbortController();
    api('/me', { token, signal: controller.signal }).then(profile => {
      if (!controller.signal.aborted) setUser(profile);
    }).catch(failure => {
      if (controller.signal.aborted) return;
      if (failure instanceof ApiError && failure.status === 401) {
        sessionStorage.removeItem(SESSION_KEY);
        setToken(null);
      } else {
        setError(errorMessage(failure));
      }
    }).finally(() => {
      if (!controller.signal.aborted) setLoading(false);
    });
    return () => controller.abort();
  }, [token, user]);

  function signIn(result) {
    sessionStorage.setItem(SESSION_KEY, result.access_token);
    setUser(result.user);
    setToken(result.access_token);
    setError(null);
    setLoading(false);
  }

  async function logout() {
    try {
      await api('/auth/logout', { token, method: 'POST' });
    } finally {
      sessionStorage.removeItem(SESSION_KEY);
      setToken(null);
      setUser(null);
      setError(null);
    }
  }

  return { token, user, loading, error, signIn, logout, update: setUser };
}

function Header({ session }) {
  const navigate = useNavigate();

  async function logout() {
    try {
      await session.logout();
    } finally {
      navigate('/');
    }
  }

  return <header className="site-header">
    <div className="container header-inner">
      <Brand />
      <nav className="main-nav" aria-label="Основная навигация">
        <NavLink end to="/">Главная</NavLink>
        <NavLink to="/events">Каталог</NavLink>
        {session.user?.role === 'student' && <NavLink to="/me/events">Мои мероприятия</NavLink>}
        {session.user && session.user.role !== 'student' && <NavLink to="/manage">Кабинет</NavLink>}
      </nav>
      <div className="header-actions">
        {session.user ? <>
          <NavLink className="icon-button" to="/me/notifications" aria-label="Уведомления"><Bell size={20} /></NavLink>
          <NavLink className="icon-button" to="/me" end aria-label="Профиль"><UserRound size={20} /></NavLink>
          <button type="button" className="icon-button" onClick={() => logout().catch(() => {})} aria-label="Выйти"><LogOut size={19} /></button>
        </> : <Link className="button button-outline" to="/login"><UserRound size={17} /> Войти</Link>}
      </div>
    </div>
  </header>;
}

function Protected({ session, role, children }) {
  const location = useLocation();
  if (session.loading) return <div className="container page"><Loading /></div>;
  if (!session.user) return <Navigate replace to="/login" state={{ returnTo: location.pathname }} />;
  if (role === 'student' && session.user.role !== 'student') return <Navigate replace to="/manage" />;
  if (role === 'staff' && session.user.role === 'student') return <Navigate replace to="/me/events" />;
  return <>
    <nav className="container segmented account-nav" aria-label="Личный кабинет">
      <NavLink className="segment" to={session.user.role === 'student' ? '/me/events' : '/manage'}>Мероприятия</NavLink>
      <NavLink className="segment" to="/me/activity">История действий</NavLink>
      <NavLink className="segment" end to="/me">Настройки профиля</NavLink>
      <NavLink className="segment" to="/me/notifications">Уведомления</NavLink>
    </nav>
    {children}
  </>;
}

function App() {
  const session = useSession();
  const location = useLocation();
  useEffect(() => { window.scrollTo(0, 0); }, [location.pathname]);

  return <>
    <Header session={session} />
    <main>
      {session.error && <div className="container"><Alert error={session.error} /></div>}
      <Routes>
        <Route path="/" element={<Home />} />
        <Route path="/events" element={<Catalog />} />
        <Route path="/events/:id" element={<EventPage key={location.pathname} session={session} />} />
        <Route path="/login" element={<AuthForm key="login" session={session} />} />
        <Route path="/register" element={<AuthForm key="register" session={session} signup />} />
        <Route path="/me" element={<Protected session={session}><Profile session={session} /></Protected>} />
        <Route path="/me/activity" element={<Protected session={session}><Activity session={session} /></Protected>} />
        <Route path="/me/events" element={<Protected session={session} role="student"><MyEvents session={session} /></Protected>} />
        <Route path="/me/notifications" element={<Protected session={session}><Notifications session={session} /></Protected>} />
        <Route path="/manage" element={<Protected session={session} role="staff"><Management session={session} /></Protected>} />
        <Route path="*" element={<div className="container page"><PageHeading title="Страница не найдена" /><Link to="/" className="button button-dark">На главную</Link></div>} />
      </Routes>
    </main>
    <footer className="site-footer"><div className="container footer-inner"><Brand /><span>Афиша университетских мероприятий</span><Link to="/events">Каталог</Link></div></footer>
  </>;
}

createRoot(document.getElementById('root')).render(<BrowserRouter><App /></BrowserRouter>);
