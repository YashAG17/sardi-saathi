// Components that look like the real work of a winter relief camp: luggage tags, notes pinned
// on a board, a railway split-flap board, stacked stock, parcel slips and rubber stamps.
// Interaction ideas inspired by React Bits (reactbits.dev): Counter, Click Spark, Marquee, Stack.
import { useEffect, useRef, useState } from 'react';
import { CATEGORIES, catOf } from '../lib/categories';
import { CategoryIcon } from './Icons';

const reduced = () => window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;

/* ---------- Snowfall: soft slate flakes that drift over the paper */
export function Snowfall() {
  const ref = useRef(null);
  useEffect(() => {
    if (reduced()) return undefined;
    const cv = ref.current; const ctx = cv.getContext('2d');
    let flakes = []; let raf; let dayCount = 0;
    const size = () => {
      const dpr = Math.min(devicePixelRatio || 1, 2);
      cv.width = innerWidth * dpr; cv.height = innerHeight * dpr; ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      dayCount = Math.min(110, Math.floor(innerWidth / 13)); // night mode adds more, bigger snow
      flakes = Array.from({ length: Math.min(170, Math.floor(innerWidth / 8)) }, () => ({
        x: Math.random() * innerWidth, y: Math.random() * innerHeight, r: Math.random() * 2.4 + 0.8,
        s: Math.random() * 0.5 + 0.2, w: Math.random() * 6, o: Math.random() * 0.35 + 0.25,
      }));
    };
    let night = false;
    const tick = () => {
      night = document.documentElement.dataset.theme === 'dark';
      if (!document.hidden) {
        ctx.clearRect(0, 0, innerWidth, innerHeight);
        const shown = night ? flakes.length : dayCount;
        for (let i = 0; i < shown; i += 1) {
          const f = flakes[i];
          f.y += night ? f.s * 1.4 : f.s; f.w += 0.012; f.x += Math.sin(f.w) * (night ? 0.5 : 0.3);
          if (f.y > innerHeight + 5) { f.y = -5; f.x = Math.random() * innerWidth; }
          ctx.globalAlpha = night ? Math.min(1, f.o + 0.4) : f.o; ctx.fillStyle = night ? '#f2f8ff' : '#7f9cbc';
          ctx.beginPath(); ctx.arc(f.x, f.y, night ? f.r * 1.25 : f.r, 0, 6.283); ctx.fill();
        }
      }
      raf = requestAnimationFrame(tick);
    };
    size(); tick(); addEventListener('resize', size);
    return () => { cancelAnimationFrame(raf); removeEventListener('resize', size); };
  }, []);
  return <canvas ref={ref} className="snowfall" aria-hidden="true" />;
}

/* ---------- ClickSpark: every click throws a few tiny snowflakes */
export function ClickSpark() {
  const [sparks, setSparks] = useState([]);
  useEffect(() => {
    if (reduced()) return undefined;
    const onClick = (e) => {
      const id = Math.random();
      setSparks((s) => [...s, { id, x: e.clientX, y: e.clientY }]);
      setTimeout(() => setSparks((s) => s.filter((x) => x.id !== id)), 650);
    };
    addEventListener('pointerdown', onClick);
    return () => removeEventListener('pointerdown', onClick);
  }, []);
  return (
    <div className="sparks" aria-hidden="true">
      {sparks.map((s) => (
        <span key={s.id} className="spark" style={{ left: s.x, top: s.y }}>
          {Array.from({ length: 6 }, (_, k) => <i key={k} style={{ '--a': k * 60 + 'deg' }}>❄</i>)}
        </span>
      ))}
    </div>
  );
}

/* ---------- Luggage-tag picker for categories (like the tags on donated bundles) */
/** Luggage tags. Single choice (value: string) or, with `multiple`, several (value: array). */
export function TagPicker({ value, onChange, compact = false, multiple = false, max = 4 }) {
  const isOn = (k) => (multiple ? value.includes(k) : value === k);
  const toggle = (k) => {
    if (!multiple) return onChange(value === k ? '' : k);
    if (value.includes(k)) return onChange(value.filter((x) => x !== k));
    if (value.length < max) onChange([...value, k]);
  };
  return (
    <div className={'tags' + (compact ? ' compact' : '')} role={multiple ? 'group' : 'radiogroup'} aria-label="Kind of help">
      {CATEGORIES.map((c) => (
        <button key={c.key} type="button" role={multiple ? 'checkbox' : 'radio'} aria-checked={isOn(c.key)}
          className={'tag' + (isOn(c.key) ? ' on' : '')} style={{ '--c': c.color }}
          onClick={() => toggle(c.key)}>
          <span className="tag-hole" />
          <CategoryIcon name={c.key} size={compact ? 26 : 34} />
          <b>{c.label}</b>
          {!compact && <small>{c.hint}</small>}
        </button>
      ))}
    </div>
  );
}

export function TagLabel({ need }) {
  const c = catOf(need);
  return <span className="tag-label" style={{ '--c': c.color }}><CategoryIcon name={c.key} size={16} />{c.label}</span>;
}

/* ---------- A note pinned to the needs board */
export function PinnedNote({ children, tilt = 0, color = '#fffdf6', pin = '#b4442f', className = '' }) {
  return (
    <div className={'note ' + className} style={{ '--tilt': tilt + 'deg', '--paper': color, '--pin': pin }}>
      <span className="pin" />
      {children}
    </div>
  );
}

/* ---------- Railway split-flap board digits (re-flips when the number changes) */
export function SplitFlap({ value = 0, digits = 3 }) {
  const str = String(Math.max(0, Number(value) || 0)).padStart(digits, '0').slice(-Math.max(digits, String(value).length));
  return <span className="flap" aria-label={String(value)}>{str.split('').map((d, i) => <FlapDigit key={i} d={d} delay={i * 70} />)}</span>;
}
function FlapDigit({ d, delay }) {
  const [shown, setShown] = useState(d);
  const [flip, setFlip] = useState(false);
  useEffect(() => {
    if (d === shown) return undefined;
    if (reduced()) { setShown(d); return undefined; }
    const t1 = setTimeout(() => setFlip(true), delay);
    const t2 = setTimeout(() => { setShown(d); setFlip(false); }, delay + 260);
    return () => { clearTimeout(t1); clearTimeout(t2); };
  }, [d, shown, delay]);
  return <span className={'flap-d' + (flip ? ' flip' : '')} aria-hidden="true">{shown}</span>;
}

/* ---------- Ticker tape (endless marquee) */
export function Ticker({ items }) {
  if (!items?.length) return null;
  const row = items.map((t, i) => <span key={i} className="tick-item">{t}<span className="tick-sep">✻</span></span>);
  return <div className="ticker" aria-label={items.join(', ')}><div className="ticker-track">{row}{row}</div></div>;
}

/* ---------- Stock drawn as a stack of folded bundles, one strip per unit (capped) */
export function StockStack({ quantity, need, max = 12 }) {
  const c = catOf(need);
  const n = Math.min(Number(quantity) || 0, max);
  return (
    <div className="stack-viz" style={{ '--c': c.color }} aria-hidden="true">
      {Array.from({ length: n }, (_, i) => <i key={i} style={{ '--i': i, '--w': 82 + ((i * 37) % 17) + '%' }} />)}
      {Number(quantity) > max && <em>+{quantity - max}</em>}
      {n === 0 && <span className="stack-empty">empty</span>}
    </div>
  );
}

/* ---------- Rubber stamp that thumps down */
export function Stamp({ text, color = '#b4442f', show }) {
  if (!show) return null;
  return <span className="stamp" style={{ '--c': color }}>{text}</span>;
}

/* ---------- Status as a little railway line: stations the request passes through */
const STOPS = [['reported', 'Reported'], ['approved', 'Approved'], ['picked_up', 'Picked up'], ['on_the_way', 'On the way'], ['delivered', 'Delivered']];
export function RouteLine({ history = [], status }) {
  if (status === 'cancelled') return <div className="route cancelled">Cancelled by reporter</div>;
  if (status === 'rejected') return <div className="route cancelled">Closed: the coordinator could not confirm the proof</div>;
  if (status === 'declined') return <div className="route cancelled">Not sent by the coordinator</div>;
  const at = Object.fromEntries(history.map((h) => [h.status, h.at]));
  const reached = STOPS.filter(([k]) => at[k]).length;
  return (
    <ol className="route" style={{ '--done': Math.max(0, reached - 1) / (STOPS.length - 1) }}>
      {STOPS.map(([k, label]) => <li key={k} className={at[k] ? 'done' : ''}><span className="stn" /><small>{label}</small></li>)}
    </ol>
  );
}

/* ---------- Barcode-ish stripes from an id, for parcel slips */
export function Barcode({ id = '' }) {
  const bars = id.replace(/[^a-f0-9]/gi, '').slice(0, 22).split('').map((h) => parseInt(h, 16) % 4 + 1);
  return <span className="barcode" aria-hidden="true">{bars.map((w, i) => <i key={i} style={{ width: w + 'px' }} />)}</span>;
}

/* ---------- Fade/lift into view on scroll */
export function Reveal({ children, delay = 0, className = '' }) {
  const ref = useRef(null);
  const [shown, setShown] = useState(false);
  useEffect(() => {
    if (reduced() || !('IntersectionObserver' in window)) { setShown(true); return undefined; }
    const io = new IntersectionObserver(([e]) => { if (e.isIntersecting) { setShown(true); io.disconnect(); } }, { threshold: 0.1 });
    io.observe(ref.current);
    return () => io.disconnect();
  }, []);
  return <div ref={ref} className={'reveal ' + (shown ? 'in ' : '') + className} style={{ transitionDelay: delay + 'ms' }}>{children}</div>;
}
