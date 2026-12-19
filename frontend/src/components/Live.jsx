// Live pieces of the home page: tonight's cold-wave alert (Open-Meteo data), the "people kept warm"
// counter, and the Santa parade of volunteers who just delivered something.
import { useEffect, useId, useRef, useState } from 'react';
import { ago } from '../lib/api';
import { catOf, qtyText } from '../lib/categories';
import { aqiWords, coldLevel, isColdNight, useWeather } from '../lib/weather';

const reduced = () => window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
const time = (iso) => (iso ? new Date(iso).toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit' }) : '');

/* ---------- Cold-wave alert: a strip like the notices pasted at railway stations */
export function WeatherAlert({ waiting, compact = false, forWho = 'public' }) {
  const w = useWeather();
  if (!w) return null;
  const cold = coldLevel(w.low);
  const urgent = isColdNight(w);
  const ask = forWho === 'volunteer'
    ? (waiting ? `${waiting} ${waiting === 1 ? 'request is' : 'requests are'} still open. Blankets and beds first tonight.` : 'Keep blankets and beds ready tonight.')
    : forWho === 'admin'
      ? 'Blankets, warm clothes and beds are shown first on the board tonight.'
      : urgent ? 'Seen someone sleeping outside? Pin it now. If you have a spare blanket, a shelter near you needs it.' : 'A calm night. Still, keep an eye out on your way home.';
  return (
    <div className={'cold-alert ' + cold.level + (compact ? ' compact' : '')} role={urgent ? 'alert' : 'status'}>
      <div className="cold-temp" aria-label={`Tonight's low ${w.low} degrees`}>
        <span className="thermo" aria-hidden="true"><i style={{ '--h': Math.max(8, Math.min(100, (w.low + 2) * 5)) + '%' }} /></span>
        <b>{w.low}°</b><small>tonight</small>
      </div>
      <div className="cold-body">
        <p className="cold-head"><span className="cold-badge">{cold.label}</span> {w.city} drops to {w.low}°C tonight
          {w.feels != null && <> · feels like {Math.round(w.feels)}° now</>}</p>
        {!compact && <p className="cold-ask">{ask}</p>}
        <p className="cold-meta">
          {w.sunset && <span>☾ Sun sets {time(w.sunset)}</span>}
          {w.aqi != null && <span>Air: AQI {Math.round(w.aqi)} ({aqiWords(w.aqi)}){w.aqi > 150 ? ', masks help too' : ''}</span>}
          <span className="cold-src">live data · Open-Meteo</span>
        </p>
      </div>
    </div>
  );
}

/* ---------- Rolling odometer digits (each digit slides to its new value) */
function Odometer({ value = 0, digits = 4 }) {
  const str = String(Math.max(0, value)).padStart(digits, '0');
  return (
    <span className="odo" aria-label={String(value)}>
      {str.split('').map((d, i) => (
        <span key={i} className="odo-d" aria-hidden="true"><span style={{ '--n': d }}>{'0123456789'.split('').map((n) => <i key={n}>{n}</i>)}</span></span>
      ))}
    </span>
  );
}

/** Big live number: people kept warm this winter, plus what is moving right now. */
export function LiveCounter({ stats }) {
  const [bump, setBump] = useState(false);
  const last = useRef(null);
  const helped = stats?.people_helped ?? 0;
  useEffect(() => {
    if (last.current != null && helped > last.current) { setBump(true); setTimeout(() => setBump(false), 1400); }
    last.current = helped;
  }, [helped]);
  return (
    <div className={'live-counter' + (bump ? ' bump' : '')}>
      <div className="live-main">
        <p className="live-kicker"><span className="live-dot" /> live · this winter</p>
        <Odometer value={helped} />
        <p className="live-label">people kept warm and fed</p>
      </div>
      <ul className="live-side">
        <li><b>{stats?.items_delivered ?? 0}</b><span>things handed over</span></li>
        <li className={stats?.on_the_way ? 'moving' : ''}><b>{stats?.on_the_way ?? 0}</b><span>on the way right now</span></li>
        <li><b>{stats?.open_cases ?? 0}</b><span>still waiting</span></li>
        <li><b>{stats?.helpers ?? 0}</b><span>helpers with stock</span></li>
      </ul>
    </div>
  );
}

/* ---------- Santa figure. The face is the volunteer's own photo if they chose to show it,
   otherwise a drawn face with their initial on the hat. Drawn here, not copied from anywhere. */
export function SantaFigure({ face, name = '', size = 120 }) {
  const id = useId().replace(/:/g, '');
  return (
    <svg className="santa-svg" viewBox="0 0 120 150" width={size} height={size * 1.25} aria-hidden="true">
      <defs><clipPath id={'f' + id}><circle cx="60" cy="58" r="22" /></clipPath></defs>
      {/* sack over the shoulder */}
      <path d="M86 78 q26 -6 28 22 q2 26 -22 28 q-20 0 -22 -22 z" fill="#c9a46a" stroke="#6b4c2a" strokeWidth="2" />
      <path d="M92 82 l8 -10" stroke="#6b4c2a" strokeWidth="3" strokeLinecap="round" />
      <rect x="95" y="96" width="12" height="10" fill="#2f6b4f" /><rect x="100" y="96" width="2.5" height="10" fill="#f4d35e" />
      {/* body */}
      <path d="M30 150 q-2 -52 30 -62 q32 10 30 62 z" fill="#c0392b" stroke="#7a1f14" strokeWidth="2" />
      <rect x="30" y="118" width="60" height="9" fill="#2b2b2b" /><rect x="54" y="116" width="12" height="13" rx="2" fill="#f4d35e" />
      <path d="M60 88 v28" stroke="#fffaf0" strokeWidth="5" />
      {/* face */}
      <circle cx="60" cy="58" r="23" fill="#f2c9a0" stroke="#7a1f14" strokeWidth="2" />
      {face ? <image href={face} x="38" y="36" width="44" height="44" clipPath={`url(#f${id})`} preserveAspectRatio="xMidYMid slice" />
        : <g><circle cx="52" cy="55" r="2.6" fill="#2b2b2b" /><circle cx="68" cy="55" r="2.6" fill="#2b2b2b" />
          <circle cx="47" cy="63" r="4" fill="#e89a8a" opacity=".7" /><circle cx="73" cy="63" r="4" fill="#e89a8a" opacity=".7" />
          <path d="M54 64 q6 5 12 0" stroke="#7a1f14" strokeWidth="2" fill="none" strokeLinecap="round" /></g>}
      {/* beard: only under the chin, so a real face stays visible */}
      <path d="M38 66 q4 30 22 32 q18 -2 22 -32 q-6 12 -22 12 q-16 0 -22 -12 z" fill="#fffaf0" stroke="#cfc6b6" strokeWidth="1.5" />
      {/* hat */}
      <path d="M34 44 q4 -30 34 -30 q18 2 24 22 l-6 2 q-6 -12 -16 -12 q-22 0 -26 22 z" fill="#c0392b" stroke="#7a1f14" strokeWidth="2" />
      <rect x="33" y="38" width="54" height="10" rx="5" fill="#fffaf0" stroke="#cfc6b6" />
      <circle cx="92" cy="38" r="7" fill="#fffaf0" stroke="#cfc6b6" />
      {!face && name && <text x="60" y="31" textAnchor="middle" fontSize="11" fontWeight="700" fill="#fffaf0">{name.slice(0, 1).toUpperCase()}</text>}
    </svg>
  );
}

/** "Santa aaye, tohfe laaye": volunteers who just delivered float by as Santas with their gift. */
export function SantaParade({ santas }) {
  const [open, setOpen] = useState(null);
  if (!santas?.length) return null;
  const row = santas.length < 4 ? [...santas, ...santas, ...santas] : santas;
  const still = reduced();
  return (
    <div className="parade" aria-label="Volunteers who delivered help recently">
      <div className={'parade-track' + (still ? ' still' : '')} style={{ '--n': row.length }}>
        {[...row, ...(still ? [] : row)].map((s, i) => {
          const c = catOf(s.need);
          return (
            <button type="button" key={i} className={'parade-santa' + (open === i ? ' open' : '')} style={{ '--d': (i % 5) * 0.6 + 's' }}
              onClick={() => setOpen(open === i ? null : i)} aria-label={`${s.name} brought ${(s.items?.length ? s.items : [s]).map((it) => qtyText(it.quantity, it.need)).join(' + ')} to ${s.area}`}>
              <span className="gift-bubble" style={{ '--c': c.color }}>
                <b>{s.name}</b> brought {(s.items?.length ? s.items : [s]).map((it) => qtyText(it.quantity, it.need)).join(' + ')}<small>{s.area} · {ago(s.at)}</small>
              </span>
              <SantaFigure face={s.face} name={s.name} size={96} />
            </button>
          );
        })}
      </div>
    </div>
  );
}

/* ---------- "Who's helping": one index card per shelter / NGO / home kitchen that opted in */
export function HelpersBoard({ helping }) {
  return (
    <div className="helpers-board">
      {helping.map((h, i) => {
        const given = Object.entries(h.given || {}).filter(([, n]) => n > 0);
        return (
          <article key={h.name + i} className="helper-card" style={{ '--tilt': [-1.2, 0.8, -0.4, 1.1][i % 4] + 'deg' }}>
            <span className={'helper-kind k-' + h.kind.toLowerCase().replace(/\s/g, '-')}>{h.kind}</span>
            <h3>{h.name}</h3>
            {h.area && <p className="muted small">{h.area}</p>}
            <p className="helper-given">{given.length
              ? <>Handed over: {given.map(([k, n]) => `${n} ${catOf(k).ticker}`).join(' · ')}</>
              : <span className="muted">First delivery coming soon</span>}</p>
            <p className="helper-shelf"><b>{h.on_shelf}</b> things on the shelf now</p>
          </article>
        );
      })}
    </div>
  );
}
