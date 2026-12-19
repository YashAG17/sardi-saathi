// Our own photos from the field (college clubs, family helping at NGOs), shown as a slowly turning
// stack of polaroids. Drop images into src/assets/photos/ and add a caption in captions.json.
import { useEffect, useState } from 'react';
import captions from '../assets/photos/captions.json';

const files = import.meta.glob('../assets/photos/*.{jpg,jpeg,png,webp,JPG,JPEG,PNG,WEBP}', { eager: true, query: '?url', import: 'default' });
export const PHOTOS = Object.entries(files)
  .map(([path, url]) => { const name = path.split('/').pop(); return { url, name, caption: captions[name] || '' }; })
  .sort((a, b) => a.name.localeCompare(b.name));

const reduced = () => typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;

export default function PhotoCarousel({ every = 4500 }) {
  const [i, setI] = useState(0);
  const [paused, setPaused] = useState(false);
  const n = PHOTOS.length;
  useEffect(() => {
    if (n < 2 || paused || reduced()) return undefined;
    const t = setInterval(() => setI((x) => (x + 1) % n), every);
    return () => clearInterval(t);
  }, [n, paused, every]);
  if (!n) return null;
  const go = (d) => setI((x) => (x + d + n) % n);
  return (
    <div className="photo-carousel" onMouseEnter={() => setPaused(true)} onMouseLeave={() => setPaused(false)}
      onFocus={() => setPaused(true)} onBlur={() => setPaused(false)} aria-roledescription="carousel" aria-label="Photos from the field">
      <div className="pc-stage">
        {PHOTOS.map((p, k) => (
          <figure key={p.name} className={'pc-slide' + (k === i ? ' on' : '')} aria-hidden={k !== i}
            style={{ '--tilt': [-3, 2, -1.5, 3, -2][k % 5] + 'deg' }}>
            <img src={p.url} alt={p.caption || 'Helping out this winter'} loading={k === 0 ? 'eager' : 'lazy'} />
            {p.caption && <figcaption className="hand">{p.caption}</figcaption>}
          </figure>
        ))}
      </div>
      {n > 1 && (
        <div className="pc-controls">
          <button type="button" onClick={() => go(-1)} aria-label="Previous photo">‹</button>
          <span className="pc-dots">{PHOTOS.map((p, k) => (
            <button type="button" key={p.name} className={k === i ? 'on' : ''} onClick={() => setI(k)} aria-label={`Photo ${k + 1} of ${n}`} />
          ))}</span>
          <button type="button" onClick={() => go(1)} aria-label="Next photo">›</button>
        </div>
      )}
    </div>
  );
}
