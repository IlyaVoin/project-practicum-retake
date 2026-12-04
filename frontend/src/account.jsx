import { useState } from 'react';
import { CalendarDays, Download, Ticket } from 'lucide-react';
import { Link, Navigate, useLocation } from 'react-router-dom';
import { api, withQuery } from './api';
import { dateKey, downloadCalendar, formatDate, formatTime, roleNames } from './format';
import { useAction, useResource } from './hooks';
import { Alert, Empty, Loading, OptionSelect, PageHeading, Status, TicketDialog } from './ui';

export function AuthForm({ session, signup = false }) {
  const location = useLocation();
  const action = useAction();
  const returnTo = location.state?.returnTo;

  if (session.loading) return <Loading />;
  if (session.user) {
    const dashboard = session.user.role === 'student' ? '/me/events' : '/manage';
    return <Navigate replace to={returnTo ?? dashboard} />;
  }

  async function submit(event) {
    event.preventDefault();
    const body = Object.fromEntries(new FormData(event.currentTarget));
    const result = await action.run(() => api(signup ? '/auth/register' : '/auth/login', { method: 'POST', body }));
    if (!result) return;
    session.signIn(result);
  }

  return <div className="container page narrow">
    <PageHeading title={signup ? 'Регистрация' : 'Вход'}>
      {signup ? 'Создайте аккаунт студента, чтобы записываться на мероприятия.' : 'Войдите, чтобы записаться на событие или управлять мероприятиями.'}
    </PageHeading>
    <form onSubmit={submit} className="panel stack">
      <Alert error={action.error} />
      {signup && <label>Имя и фамилия<input name="full_name" autoComplete="name" maxLength={120} required /></label>}
      <label>Электронная почта<input name="email" type="email" autoComplete="username" maxLength={254} required /></label>
      <label>Пароль<input name="password" type="password" autoComplete={signup ? 'new-password' : 'current-password'}
        minLength={signup ? 8 : undefined} maxLength={128} required aria-describedby={signup ? 'signup-password-hint' : undefined} />
        {signup && <small id="signup-password-hint" className="muted">Не менее 8 символов</small>}
      </label>
      <button type="submit" className="button button-primary" disabled={action.busy}>{signup ? 'Создать аккаунт' : 'Войти'}</button>
      <p>{signup ? 'Уже есть аккаунт? ' : 'Впервые в CampusEvents? '}
        <Link className="text-link" to={signup ? '/login' : '/register'} state={{ returnTo }}>
          {signup ? 'Войти' : 'Зарегистрироваться'}
        </Link>
      </p>
    </form>
  </div>;
}

export function Profile({ session }) {
  const action = useAction();
  const [saved, setSaved] = useState(false);

  async function submit(event) {
    event.preventDefault();
    setSaved(false);
    const data = new FormData(event.currentTarget);
    const result = await action.run(() => api('/me', {
      method: 'PATCH',
      token: session.token,
      body: { full_name: data.get('full_name'), reminders_enabled: data.has('reminders_enabled') },
    }));
    if (result) {
      session.update(result);
      setSaved(true);
    }
  }

  return <div className="container page narrow">
    <PageHeading title="Профиль">{session.user.email} · {roleNames[session.user.role]}</PageHeading>
    <form className="panel stack" onSubmit={submit} onChange={() => setSaved(false)}>
      <Alert error={action.error} />
      {saved && <p className="notice-success" role="status">Настройки сохранены.</p>}
      <label>Имя и фамилия<input name="full_name" defaultValue={session.user.full_name} required maxLength={120} /></label>
      <label className="checkbox-label"><input name="reminders_enabled" type="checkbox" defaultChecked={session.user.reminders_enabled} /> Напоминать о начале мероприятия</label>
      <button className="button button-primary" disabled={action.busy}>Сохранить</button>
    </form>
  </div>;
}

function Calendar({ registrations }) {
  const [month, setMonth] = useState(() => {
    const [year, number] = dateKey(new Date()).split('-').map(Number);
    return new Date(Date.UTC(year, number - 1, 1));
  });
  const year = month.getUTCFullYear();
  const monthIndex = month.getUTCMonth();
  const offset = (month.getUTCDay() + 6) % 7;
  const length = new Date(Date.UTC(year, monthIndex + 1, 0)).getUTCDate();
  const prefix = `${year}-${String(monthIndex + 1).padStart(2, '0')}-`;
  const title = new Intl.DateTimeFormat('ru', { month: 'long', year: 'numeric', timeZone: 'UTC' }).format(month);
  const scheduled = registrations.filter(row => row.status !== 'cancelled' && dateKey(row.starts_at).startsWith(prefix));
  const daysWithEvents = new Set(scheduled.map(row => Number(dateKey(row.starts_at).slice(-2))));

  return <section className="panel stack" aria-label="Календарь">
    <div className="calendar-heading">
      <button type="button" className="icon-button" aria-label="Предыдущий месяц" onClick={() => setMonth(new Date(Date.UTC(year, monthIndex - 1, 1)))}>‹</button>
      <h2>{title}</h2>
      <button type="button" className="icon-button" aria-label="Следующий месяц" onClick={() => setMonth(new Date(Date.UTC(year, monthIndex + 1, 1)))}>›</button>
    </div>
    <div className="calendar-grid" aria-hidden="true">
      {['Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб', 'Вс'].map(name => <strong key={name}>{name}</strong>)}
      {Array.from({ length: offset }, (_, index) => <span key={`blank-${index}`} />)}
      {Array.from({ length }, (_, index) => <span className={daysWithEvents.has(index + 1) ? 'calendar-active' : ''} key={index}>{index + 1}</span>)}
    </div>
    {scheduled.length ? <ul className="calendar-events">{scheduled.map(row => <li key={row.id}>
      <Link to={`/events/${row.event_id}`}>{formatDate(row.starts_at)} · {row.title}</Link>
    </li>)}</ul> : <p className="muted">В этом месяце нет мероприятий.</p>}
  </section>;
}

function ReviewForm({ registration, token, refresh }) {
  const [editing, setEditing] = useState(false);
  const action = useAction();

  async function submit(event) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const result = await action.run(() => api(`/events/${registration.event_id}/review`, {
      method: 'PUT', token, body: { rating: Number(data.get('rating')), comment: data.get('comment') },
    }));
    if (result) {
      setEditing(false);
      refresh();
    }
  }
  if (registration.review_rating !== null) return <p className="muted">Ваша оценка · {registration.review_rating} / 5</p>;
  if (!editing) return <button className="button button-outline" onClick={() => setEditing(true)}>Оставить отзыв</button>;
  return <form className="stack compact review-form" onSubmit={submit}>
    <Alert error={action.error} />
    <label>Оценка<select name="rating" defaultValue="5">{[5, 4, 3, 2, 1].map(rating => <option key={rating}>{rating}</option>)}</select></label>
    <label>Комментарий<textarea name="comment" required maxLength={1500} rows="3" /></label>
    <div className="actions">
      <button className="button button-dark" disabled={action.busy}>Отправить</button>
      <button type="button" className="button button-plain" onClick={() => setEditing(false)}>Закрыть</button>
    </div>
  </form>;
}

export function MyEvents({ session }) {
  const [mode, setMode] = useState('upcoming');
  const [filters, setFilters] = useState({});
  const [filterKey, setFilterKey] = useState(0);
  const [revision, setRevision] = useState(0);
  const [ticket, setTicket] = useState(null);
  const options = useResource('/catalog/options');
  const history = useResource(withQuery('/me/events', mode === 'calendar' ? {} : filters), session.token, revision);
  const now = new Date();
  const filtered = history.data?.filter(row => {
    const upcoming = new Date(row.ends_at) > now && row.status !== 'cancelled';
    return mode === 'upcoming' ? upcoming : !upcoming;
  });

  function apply(event) {
    event.preventDefault();
    setFilters(Object.fromEntries(new FormData(event.currentTarget)));
  }

  return <div className="container page">
    <PageHeading title="Мои мероприятия">Здесь хранятся ваши записи, билеты и история посещений.</PageHeading>
    <div className="segmented" role="group" aria-label="Разделы мероприятий">
      {[['upcoming', 'Предстоящие'], ['history', 'История'], ['calendar', 'Календарь']].map(([id, label]) =>
        <button className="segment" type="button" key={id} aria-pressed={mode === id} onClick={() => setMode(id)}>{label}</button>,
      )}
    </div>
    {mode !== 'calendar' && <form key={filterKey} className="filter-panel account-filters" onSubmit={apply}>
      <label>Поиск<input name="q" type="search" defaultValue={filters.q} placeholder="Название мероприятия" /></label>
      <label>Статус<select name="status" defaultValue={filters.status}><option value="">Все статусы</option><option value="confirmed">Подтверждено</option><option value="waitlisted">Лист ожидания</option><option value="cancelled">Отменено</option></select></label>
      <label>Посещение<select name="attended" defaultValue={filters.attended}><option value="">Все записи</option><option value="true">Посещено</option><option value="false">Без отметки</option></select></label>
      <label>Категория<OptionSelect aria-label="Категория" name="category_id" defaultValue={filters.category_id} placeholder="Все категории" options={options.data?.categories} /></label>
      <label>Дата с<input name="date_from" type="date" defaultValue={filters.date_from} /></label>
      <div className="actions"><button type="button" className="button button-plain" onClick={() => { setFilters({}); setFilterKey(value => value + 1); }}>Сбросить</button><button className="button button-dark">Применить</button></div>
    </form>}
    <Alert error={history.error || options.error} />
    {history.loading && <Loading />}
    {mode === 'calendar' && history.data && <Calendar registrations={history.data} />}
    {mode !== 'calendar' && filtered?.length === 0 && <Empty>Подходящих записей пока нет. <Link to="/events">Открыть каталог</Link></Empty>}
    {mode !== 'calendar' && <div className="stack">
      {filtered?.map(row => <article key={row.id} className="panel personal-event">
        <div>
          <Status status={row.status} />
          <h2>{row.status === 'cancelled' ? row.title : <Link to={`/events/${row.event_id}`}>{row.title}</Link>}</h2>
          <p className="metadata"><CalendarDays size={17} />{formatDate(row.starts_at)}, {formatTime(row.starts_at)} · {row.venue}</p>
          {row.queue_position && <p>Место в очереди {row.queue_position}</p>}
          {row.checked_in_at && <p className="notice-success">Посещение подтверждено</p>}
        </div>
        <div className="actions">
          {mode === 'upcoming' && row.ticket_code && <>
            <button className="button button-primary" onClick={() => setTicket(row)}><Ticket size={18} /> QR-билет</button>
            <button className="button button-outline" onClick={() => downloadCalendar(row)}><Download size={17} /> В календарь</button>
          </>}
          {mode === 'history' && row.checked_in_at && <ReviewForm registration={row} token={session.token} refresh={() => setRevision(value => value + 1)} />}
        </div>
      </article>)}
    </div>}
    {ticket && <TicketDialog registration={ticket} token={session.token} onClose={() => setTicket(null)} />}
  </div>;
}

export function Notifications({ session }) {
  const [filters, setFilters] = useState({});
  const [revision, setRevision] = useState(0);
  const resource = useResource(withQuery('/me/notifications', filters), session.token, revision);
  const action = useAction();

  async function markRead(id) {
    const result = await action.run(() => api(`/me/notifications/${id}/read`, { method: 'PATCH', token: session.token }));
    if (result !== undefined) setRevision(value => value + 1);
  }

  return <div className="container page readable">
    <PageHeading title="Уведомления">Изменения программы, статусы записей и напоминания.</PageHeading>
    <form className="filter-panel account-filters" onSubmit={event => {
      event.preventDefault();
      const values = Object.fromEntries(new FormData(event.currentTarget));
      setFilters({ ...values, created_from: values.created_from ? `${values.created_from}T00:00:00+05:00` : '' });
    }}>
      <label>Поиск<input name="q" type="search" /></label>
      <label>Тип<select name="kind"><option value="">Все типы</option><option value="confirmed">Подтверждение</option><option value="waitlisted">Очередь</option><option value="promoted">Освободилось место</option><option value="participant_registered">Запись участника</option><option value="event_published">Публикация</option><option value="event_updated">Изменение программы</option><option value="event_cancelled">Отмена мероприятия</option><option value="registration_cancelled">Отмена записи</option><option value="event_reminder">Напоминание</option></select></label>
      <label>Статус<select name="state"><option value="">Все уведомления</option><option value="unread">Непрочитанные</option><option value="read">Прочитанные</option></select></label>
      <label>Номер мероприятия<input name="event_id" type="number" min="1" /></label>
      <label>Дата с<input name="created_from" type="date" /></label>
      <div className="actions"><button type="reset" className="button button-plain" onClick={() => setFilters({})}>Сбросить</button><button className="button button-dark">Применить</button></div>
    </form>
    <Alert error={resource.error || action.error} />
    {resource.loading && <Loading />}
    {resource.data?.length === 0 && <Empty>Уведомлений пока нет.</Empty>}
    <div className="stack compact">{resource.data?.map(item => <article className="panel notification" key={item.id}>
      <div><p>{item.message}</p><small>{formatDate(item.created_at)}, {formatTime(item.created_at)}</small></div>
      {item.read_at ? <span className="muted">Прочитано</span> : <button className="button button-outline" onClick={() => markRead(item.id)} disabled={action.busy}>Отметить прочитанным</button>}
    </article>)}</div>
  </div>;
}

const activityTypes = {
  account_created: 'Создание аккаунта', profile_updated: 'Настройки профиля',
  confirmed: 'Запись на мероприятие', waitlisted: 'Лист ожидания',
  registration_cancelled: 'Отмена записи', attended: 'Посещение',
  review_saved: 'Отзыв', event_created: 'Создание мероприятия',
  event_updated: 'Изменение мероприятия', event_published: 'Публикация',
  event_cancelled: 'Отмена мероприятия', check_in: 'Проверка входа',
};

export function Activity({ session }) {
  const [filters, setFilters] = useState({});
  const [page, setPage] = useState(0);
  const pageSize = 30;
  const resource = useResource(withQuery('/me/activity', {
    ...filters, limit: pageSize + 1, offset: page * pageSize,
  }), session.token);

  function apply(event) {
    event.preventDefault();
    const values = Object.fromEntries(new FormData(event.currentTarget));
    const dayEnd = values.created_to ? `${values.created_to}T23:59:59.999999+05:00` : '';
    setFilters({
      ...values,
      created_from: values.created_from ? `${values.created_from}T00:00:00+05:00` : '',
      created_to: dayEnd,
    });
    setPage(0);
  }

  return <div className="container page readable">
    <PageHeading title="История действий">Записи о ваших действиях в CampusEvents.</PageHeading>
    <form className="filter-panel account-filters" onSubmit={apply}>
      <label>Поиск<input name="q" type="search" /></label>
      <label>Действие<select name="kind"><option value="">Все действия</option>
        {Object.entries(activityTypes).map(([kind, label]) => <option key={kind} value={kind}>{label}</option>)}
      </select></label>
      <label>Номер мероприятия<input name="event_id" type="number" min="1" /></label>
      <label>Дата с<input name="created_from" type="date" /></label>
      <label>Дата по<input name="created_to" type="date" /></label>
      <div className="actions">
        <button type="reset" className="button button-plain" onClick={() => { setFilters({}); setPage(0); }}>Сбросить</button>
        <button className="button button-dark">Применить</button>
      </div>
    </form>
    <Alert error={resource.error} />
    {resource.loading && <Loading />}
    {resource.data?.length === 0 && <Empty>Действий за выбранный период пока нет.</Empty>}
    <div className="stack compact">{resource.data?.slice(0, pageSize).map(entry => <article className="panel notification" key={entry.id}>
      <p>{entry.message}</p>
      <small>{formatDate(entry.created_at)}, {formatTime(entry.created_at)}</small>
    </article>)}</div>
    {(page > 0 || resource.data?.length > pageSize) && <div className="pagination">
      <button className="button button-outline" disabled={page === 0} onClick={() => setPage(value => value - 1)}>Назад</button>
      <span>Страница {page + 1}</span>
      <button className="button button-outline" disabled={!resource.data || resource.data.length <= pageSize} onClick={() => setPage(value => value + 1)}>Далее</button>
    </div>}
  </div>;
}
