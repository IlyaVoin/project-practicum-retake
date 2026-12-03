import { useState } from 'react';
import { CalendarDays, Plus, Users } from 'lucide-react';
import { api, withQuery } from './api';
import { formatDate, formatTime, localDateTime } from './format';
import { useAction, useResource } from './hooks';
import { CatalogFilters } from './catalog';
import { Alert, Empty, Loading, OptionSelect, PageHeading, Status } from './ui';

function EventEditor({ event, options, token, onSaved, onClose }) {
  const action = useAction();
  const [capacity, setCapacity] = useState(event?.capacity ?? 30);

  async function save(formEvent) {
    formEvent.preventDefault();
    const form = new FormData(formEvent.currentTarget);
    const data = {
      title: form.get('title'),
      description: form.get('description'),
      category_id: Number(form.get('category_id')),
      venue_id: Number(form.get('venue_id')),
      tag_ids: form.getAll('tags').map(Number),
      starts_at: form.get('starts_at') + ':00+05:00',
      ends_at: form.get('ends_at') + ':00+05:00',
      capacity: Number(capacity),
    };
    const result = await action.run(() => api(event ? `/manage/events/${event.id}` : '/manage/events', {
      token, body: data, method: event ? 'PUT' : 'POST',
    }));
    if (result) onSaved(result);
  }

  const selectedTags = new Set(event?.tags.map(tag => tag.id));
  return <form className="panel stack" onSubmit={save}>
    <h2>{event ? 'Редактирование мероприятия' : 'Новое мероприятие'}</h2>
    <Alert error={action.error} />
    <label>Название<input name="title" defaultValue={event?.title} maxLength={160} required /></label>
    <label>Описание<textarea name="description" defaultValue={event?.description} rows="4" maxLength={4000} required /></label>
    <div className="form-grid">
      <label>Категория<OptionSelect aria-label="Категория" name="category_id" options={options?.categories} defaultValue={event?.category_id} placeholder="Выберите категорию" required /></label>
      <label>Площадка<OptionSelect aria-label="Площадка" name="venue_id" options={options?.venues} defaultValue={event?.venue_id} placeholder="Выберите площадку" required /></label>
      <label>Начало по Екатеринбургу<input name="starts_at" type="datetime-local" defaultValue={localDateTime(event?.starts_at)} required /></label>
      <label>Окончание по Екатеринбургу<input name="ends_at" type="datetime-local" defaultValue={localDateTime(event?.ends_at)} required /></label>
      <label>Лимит мест<input name="capacity" type="number" value={capacity} onChange={change => setCapacity(change.target.value)} min="1" max="100000" readOnly={event?.status === 'published'} required /></label>
    </div>
    <fieldset><legend>Теги</legend><div className="tags">{options?.tags.map(tag => (
      <label className="checkbox-label" key={tag.id}><input type="checkbox" name="tags" value={tag.id} defaultChecked={selectedTags.has(tag.id)} /> {tag.name}</label>
    ))}</div></fieldset>
    <div className="actions">
      <button className="button button-primary" disabled={action.busy}>Сохранить</button>
      <button type="button" className="button button-outline" onClick={onClose}>Отмена</button>
    </div>
  </form>;
}

function Participants({ event, token }) {
  const [filters, setFilters] = useState({});
  const [revision, setRevision] = useState(0);
  const [checkIn, setCheckIn] = useState(null);
  const action = useAction();
  const path = `/manage/events/${event.id}`;
  const list = useResource(withQuery(path + '/participants', filters), token, revision);

  function apply(formEvent) {
    formEvent.preventDefault();
    const values = Object.fromEntries(new FormData(formEvent.currentTarget));
    setFilters({
      ...values,
      registered_from: values.registered_from ? values.registered_from + 'T00:00:00+05:00' : '',
      registered_to: values.registered_to ? values.registered_to + 'T23:59:59.999999+05:00' : '',
    });
  }

  async function verify(formEvent) {
    formEvent.preventDefault();
    setCheckIn(null);
    const form = formEvent.currentTarget;
    const code = new FormData(form).get('code');
    const result = await action.run(() => api(path + '/check-ins', { token, method: 'POST', body: { code } }));
    if (result) {
      setCheckIn(result);
      setRevision(value => value + 1);
      form.reset();
    }
  }

  return <div className="stack">
    <section className="panel stack compact">
      <h2>Участники · {event.title}</h2>
      <p className="muted">Подтверждено {event.confirmed_count} · В очереди {event.waitlisted_count} · Лимит {event.capacity}</p>
      {event.status === 'published' && <form className="inline-form" onSubmit={verify}>
        <label>Код из QR-билета<input name="code" placeholder="Вставьте отсканированный код" maxLength={128} required /></label>
        <button className="button button-primary" disabled={action.busy}>Подтвердить вход</button>
      </form>}
      <Alert error={action.error} />
      {checkIn && <p className="notice-success" role="status">Вход подтверждён · {checkIn.full_name}</p>}
    </section>
    <form className="filter-panel account-filters" onSubmit={apply}>
      <label>Имя или почта<input name="q" type="search" /></label>
      <label>Статус<select name="status"><option value="">Все статусы</option><option value="confirmed">Подтверждено</option><option value="waitlisted">Лист ожидания</option><option value="cancelled">Отменено</option></select></label>
      <label>Посещение<select name="attended"><option value="">Все участники</option><option value="true">Посещено</option><option value="false">Без отметки</option></select></label>
      <label>Запись с<input name="registered_from" type="date" /></label>
      <label>Запись по<input name="registered_to" type="date" /></label>
      <div className="actions"><button type="reset" className="button button-plain" onClick={() => setFilters({})}>Сбросить</button><button className="button button-dark">Применить</button></div>
    </form>
    <Alert error={list.error} />
    {list.loading && <Loading />}
    {list.data?.length === 0 && <Empty>Подходящих записей пока нет.</Empty>}
    {list.data?.map(person => <article className="panel participant" key={person.registration_id}>
      <div><strong>{person.full_name}</strong><p className="muted">{person.email}</p></div>
      <Status status={person.status} />
      {person.checked_in_at && <p>Вход в {formatTime(person.checked_in_at)}</p>}
    </article>)}
  </div>;
}

export function Management({ session }) {
  const options = useResource('/catalog/options');
  const [filters, setFilters] = useState({});
  const [filterKey, setFilterKey] = useState(0);
  const [revision, setRevision] = useState(0);
  const [mode, setMode] = useState('list');
  const [selected, setSelected] = useState(null);
  const [pendingCancel, setPendingCancel] = useState(null);
  const [page, setPage] = useState(0);
  const pageSize = 12;
  const list = useResource(withQuery('/manage/events', { ...filters, offset: page * pageSize, limit: pageSize + 1 }), session.token, revision);
  const statusAction = useAction();
  const isAdmin = session.user.role === 'admin';

  function refresh() {
    setRevision(value => value + 1);
  }

  async function setStatus(id, status) {
    const result = await statusAction.run(() => api(`/manage/events/${id}/status`, {
      method: 'PATCH', body: { status }, token: session.token,
    }));
    if (result) {
      setPendingCancel(null);
      refresh();
    }
  }

  function open(newMode, event = null) {
    setSelected(event);
    setMode(newMode);
  }

  return <div className="container page">
    {mode !== 'list' && <button className="back-link button-plain" onClick={() => open('list')}>‹ К списку мероприятий</button>}
    <div className="section-heading">
      <PageHeading title={isAdmin ? 'Администрирование' : 'Кабинет организатора'}>{isAdmin ? 'Управление всеми мероприятиями кампуса.' : 'Публикуйте события и управляйте записями участников.'}</PageHeading>
      {mode === 'list' && <button className="button button-primary" onClick={() => open('editor')}><Plus size={18} /> Создать мероприятие</button>}
    </div>
    <Alert error={options.error} />
    {mode === 'editor' && <EventEditor event={selected} options={options.data} token={session.token} onClose={() => open('list')} onSaved={() => { refresh(); open('list'); }} />}
    {mode === 'participants' && <Participants event={selected} token={session.token} />}
    {mode === 'list' && <div className="stack">
      {options.loading ? <Loading /> : <CatalogFilters key={filterKey} options={options.data} values={filters}
        availability={false} onSubmit={next => { setFilters(next); setPage(0); }}
        onReset={() => { setFilters({}); setFilterKey(value => value + 1); setPage(0); }} />}
      <Alert error={statusAction.error || list.error} />
      {list.loading && <Loading />}
      {list.data?.length === 0 && <Empty>Подходящих мероприятий пока нет.</Empty>}
      {list.data?.slice(0, pageSize).map(event => {
        const future = new Date(event.starts_at) > new Date();
        return <article className="panel personal-event" key={event.id}>
          <div>
            <Status status={event.status} />
            <h2>{event.title}</h2>
            <p className="metadata"><CalendarDays size={17} />{formatDate(event.starts_at)}, {formatTime(event.starts_at)} · {event.venue}</p>
            <p className="metadata"><Users size={17} />{event.confirmed_count} из {event.capacity} · В очереди {event.waitlisted_count}</p>
          </div>
          <div className="actions">
            <button className="button button-outline" onClick={() => open('participants', event)}>Участники</button>
            {(event.status === 'draft' || (event.status === 'published' && future)) && <button className="button button-outline" onClick={() => open('editor', event)}>Изменить</button>}
            {event.status === 'draft' && future && <button className="button button-dark" disabled={statusAction.busy} onClick={() => setStatus(event.id, 'published')}>Опубликовать</button>}
            {event.status === 'published' && future && (pendingCancel === event.id ? <>
              <button className="button button-danger" disabled={statusAction.busy} onClick={() => setStatus(event.id, 'cancelled')}>Подтвердить отмену</button>
              <button className="button button-plain" onClick={() => setPendingCancel(null)}>Назад</button>
            </> : <button className="button button-plain" onClick={() => setPendingCancel(event.id)}>Отменить</button>)}
          </div>
        </article>;
      })}
      {(page > 0 || list.data?.length > pageSize) && <div className="pagination">
        <button className="button button-outline" disabled={!page} onClick={() => setPage(value => value - 1)}>Назад</button>
        <span>Страница {page + 1}</span>
        <button className="button button-outline" disabled={!list.data || list.data.length <= pageSize} onClick={() => setPage(value => value + 1)}>Далее</button>
      </div>}
    </div>}
  </div>;
}
