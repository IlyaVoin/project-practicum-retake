import { useState } from 'react';
import { CalendarDays, MapPin, Search, SlidersHorizontal, Ticket, Users } from 'lucide-react';
import { Link, useLocation, useParams, useSearchParams } from 'react-router-dom';
import { api, withQuery } from './api';
import { formatDate, formatTime, registrationOpen } from './format';
import { useAction, useResource } from './hooks';
import { Alert, Empty, EventGrid, Loading, OptionSelect, PageHeading, Status, TicketDialog } from './ui';

export function Home() {
  const featured = useResource('/events?limit=3');
  return <div className="container home">
    <section className="hero">
      <div className="hero-copy">
        <p className="eyebrow"><span /> Афиша университета</p>
        <h1>Кампус <em>в движении.</em></h1>
        <p className="hero-description">Лекции, хакатоны, турниры и культурные встречи. Выберите событие в кампусе и получите билет онлайн.</p>
        <Link className="button button-primary" to="/events">Открыть каталог</Link>
      </div>
      <img className="hero-photo" src="/campus.webp" alt="Студенты общаются в университетском пространстве" />
    </section>
    <section className="featured" aria-labelledby="featured-title">
      <div className="section-heading">
        <div><h2 id="featured-title">Ближайшие мероприятия</h2><p>Что происходит в кампусе в ближайшие дни</p></div>
        <Link className="button button-outline" to="/events">Весь каталог</Link>
      </div>
      <Alert error={featured.error} />
      {featured.loading && <Loading />}
      {featured.data?.length ? <EventGrid events={featured.data} /> : featured.data && <Empty>Скоро здесь появятся мероприятия.</Empty>}
    </section>
  </div>;
}

export function CatalogFilters({ options, values, onSubmit, onReset, availability = true }) {
  function submit(event) {
    event.preventDefault();
    const fields = Object.fromEntries(new FormData(event.currentTarget));
    onSubmit(Object.fromEntries(Object.entries(fields).filter(([, value]) => String(value).trim())));
  }

  return <form className="filter-panel" onSubmit={submit}>
    <label className="search-field"><span>Поиск</span><span className="input-with-icon">
      <Search size={18} /><input name="q" type="search" maxLength={160} placeholder="Название мероприятия" defaultValue={values.q} />
    </span></label>
    <div className="filter-grid">
      <label>Категория<OptionSelect aria-label="Категория" name="category_id" placeholder="Все категории" options={options?.categories} defaultValue={values.category_id} /></label>
      <label>Тег<OptionSelect aria-label="Тег" name="tag_id" placeholder="Все теги" options={options?.tags} defaultValue={values.tag_id} /></label>
      <label>Площадка<OptionSelect aria-label="Площадка" name="venue_id" placeholder="Все площадки" options={options?.venues} defaultValue={values.venue_id} /></label>
      <label>Дата с<input name="date_from" type="date" defaultValue={values.date_from} /></label>
      <label>Дата по<input name="date_to" type="date" defaultValue={values.date_to} /></label>
    </div>
    <div className="filter-actions">
      {availability && <label className="checkbox-label"><input type="checkbox" name="available" value="true" defaultChecked={values.available === 'true'} /> Есть свободные места</label>}
      <div className="actions">
        <button type="reset" className="button button-plain" onClick={onReset}>Сбросить</button>
        <button className="button button-dark" type="submit"><SlidersHorizontal size={17} /> Применить</button>
      </div>
    </div>
  </form>;
}

export function Catalog() {
  const [params, setParams] = useSearchParams();
  const values = Object.fromEntries(params);
  const page = Math.max(0, Number.parseInt(params.get('page'), 10) || 0);
  const limit = 9;
  const options = useResource('/catalog/options');
  const list = useResource(withQuery('/events', { ...values, page: undefined, limit: limit + 1, offset: page * limit }));

  return <div className="container page">
    <PageHeading title="Каталог мероприятий">Найдите событие по интересам, месту и дате.</PageHeading>
    <Alert error={options.error || list.error} />
    {options.loading ? <Loading /> : <CatalogFilters
      key={params.toString()}
      options={options.data}
      values={values}
      onSubmit={setParams}
      onReset={() => setParams({})}
    />}
    <section className="catalog-results" aria-label="Результаты поиска">
      {list.loading && <Loading />}
      {list.data?.length ? <EventGrid events={list.data.slice(0, limit)} /> : list.data && <Empty>Мероприятия не найдены. Попробуйте изменить фильтры.</Empty>}
      {(page > 0 || list.data?.length > limit) && <div className="pagination">
        <button type="button" className="button button-outline" disabled={!page} onClick={() => setParams({ ...values, page: page - 1 })}>Назад</button>
        <span>Страница {page + 1}</span>
        <button type="button" className="button button-outline" disabled={!list.data || list.data.length <= limit}
          onClick={() => setParams({ ...values, page: page + 1 })}>Далее</button>
      </div>}
    </section>
  </div>;
}

export function EventPage({ session }) {
  const { id } = useParams();
  const location = useLocation();
  const [revision, setRevision] = useState(0);
  const [ticket, setTicket] = useState(null);
  const [recent, setRecent] = useState(null);
  const action = useAction();
  const resource = useResource(`/events/${id}`, null, revision);
  const reviews = useResource(`/events/${id}/reviews`);
  const isStudent = session.user?.role === 'student';
  const registrations = useResource(isStudent ? '/me/events' : null, session.token);
  const registration = recent ?? registrations.data?.find(row => row.event_id === Number(id));
  const event = resource.data;

  async function changeRegistration(method) {
    const result = await action.run(() => api(`/events/${id}/registration`, { method, token: session.token }));
    if (result) {
      setRecent(result);
      setRevision(value => value + 1);
      if (method === 'POST' && result.status === 'confirmed') setTicket(result);
    }
  }

  return <div className="container page">
    <Link className="back-link" to="/events">‹ К каталогу</Link>
    <Alert error={resource.error} />
    {resource.loading && <Loading />}
    {event && <>
      <PageHeading title={event.title}>{event.category} · {event.organizer}</PageHeading>
      <div className="detail-layout">
        <div className="stack">
          <section className="panel">
            <h2>О мероприятии</h2>
            <p className="long-text">{event.description}</p>
            {event.tags.length > 0 && <div className="tags">{event.tags.map(tag =>
              <Link className="pill" key={tag.id} to={`/events?tag_id=${tag.id}`}>{tag.name}</Link>,
            )}</div>}
          </section>
          <section className="panel">
            <h2>Отзывы{event.rating != null && ` · ${event.rating.toFixed(1)} из 5`}</h2>
            {event.review_count > 0 && <p className="muted">Оценок: {event.review_count}</p>}
            <Alert error={reviews.error} />
            {reviews.loading && <Loading />}
            {reviews.data?.length === 0 && <p className="muted">Отзывов пока нет.</p>}
            {reviews.data?.map((review, index) => <div className="review" key={index}>
              <strong>{review.author}</strong> <span>{review.rating} / 5</span>
              <p>{review.comment}</p>
            </div>)}
          </section>
        </div>
        <aside className="panel detail-aside">
          <h2>Участие</h2>
          <p className="metadata"><CalendarDays size={19} /><span>{formatDate(event.starts_at)}, {formatTime(event.starts_at)}–{formatTime(event.ends_at)}<br /><small>Время Екатеринбурга</small></span></p>
          <p className="metadata"><MapPin size={19} /><span>{event.venue}<br /><small>{event.address}</small></span></p>
          <p className="metadata"><Users size={19} />Свободно {event.capacity - event.confirmed_count} из {event.capacity}</p>
          <Alert error={action.error || registrations.error} />
          {registrations.loading || session.loading ? <Loading /> : <div className="stack compact">
            {registration && <div><Status status={registration.status} />
              {registration.queue_position && <p className="muted">Место в очереди {registration.queue_position}</p>}
            </div>}
            {registration?.ticket_code && <button className="button button-primary" onClick={() => setTicket(registration)}><Ticket size={18} /> Открыть QR-билет</button>}
            {registrationOpen(event) && (!registration || registration.status === 'cancelled') && (
              isStudent ? <button className="button button-primary" disabled={action.busy || Boolean(registrations.error)} onClick={() => changeRegistration('POST')}>
                {event.confirmed_count < event.capacity ? 'Записаться' : 'Встать в лист ожидания'}
              </button> : !session.user ? <Link className="button button-primary" to="/login" state={{ returnTo: location.pathname }}>Войти для записи</Link>
                : <p className="muted">Запись доступна студентам.</p>
            )}
            {registrationOpen(event) && registration && registration.status !== 'cancelled' &&
              <button className="button button-outline" disabled={action.busy} onClick={() => changeRegistration('DELETE')}>Отменить запись</button>}
            {!registrationOpen(event) && !registration && <p className="muted">Регистрация закрыта.</p>}
            {isStudent && registration && <Link className="text-link" to="/me/events">Мои мероприятия</Link>}
          </div>}
        </aside>
      </div>
    </>}
    {ticket && <TicketDialog registration={ticket} token={session.token} onClose={() => setTicket(null)} />}
  </div>;
}
