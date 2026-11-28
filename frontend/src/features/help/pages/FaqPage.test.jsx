import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';

import FaqPage from './FaqPage';

function renderPage() {
  return render(
    <MemoryRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <FaqPage />
    </MemoryRouter>,
  );
}

test('groups questions by topic with a link to each topic', () => {
  renderPage();

  const topics = screen.getByRole('navigation', { name: 'FAQ topics' });
  expect(
    within(topics)
      .getAllByRole('link')
      .map((link) => link.textContent),
  ).toEqual([
    'Points',
    'Catalog and purchases',
    'Sponsors',
    'Account and security',
    'Signing out for inactivity',
  ]);
  expect(within(topics).getByRole('link', { name: 'Points' })).toHaveAttribute(
    'href',
    '#faq-points',
  );
  expect(screen.getByRole('region', { name: 'Points' })).toBeInTheDocument();
  expect(document.title).toBe('FAQ | Good Driver Incentive Program');
});

test('answers open when their question is chosen', async () => {
  renderPage();
  const question = screen.getByText('Why was I signed out?');
  const answer = screen.getByText(/Sponsors: after 30 minutes without activity/);

  expect(answer).not.toBeVisible();
  await userEvent.click(question);
  expect(answer).toBeVisible();
});

test('answers link to the pages they mention', () => {
  renderPage();
  const privacy = screen.getByRole('link', { name: 'Privacy notice', hidden: true });
  expect(privacy).toHaveAttribute('href', '/privacy');
});
