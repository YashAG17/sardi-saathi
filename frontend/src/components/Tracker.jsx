// The reporter's live view of a delivery: who is coming, where they are on the road, and when they
// should reach. Positions come from the volunteer's phone every ~20 s while they are on the way.
import { ago, kmBetween, minutesLeft } from '../lib/api';
import { catOf, qtyText } from '../lib/categories';

const STEP = { approved: 0.06, picked_up: 0.18, on_the_way: 0.45, delivered: 1 };
const SPEED_KMH = 18; // city traffic on a scooter, rough

export function tripOf(c) {
  const dest = c.lat ? { lat: c.lat, lng: c.lng } : null;
  const left = kmBetween(c.tracker, dest);
  const total = kmBetween(c.tracker_start, dest);
  let progress = STEP[c.status] ?? 0;
  if (c.status === 'on_the_way' && left != null && total) progress = Math.min(0.95, Math.max(0.2, 1 - left / total));
  let mins = minutesLeft(c.eta_at);
  if (left != null) {
    const byRoad = Math.round((left * 1.3 / SPEED_KMH) * 60); // roads are ~30% longer than a straight line
    mins = mins == null ? byRoad : Math.min(mins, Math.max(byRoad, 1));
  }
  return { progress, left, mins };
}

export default function Tracker({ c }) {
  const cat = catOf(c.need);
  const { progress, left, mins } = tripOf(c);
  const done = c.status === 'delivered';
  const name = c.volunteer_name || 'Your volunteer';
  const what = c.what || qtyText(c.quantity, c.need); // one trip can carry several things
  const headline = done ? `${name} delivered ${what} ✓`
    : c.status === 'on_the_way' ? `${name} is on the way`
      : c.status === 'picked_up' ? `${name} has picked up ${what}`
        : `${name} will bring ${what}`;
  const map = c.tracker ? `https://www.openstreetmap.org/?mlat=${c.tracker.lat}&mlon=${c.tracker.lng}#map=16/${c.tracker.lat}/${c.tracker.lng}` : null;
  return (
    <div className={'tracker ' + c.status} style={{ '--c': cat.color, '--p': progress }}>
      <div className="tracker-head">
        <span className="tracker-avatar" aria-hidden="true">{name.slice(0, 1).toUpperCase()}</span>
        <div>
          <b>{headline}</b>
          <small>{done ? `at ${c.area || 'your spot'} · ${ago(c.delivered_at)}`
            : mins != null && c.status === 'on_the_way' ? `Reaching in about ${mins} min${left != null ? ` · ${left.toFixed(1)} km away` : ''}`
              : c.status === 'picked_up' ? 'Leaving soon from ' + (c.resource_name || 'the shelter')
                : 'Getting it ready at ' + (c.resource_name || 'the shelter')}</small>
        </div>
      </div>
      <div className="road" aria-hidden="true">
        <span className="road-start">⌂</span>
        <span className="road-line"><span className="road-done" /></span>
        <span className="rider">🛵</span>
        <span className="road-end">📍</span>
      </div>
      <ol className="trip-steps">
        {[['approved', 'Approved'], ['picked_up', 'Picked up'], ['on_the_way', 'On the way'], ['delivered', 'Delivered']].map(([k, l]) => {
          const at = (c.history || []).find((h) => h.status === k)?.at;
          return <li key={k} className={at ? 'done' : ''}><span />{l}{at && <small>{new Date(at * 1000).toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit' })}</small>}</li>;
        })}
      </ol>
      {!done && c.tracker && (
        <p className="tracker-foot"><span className="live-dot" /> location updated {ago(c.tracker.at)} · <a href={map} target="_blank" rel="noreferrer">see on map</a></p>
      )}
    </div>
  );
}
