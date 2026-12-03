const timeZone = 'Asia/Yekaterinburg';
const longDate = new Intl.DateTimeFormat('ru', { day: 'numeric', month: 'long', timeZone });
const shortMonth = new Intl.DateTimeFormat('ru', { month: 'short', timeZone });
const day = new Intl.DateTimeFormat('ru', { day: 'numeric', timeZone });
const localTime = new Intl.DateTimeFormat('ru', { hour: '2-digit', minute: '2-digit', timeZone });
const localDate = new Intl.DateTimeFormat('sv-SE', { year: 'numeric', month: '2-digit', day: '2-digit', timeZone });

export const formatDate = value => longDate.format(new Date(value));
export const formatTime = value => localTime.format(new Date(value));
export const formatDay = value => day.format(new Date(value));
export const formatMonth = value => shortMonth.format(new Date(value)).replace('.', '');
export const dateKey = value => localDate.format(new Date(value));
export const localDateTime = value => value ? `${dateKey(value)}T${formatTime(value)}` : '';

export const roleNames = { student: 'Студент', organizer: 'Организатор', admin: 'Администратор' };
export const statusNames = {
  confirmed: 'Вы записаны', waitlisted: 'Лист ожидания', cancelled: 'Отменено',
  draft: 'Черновик', published: 'Опубликовано',
};

export function registrationOpen(event) {
  return event.status === 'published' && new Date(event.starts_at) > new Date();
}

function escapeCalendar(value) {
  return value.replaceAll('\\', '\\\\').replace(/\r?\n/g, '\\n').replaceAll(';', '\\;').replaceAll(',', '\\,');
}

export function downloadCalendar(registration) {
  const compact = value => new Date(value).toISOString().replace(/[-:]/g, '').replace(/\.\d{3}/, '');
  const lines = [
    'BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//CampusEvents//Calendar//RU',
    'BEGIN:VEVENT', `UID:${registration.id}@campusevents`, `DTSTAMP:${compact(new Date())}`,
    `DTSTART:${compact(registration.starts_at)}`, `DTEND:${compact(registration.ends_at)}`,
    `SUMMARY:${escapeCalendar(registration.title)}`, `LOCATION:${escapeCalendar(registration.address)}`,
    'END:VEVENT', 'END:VCALENDAR', '',
  ];
  const url = URL.createObjectURL(new Blob([lines.join('\r\n')], { type: 'text/calendar;charset=utf-8' }));
  const link = document.createElement('a');
  link.href = url;
  link.download = `campusevents-${registration.event_id}.ics`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
