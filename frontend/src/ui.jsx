import { useEffect, useRef, useState } from 'react';
import { BookOpen, CalendarDays, Code2, Film, MapPin, Monitor, Ticket, Trophy, X } from 'lucide-react';
import { Link } from 'react-router-dom';
import { errorMessage, ticketImage } from './api';
import { formatDate, formatDay, formatMonth, formatTime, statusNames } from './format';

const categories = {
  'Лекции': ['olive', BookOpen],
  'Хакатоны': ['lilac', Code2],
  'Спорт': ['sand', Trophy],
  'Культура': ['rose', Film],
  'Мастер-классы': ['blue', Monitor],
};

export function Brand() {
  return <Link className="brand" to="/" aria-label="CampusEvents, главная">
    <span className="brand-icon"><CalendarDays size={19} /></span> Campus<span>Events</span>
  </Link>;
}

export function PageHeading({ title, children }) {
  return <header className="page-heading"><h1>{title}</h1>{children && <p>{children}</p>}</header>;
}

export function Alert({ error }) {
  return error ? <p className="alert" role="alert">{error}</p> : null;
}

export function Loading() {
  return <p className="loading" role="status">Загрузка…</p>;
}

export function Empty({ children }) {
  return <div className="empty">{children}</div>;
}

export function Status({ status }) {
  return <span className={`pill status-${status}`}>{statusNames[status] ?? status}</span>;
}

export function EventCard({ event }) {
  const [color, Icon] = categories[event.category] ?? ['olive', CalendarDays];
  return <article className="event-card">
    <div className={`card-art art-${color}`}>
      <div className="date-badge"><strong>{formatDay(event.starts_at)}</strong><span>{formatMonth(event.starts_at)}</span></div>
      <Icon className="category-icon" size={58} strokeWidth={1.25} aria-hidden="true" />
    </div>
    <div className="event-body">
      <span className="event-category">{event.category}</span>
      <h3><Link to={`/events/${event.id}`}>{event.title}</Link></h3>
      <p className="metadata"><MapPin size={16} />{event.venue}</p>
      <p className="metadata"><CalendarDays size={16} />{formatDate(event.starts_at)}, {formatTime(event.starts_at)}</p>
    </div>
  </article>;
}

export function EventGrid({ events }) {
  return <div className="event-grid">{events.map(event => <EventCard key={event.id} event={event} />)}</div>;
}

export function OptionSelect({ options, placeholder, ...props }) {
  return <select {...props}>
    <option value="">{placeholder}</option>
    {options?.map(option => <option key={option.id} value={option.id}>{option.name}</option>)}
  </select>;
}

export function TicketDialog({ registration, token, onClose }) {
  const dialog = useRef(null);
  const [url, setUrl] = useState('');
  const [error, setError] = useState(null);

  useEffect(() => {
    const element = dialog.current;
    element.showModal();
    return () => element.close();
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    let objectUrl;
    ticketImage(registration.id, token, controller.signal).then(blob => {
      if (controller.signal.aborted) return;
      objectUrl = URL.createObjectURL(blob);
      setUrl(objectUrl);
    }).catch(failure => {
      if (!controller.signal.aborted) setError(errorMessage(failure));
    });
    return () => {
      controller.abort();
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [registration.id, token]);

  return <dialog ref={dialog} className="ticket-dialog" aria-labelledby="ticket-title" onCancel={onClose}>
    <button className="icon-button close-dialog" type="button" aria-label="Закрыть билет" onClick={onClose}><X /></button>
    <Ticket size={25} aria-hidden="true" />
    <h2 id="ticket-title">Ваш QR-билет</h2>
    <p>{registration.title}<br />{formatDate(registration.starts_at)}, {formatTime(registration.starts_at)}</p>
    <Alert error={error} />
    {url ? <img className="ticket-qr" src={url} alt="QR-код билета" /> : !error && <Loading />}
    {url && <details><summary>Код для ручной проверки</summary><code>{registration.ticket_code}</code></details>}
    {url && <a className="button button-outline" href={url} download={`campusevents-${registration.id}.svg`}>Скачать билет</a>}
  </dialog>;
}
