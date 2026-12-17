// Hand-drawn style line icons, one per kind of help. Slightly uneven strokes on purpose.
const P = { fill: 'none', stroke: 'currentColor', strokeWidth: 2.2, strokeLinecap: 'round', strokeLinejoin: 'round' };

const PATHS = {
  food: (
    <>
      <path d="M8 27c0 7 6 12 16 12s16-5 16-12z" />
      <path d="M5 27.2h38" />
      <path d="M18 20c-1.5-2.5 1.5-4 0-7M24 20c-1.5-2.5 1.5-4 0-7M30 20c-1.5-2.5 1.5-4 0-7" />
    </>
  ),
  blankets: (
    <>
      <path d="M7 15.5c6-2 28-2 34 .3v6.4c-6-2.2-28-2.1-34 0z" />
      <path d="M8 23.8c6-2 26-2 32 .4v6.6c-6-2.3-26-2.2-32 0z" />
      <path d="M7 32.6c6-2 28-2.1 34 .2v6c-6-2-28-2-34 0z" />
      <path d="M12 17.4v3M36 17.6v3M14 26v3" />
    </>
  ),
  warm_clothes: (
    <>
      <path d="M17 8l-9 5-3 11 6 2 2-6v20h22V20l2 6 6-2-3-11-9-5c-1 3-4 5-7 5s-6-2-7-5z" />
      <path d="M15 34h18M15 37h18" />
    </>
  ),
  medicine: (
    <>
      <rect x="7" y="14" width="34" height="25" rx="4" />
      <path d="M18 14v-4h12v4" />
      <path d="M24 20.5v12M18 26.5h12" />
    </>
  ),
  shelter: (
    <>
      <path d="M6 23L24 9l18 14" />
      <path d="M10 20v19h28V20" />
      <path d="M15 39v-8h18v8M15 31c0-2 2-3 4-3h10c2 0 4 1 4 3" />
      <circle cx="18.5" cy="25" r="2" />
    </>
  ),
  hygiene: (
    <>
      <rect x="9" y="20" width="22" height="16" rx="6" />
      <path d="M13 26c2-2 5-2 7 0" />
      <circle cx="35" cy="15" r="3" /><circle cx="39.5" cy="22" r="2" /><circle cx="30" cy="11" r="1.6" />
    </>
  ),
  baby_care: (
    <>
      <path d="M19 15h10v-3c0-2-2-3-5-3s-5 1-5 3z" />
      <path d="M18 15h12l1 4c2 2 2 4 2 6v12c0 2-2 3-4 3H19c-2 0-4-1-4-3V25c0-2 0-4 2-6z" />
      <path d="M17 26h6M17 31h6" />
    </>
  ),
  other: (<><circle cx="24" cy="24" r="15" /><path d="M24 17v9M24 31v.5" /></>),
};

export function CategoryIcon({ name, size = 40, className = '' }) {
  return (
    <svg viewBox="0 0 48 48" width={size} height={size} className={'cat-icon ' + className} aria-hidden="true">
      <g {...P}>{PATHS[name] || PATHS.other}</g>
    </svg>
  );
}

/** Hand-drawn underline for headlines. */
export function Squiggle({ color = 'currentColor', className = '' }) {
  return (
    <svg className={'squiggle ' + className} viewBox="0 0 300 20" preserveAspectRatio="none" aria-hidden="true">
      <path d="M3 13 C 40 4, 70 18, 110 9 S 180 4, 215 12 S 270 15, 297 6" fill="none" stroke={color} strokeWidth="5" strokeLinecap="round" />
    </svg>
  );
}

export function Snowflake({ size = 18 }) {
  return (
    <svg viewBox="0 0 24 24" width={size} height={size} aria-hidden="true">
      <g {...P} strokeWidth="1.8">
        <path d="M12 2v20M3.3 7l17.4 10M3.3 17L20.7 7" />
        <path d="M9.5 3.8L12 6l2.5-2.2M9.5 20.2L12 18l2.5 2.2" />
      </g>
    </svg>
  );
}
