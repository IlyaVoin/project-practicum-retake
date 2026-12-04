import { randomUUID } from 'node:crypto';
import { expect, test as base } from '@playwright/test';

const password = 'CampusDemo2026';
const firstStudent = 'student@campus.example';
const secondStudent = 'student2@campus.example';

const test = base.extend({
  event: async ({ request }, use) => {
    const login = await request.post('/api/auth/login', {
      data: { email: 'organizer@campus.example', password },
    });
    await expect(login).toBeOK();
    const { access_token } = await login.json();
    const headers = { Authorization: `Bearer ${access_token}` };
    const response = await request.get('/api/catalog/options');
    await expect(response).toBeOK();
    const { categories, venues, tags } = await response.json();
    const category = categories.find(item => item.name === 'Спорт');
    const startsAt = new Date(Date.now() + 48 * 60 * 60 * 1000);
    const endsAt = new Date(startsAt.getTime() + 2 * 60 * 60 * 1000);
    const title = `Тренировка по настольному теннису ${randomUUID().slice(0, 8)}`;
    const created = await request.post('/api/manage/events', {
      headers,
      data: {
        title, description: 'Занятие для студентов в спортивном корпусе.',
        category_id: category.id, venue_id: venues[0].id, tag_ids: [tags[0].id],
        starts_at: startsAt.toISOString(), ends_at: endsAt.toISOString(), capacity: 1,
      },
    });
    await expect(created).toBeOK();
    const { id } = await created.json();
    const statusUrl = `/api/manage/events/${id}/status`;

    try {
      const published = await request.patch(statusUrl, { headers, data: { status: 'published' } });
      await expect(published).toBeOK();
      await use({ id, title, category: category.name });
    } finally {
      const cancelled = await request.patch(statusUrl, { headers, data: { status: 'cancelled' } });
      await expect(cancelled).toBeOK();
      await expect(await request.post('/api/auth/logout', { headers })).toBeOK();
    }
  },
});

async function signIn(page, email) {
  await page.getByLabel('Электронная почта').fill(email);
  await page.getByLabel('Пароль', { exact: true }).fill(password);
  await page.getByRole('button', { name: 'Войти', exact: true }).click();
}

async function openMyEvents(page) {
  await page.getByRole('navigation').getByRole('link', { name: 'Мои мероприятия' }).click();
  await expect(page.getByRole('heading', { name: 'Мои мероприятия' })).toBeVisible();
}

async function expectTicket(page) {
  const dialog = page.getByRole('dialog', { name: 'Ваш QR-билет' });
  await expect(dialog).toBeVisible();
  const image = dialog.getByRole('img', { name: 'QR-код билета' });
  await expect(image).toBeVisible();
  await expect.poll(() => image.evaluate(element => element.naturalWidth)).toBeGreaterThan(0);
}

test('десктоп: главная, фильтры, запись и QR-билет в личном кабинете', async ({ page, event }) => {
  await page.setViewportSize({ width: 1366, height: 900 });
  await page.goto('/');
  await page.getByRole('link', { name: 'Открыть каталог' }).click();
  await page.getByLabel('Поиск', { exact: true }).fill(event.title);
  await page.getByLabel('Категория', { exact: true }).selectOption({ label: event.category });
  await page.getByRole('checkbox', { name: 'Есть свободные места' }).check();
  const filtered = page.waitForResponse(response => {
    const url = new URL(response.url());
    return url.pathname === '/api/events' && url.searchParams.get('q') === event.title
      && url.searchParams.has('category_id') && url.searchParams.get('available') === 'true'
      && response.ok();
  });
  await page.getByRole('button', { name: 'Применить' }).click();
  await filtered;
  await expect(page.getByRole('region', { name: 'Результаты поиска' }).getByRole('article')).toHaveCount(1);
  await page.getByRole('link', { name: event.title, exact: true }).click();
  await page.getByRole('link', { name: 'Войти для записи' }).click();
  await signIn(page, firstStudent);

  await page.getByRole('button', { name: 'Записаться', exact: true }).click();
  await expectTicket(page);
  await page.keyboard.press('Escape');
  await openMyEvents(page);
  const registration = page.getByRole('article').filter({ hasText: event.title });
  await expect(registration.getByText('Вы записаны', { exact: true })).toBeVisible();
  await registration.getByRole('button', { name: 'QR-билет' }).click();
  await expectTicket(page);
});

test.describe('мобильный экран', () => {
  test.use({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });

  test('лист ожидания, освобождение места и появление QR-билета', async ({ page, request, event }) => {
    const login = await request.post('/api/auth/login', { data: { email: firstStudent, password } });
    await expect(login).toBeOK();
    const { access_token } = await login.json();
    const headers = { Authorization: `Bearer ${access_token}` };
    const registrationUrl = `/api/events/${event.id}/registration`;
    const occupied = await request.post(registrationUrl, { headers });
    await expect(occupied).toBeOK();
    expect((await occupied.json()).status).toBe('confirmed');

    try {
      await page.goto(`/events/${event.id}`);
      await page.getByRole('link', { name: 'Войти для записи' }).click();
      await signIn(page, secondStudent);
      await page.getByRole('button', { name: 'Встать в лист ожидания' }).click();
      await expect(page.getByText('Место в очереди 1', { exact: true })).toBeVisible();
      await openMyEvents(page);
      const registration = page.getByRole('article').filter({ hasText: event.title });
      await expect(registration.getByText('Лист ожидания', { exact: true })).toBeVisible();
      await expect(registration.getByRole('button', { name: 'QR-билет' })).toHaveCount(0);
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(
        await page.evaluate(() => window.innerWidth),
      );

      await expect(await request.delete(registrationUrl, { headers })).toBeOK();
      await page.reload();
      await expect(registration.getByText('Вы записаны', { exact: true })).toBeVisible();
      await registration.getByRole('button', { name: 'QR-билет' }).click();
      await expectTicket(page);
    } finally {
      await expect(await request.post('/api/auth/logout', { headers })).toBeOK();
    }
  });
});

test('новый студент создаёт аккаунт с карточки и получает билет', async ({ page, event }) => {
  await page.goto(`/events/${event.id}`);
  await page.getByRole('link', { name: 'Войти для записи' }).click();
  await page.getByRole('link', { name: 'Зарегистрироваться' }).click();
  await expect(page.getByRole('heading', { name: 'Регистрация' })).toBeVisible();
  await page.getByLabel('Имя и фамилия').fill('Дарья Новикова');
  await page.getByLabel('Электронная почта').fill(`student-${randomUUID()}@example.com`);
  await page.getByLabel('Пароль').fill('NewCampus2026!');
  await page.getByRole('button', { name: 'Создать аккаунт' }).click();
  await expect(page).toHaveURL(new RegExp(`/events/${event.id}$`));
  await page.getByRole('button', { name: 'Записаться', exact: true }).click();
  await expectTicket(page);
  await page.keyboard.press('Escape');
  await openMyEvents(page);
  await expect(page.getByRole('heading', { name: event.title })).toBeVisible();
});

for (const email of [firstStudent, 'organizer@campus.example', 'admin@campus.example']) {
  test(`разделы личного кабинета доступны для ${email}`, async ({ page }) => {
    await page.goto('/login');
    await signIn(page, email);
    const cabinet = page.getByRole('navigation', { name: 'Личный кабинет' });
    await cabinet.getByRole('link', { name: 'Настройки профиля' }).click();
    await expect(page.getByRole('heading', { name: 'Профиль' })).toBeVisible();
    await page.getByRole('button', { name: 'Сохранить', exact: true }).click();
    await expect(page.getByText('Настройки сохранены.')).toBeVisible();
    await cabinet.getByRole('link', { name: 'История действий' }).click();
    await expect(page.getByText('Настройки профиля обновлены', { exact: true }).first()).toBeVisible();
    await cabinet.getByRole('link', { name: 'Уведомления' }).click();
    await expect(page.getByRole('heading', { name: 'Уведомления' })).toBeVisible();
  });
}
