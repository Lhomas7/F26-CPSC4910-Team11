import { useEffect } from 'react';
import { Link } from 'react-router-dom';

import PageHeader from 'app/PageHeader';
import './FaqPage.css';

// Answers describe how the application behaves today. Keep them in step with
// the features they explain (for example SESSION_TIMEOUTS in the backend settings).
const SECTIONS = [
  {
    id: 'points',
    title: 'Points',
    questions: [
      {
        q: 'How do I earn points?',
        a: (
          <p>
            Your sponsor awards points for good driving, such as a safe week or a clean inspection.
            Each sponsor keeps its own balance for you, and you see it on the{' '}
            <Link to="/points">Points</Link> page.
          </p>
        ),
      },
      {
        q: 'Why did my point balance go down?',
        a: (
          <p>
            Points go down when you buy a reward or when a sponsor deducts points. Every change in
            your point history shows the reason and when it happened. A sponsor can undo a change
            made by mistake, and the undone change no longer counts toward your balance.
          </p>
        ),
      },
      {
        q: 'Can I use points from one sponsor with another?',
        a: (
          <p>
            No. Points from a sponsor can only be spent in that sponsor&apos;s catalog. If you
            belong to several sponsors, switch between them on the{' '}
            <Link to="/sponsors">My sponsors</Link> page.
          </p>
        ),
      },
    ],
  },
  {
    id: 'catalog',
    title: 'Catalog and purchases',
    questions: [
      {
        q: 'How do I buy a reward?',
        a: (
          <p>
            Choose <strong>Add to cart</strong> on a reward in the{' '}
            <Link to="/catalog">Catalog</Link>, open your cart, and choose{' '}
            <strong>Check out</strong>. You&apos;ll see the current point costs and your balance
            before you choose <strong>Confirm purchase</strong>. Points are spent only after you
            confirm.
          </p>
        ),
      },
      {
        q: 'What does “Featured” mean?',
        a: <p>Your sponsor marked that reward as one they especially want you to see.</p>,
      },
      {
        q: 'Why can’t I check out?',
        a: (
          <p>
            The cart tells you why. Usually you need more points, a reward is no longer available,
            or your sponsor hasn&apos;t approved your application yet.
          </p>
        ),
      },
      {
        q: 'What if a purchase says it wasn’t confirmed?',
        a: (
          <p>
            If the connection drops during checkout, the cart shows{' '}
            <strong>Purchase not confirmed</strong>. Choose <strong>Check purchase status</strong>{' '}
            to see whether it went through, or cancel the unfinished purchase. You&apos;re never
            charged twice for the same checkout.
          </p>
        ),
      },
      {
        q: 'Where can I see what I’ve bought?',
        a: (
          <p>
            Drivers can see every past purchase, its items, and the points spent on the{' '}
            <Link to="/purchases">Purchases</Link> page, and filter it by date.
          </p>
        ),
      },
    ],
  },
  {
    id: 'sponsors',
    title: 'Sponsors',
    questions: [
      {
        q: 'How do I join a sponsor?',
        a: (
          <p>
            Apply from the <Link to="/sponsors">My sponsors</Link> page. The sponsor reviews your
            application, and you can use their catalog once they approve it.
          </p>
        ),
      },
      {
        q: 'Can I belong to more than one sponsor?',
        a: (
          <p>
            Yes. Each sponsor keeps its own points and catalog for you. Choose which one you&apos;re
            shopping with on the My sponsors page.
          </p>
        ),
      },
      {
        q: 'I’m a sponsor. How do I award or deduct points?',
        a: (
          <p>
            Open the driver from <strong>Drivers</strong>, enter the amount and a reason, review the
            change, then confirm it. Your organization can set the smallest and largest amount
            allowed in one change on the <strong>Organization</strong> page.
          </p>
        ),
      },
      {
        q: 'Who do I contact with a question?',
        a: (
          <p>
            Drivers can choose the <strong>?</strong> help button at the bottom of the screen to see
            their sponsor&apos;s contact details and site support.
          </p>
        ),
      },
    ],
  },
  {
    id: 'account',
    title: 'Account and security',
    questions: [
      {
        q: 'I forgot my password. What do I do?',
        a: (
          <p>
            Choose <strong>Forgot password</strong> on the sign-in page and we&apos;ll email you a
            reset link. Administrator passwords can&apos;t be reset by email; another administrator
            sets a new one inside the application.
          </p>
        ),
      },
      {
        q: 'What is two-step verification?',
        a: (
          <p>
            After your password, you enter a code from an authenticator app, text message, or email.
            Set it up from your account page. Some sponsors require it for everyone in their
            program.
          </p>
        ),
      },
      {
        q: 'What does “Remember this device” do?',
        a: (
          <p>
            On a device you trust, it skips the verification code for 90 days. On a shared or public
            device, choose <strong>No, this is a shared or public device</strong> so the next person
            can&apos;t use your sign-in.
          </p>
        ),
      },
      {
        q: 'Who can see my information?',
        a: (
          <p>
            Each sponsor sees only its own records about you. The{' '}
            <Link to="/privacy">Privacy notice</Link> lists exactly what we store and who can see
            it.
          </p>
        ),
      },
    ],
  },
  {
    id: 'sign-out',
    title: 'Signing out for inactivity',
    questions: [
      {
        q: 'Why was I signed out?',
        a: (
          <>
            <p>To protect accounts, some sign-ins end after a period with no activity:</p>
            <ul>
              <li>Sponsors: after 30 minutes without activity.</li>
              <li>Administrators: after 15 minutes without activity, and always after 8 hours.</li>
              <li>Anyone on a shared or public device: after 15 minutes without activity.</li>
            </ul>
            <p>Drivers on a device they chose to remember aren&apos;t signed out for inactivity.</p>
          </>
        ),
      },
      {
        q: 'Do I lose anything when I’m signed out?',
        a: (
          <p>
            No. Your points, cart, and purchases are saved on the server. Sign in again to pick up
            where you left off.
          </p>
        ),
      },
    ],
  },
];

export default function FaqPage() {
  useEffect(() => {
    document.title = 'FAQ | Good Driver Incentive Program';
  }, []);

  return (
    <>
      <PageHeader
        title="Frequently asked questions"
        subtitle="Quick answers about using Good Driver"
      />
      <main className="faq-content">
        <nav className="card faq-topics" aria-label="FAQ topics">
          <h2>Topics</h2>
          <ul>
            {SECTIONS.map((section) => (
              <li key={section.id}>
                <a href={`#faq-${section.id}`}>{section.title}</a>
              </li>
            ))}
          </ul>
        </nav>
        <div className="faq-sections">
          {SECTIONS.map((section) => (
            <section
              className="faq-section"
              key={section.id}
              id={`faq-${section.id}`}
              aria-labelledby={`faq-${section.id}-heading`}
            >
              <h2 id={`faq-${section.id}-heading`}>{section.title}</h2>
              {section.questions.map(({ q, a }) => (
                <details className="card faq-item" key={q}>
                  <summary>{q}</summary>
                  <div className="faq-answer">{a}</div>
                </details>
              ))}
            </section>
          ))}
        </div>
      </main>
    </>
  );
}
