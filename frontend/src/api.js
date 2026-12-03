export class ApiError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

async function request(path, { token, body, method = 'GET', signal } = {}) {
  const headers = {};
  if (token) headers.Authorization = `Bearer ${token}`;
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  const response = await fetch(`/api${path}`, {
    method,
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
    signal,
  });
  if (!response.ok) {
    const error = await response.json().catch(() => null);
    throw new ApiError(response.status, typeof error?.detail === 'string'
      ? error.detail
      : response.status === 422 ? 'Проверьте введённые данные.' : 'Сервис временно недоступен.');
  }
  return response;
}

export async function api(path, options) {
  const response = await request(path, options);
  return response.status === 204 ? null : response.json();
}

export async function ticketImage(id, token, signal) {
  const response = await request(`/me/registrations/${id}/qr`, { token, signal });
  return response.blob();
}

export function errorMessage(error) {
  return error instanceof ApiError ? error.message : 'Не удалось связаться с CampusEvents.';
}

export function withQuery(path, fields) {
  const params = new URLSearchParams(Object.entries(fields).filter(([, value]) => value !== '' && value != null));
  return params.size ? `${path}?${params}` : path;
}
