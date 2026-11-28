import { useCallback } from 'react';
import { Link } from 'react-router-dom';

import { getPointHistory, getPurchases } from 'api';
import { AccountIcon, CatalogIcon, PointsIcon, PurchasesIcon } from 'components/primitives/Icons';
import useApiRequest from 'hooks/useApiRequest';
import { PointHistoryList } from 'features/points';
import useDriverPointsRefresh from 'features/cart/useDriverPointsRefresh';
import { membershipStatus, useActiveSponsor } from 'features/sponsors';
import DashboardCard from './DashboardCard';
import DashboardSkeleton from './DashboardSkeleton';
import QuickActions, { QuickActionTile } from './QuickActions';
import SectionError from './SectionError';
import WelcomeHeader from './WelcomeHeader';

const RECENT_ACTIVITY = 5;
const RECENT_PURCHASES = 5;

const visitFormat = new Intl.DateTimeFormat('en-US', { dateStyle: 'medium', timeStyle: 'short' });
const purchaseDate = new Intl.DateTimeFormat('en-US', { dateStyle: 'medium' });

const isAfter = (value, since) => Boolean(since) && new Date(value) > new Date(since);

function countText(count, shown, limit, noun) {
  // Only the most recent entries are loaded, so a full page of new ones may be more.
  const amount = count === limit && shown === limit ? `${count}+` : String(count);
  return `${amount} ${count === 1 ? noun : `${noun}s`}`;
}

/** What changed since the driver last signed in, from the activity shown on this page. */
function SinceLastVisit({ since, points, purchases }) {
  if (!since || !points || !purchases) return null;
  const newPoints = points.filter((entry) => isAfter(entry.changed_at, since)).length;
  const newPurchases = purchases.filter((purchase) => isAfter(purchase.completed_at, since)).length;
  const when = visitFormat.format(new Date(since));
  return (
    <section className="card home-since-visit" aria-labelledby="home-since-visit-heading">
      <h2 id="home-since-visit-heading">Since your last visit</h2>
      <p>
        {newPoints || newPurchases ? (
          <>
            Since {when}: {countText(newPoints, points.length, RECENT_ACTIVITY, 'point change')} and{' '}
            {countText(newPurchases, purchases.length, RECENT_PURCHASES, 'purchase')}. New items are
            marked below.
          </>
        ) : (
          <>Nothing new since {when}.</>
        )}
      </p>
    </section>
  );
}

function RecentPurchases({ purchases, since }) {
  if (!purchases.length) {
    return (
      <p className="point-history-empty">
        No purchases yet. Rewards you buy from the <Link to="/catalog">catalog</Link> will appear
        here.
      </p>
    );
  }
  return (
    <ul className="home-purchases">
      {purchases.map((purchase) => {
        const itemCount = purchase.items.reduce((total, item) => total + item.quantity, 0);
        return (
          <li
            className={`home-purchase${isAfter(purchase.completed_at, since) ? ' is-new' : ''}`}
            key={purchase.id}
          >
            <Link className="home-purchase-link" to={`/purchases/${purchase.id}`}>
              <span className="home-purchase-name">
                {purchase.items[0]?.product_name || 'Purchase'}
                {purchase.items.length > 1 && ` and ${purchase.items.length - 1} more`}
              </span>
              <span className="home-purchase-meta">
                <time dateTime={purchase.completed_at}>
                  {purchaseDate.format(new Date(purchase.completed_at))}
                </time>{' '}
                · {itemCount} {itemCount === 1 ? 'item' : 'items'}
              </span>
            </Link>
            <span className="home-purchase-points">
              {Number(purchase.total_points).toLocaleString('en-US')} pts
            </span>
            {isAfter(purchase.completed_at, since) && <span className="badge badge-new">New</span>}
          </li>
        );
      })}
    </ul>
  );
}

function guidanceFor(memberships, approved) {
  if (approved.length) return null;
  const pending = memberships.filter((membership) => membership.status === 'pending');
  if (pending.length) {
    const names = pending.map((membership) => membership.sponsor.name).join(', ');
    return `${names} must approve your application before you can earn or spend points.`;
  }
  return 'Apply to a sponsor to start earning points.';
}

/** One card per sponsor. Points never mix, so there is deliberately no total. */
function SponsorStandings({ memberships, activeSponsor }) {
  if (!memberships.length) {
    return (
      <section className="card home-no-sponsors">
        <p>You aren't with any sponsor yet.</p>
        <Link className="button button-primary" to="/sponsors">
          Apply to a sponsor
        </Link>
      </section>
    );
  }
  return (
    <section className="stat-grid home-sponsor-stats" aria-label="Your sponsors">
      {memberships.map((membership) => {
        const { label, badge } = membershipStatus(membership.status);
        const approved = membership.status === 'approved';
        const active = activeSponsor?.sponsor.id === membership.sponsor.id;
        return (
          <div
            className={`stat home-sponsor-stat${active ? ' stat-highlight' : ''}`}
            key={membership.sponsor.id}
          >
            <span className="stat-label">{membership.sponsor.name}</span>
            <strong className={approved ? 'stat-value' : 'stat-value home-stat-badge'}>
              {approved ? (
                <>
                  {Number(membership.point_balance || 0).toLocaleString()} <small>pts</small>
                </>
              ) : (
                <span className={`badge badge-dot ${badge}`}>{label}</span>
              )}
            </strong>
            <small className="stat-note">
              {active ? 'Shopping now' : approved ? 'Approved' : 'No points until approved'}
            </small>
          </div>
        );
      })}
    </section>
  );
}

export default function DriverHome({ user }) {
  const sponsors = useActiveSponsor();
  const activity = useApiRequest(
    useCallback(() => getPointHistory({ limit: RECENT_ACTIVITY }), []),
  );
  // The purchase list follows the sponsor the driver is shopping with; switching
  // sponsors happens on another page, so returning here loads it fresh.
  const purchases = useApiRequest(useCallback(() => getPurchases(1), []));
  useDriverPointsRefresh(sponsors.reload, activity.reload, purchases.reload);
  // Only the person who signed in has a previous visit; View-As leaves it empty.
  const since = user?.session?.previous_sign_in || null;
  const recentPurchases = purchases.data?.results?.slice(0, RECENT_PURCHASES);
  const { memberships, approved, activeSponsor, loaded } = sponsors;
  const guidance = loaded ? guidanceFor(memberships, approved) : null;

  return (
    <div className="home-dashboard">
      <WelcomeHeader user={user} organization={activeSponsor?.sponsor.name} />

      <QuickActions subtitle="Jump to the part of the program you need.">
        <div className="home-action-tiles">
          <QuickActionTile
            to="/account"
            icon={AccountIcon}
            label="My profile"
            description="Name, contact info, and password"
          />
          <QuickActionTile
            to="/points"
            icon={PointsIcon}
            label="My points"
            description="Balance and full point history"
          />
          <QuickActionTile
            to="/catalog"
            icon={CatalogIcon}
            label="Catalog"
            description="Browse and redeem rewards"
          />
          <QuickActionTile
            to="/purchases"
            icon={PurchasesIcon}
            label="Purchases"
            description="Orders you've placed"
          />
        </div>
        <Link className="button" to="/sponsors">
          Apply to more sponsors
        </Link>
      </QuickActions>

      {guidance && memberships.length > 0 && (
        <p className="banner banner-warning home-guidance" role="status">
          {guidance}
        </p>
      )}

      {!loaded && sponsors.status === 'loading' ? (
        <DashboardSkeleton count={3} type="stats" />
      ) : !loaded ? (
        <section className="card">
          <SectionError
            error={sponsors.error}
            onRetry={sponsors.reload}
            title="Your sponsors couldn't be loaded"
          />
        </section>
      ) : (
        <SponsorStandings memberships={memberships} activeSponsor={activeSponsor} />
      )}

      <SinceLastVisit since={since} points={activity.data} purchases={recentPurchases} />

      <DashboardCard
        action={<Link to="/points">See all points</Link>}
        subtitle="Your five most recent changes. Times are in your local time zone."
        title="Recent point activity"
      >
        {activity.error && !activity.data ? (
          <SectionError
            error={activity.error}
            onRetry={activity.reload}
            title="Recent activity couldn't be loaded"
          />
        ) : activity.data ? (
          <PointHistoryList
            detailStyle
            entries={activity.data}
            newSince={since}
            emptyText="No point changes yet. Your sponsor's awards and deductions will appear here."
          />
        ) : (
          <DashboardSkeleton type="activity" />
        )}
      </DashboardCard>

      <DashboardCard
        action={<Link to="/purchases">See all purchases</Link>}
        subtitle={
          activeSponsor
            ? `Your latest rewards from ${activeSponsor.sponsor.name}.`
            : 'Your latest rewards.'
        }
        title="Recent purchases"
      >
        {purchases.error && !purchases.data ? (
          <SectionError
            error={purchases.error}
            onRetry={purchases.reload}
            title="Recent purchases couldn't be loaded"
          />
        ) : recentPurchases ? (
          <RecentPurchases purchases={recentPurchases} since={since} />
        ) : (
          <DashboardSkeleton type="activity" />
        )}
      </DashboardCard>
    </div>
  );
}
