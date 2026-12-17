import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import ReportForm from '../components/ReportForm';
import { PinnedNote, Reveal, SplitFlap, Ticker } from '../components/Craft';
import { CategoryIcon, Squiggle } from '../components/Icons';
import { api } from '../lib/api';
import { CATEGORIES } from '../lib/categories';
import { config } from '../lib/config';
import { portalPath, useSession } from '../lib/session';
import { greeting, useTheme } from '../lib/theme';

const BOARD_NOTES = [
  { text: '6 log bhookhe hain, railway station ke bahar', tag: 'food', where: 'Sindhi Camp · 302006', tilt: -4, paper: '#fff6d8' },
  { text: 'budhe baba ko sweater aur topi chahiye', tag: 'warm_clothes', where: 'Vaishali Nagar · 302021', tilt: 3, paper: '#fffdf6' },
  { text: 'family of 4 under the flyover, need kambal', tag: 'blankets', where: 'Malviya Nagar · 302017', tilt: -1.5, paper: '#eaf3ff' },
];

const PORTALS = [
  ['citizen', 'Neighbours', 'Pin a need in a minute. Follow it from the board to the doorstep.', 'Sign in to track'],
  ['volunteer', 'Volunteers & shelters', 'Keep your shelf honest: food, blankets, medicine, beds. Get your delivery list.', 'Apply to help'],
  ['admin', 'Coordinators', 'Stamp approvals, check new volunteers, and see the whole city on one board.', 'Coordinator login'],
];

export default function Landing() {
  const { me } = useSession();
  const [theme] = useTheme();
  const [stats, setStats] = useState(null);
  useEffect(() => {
    const load = () => api('/public/stats', { auth: false }).then(setStats).catch(() => {});
    load(); const t = setInterval(load, 15000);
    return () => clearInterval(t);
  }, []);
  const stock = stats?.stock_by_category || {};
  const ticker = stats ? CATEGORIES.filter((c) => stock[c.key] > 0).map((c) => `${stock[c.key]} ${c.unit} ready`) : [];

  return (
    <>
      <section className="hero wrap">
        <div className="hero-copy">
          <p className="hand hero-hand">{theme === 'dark' ? greeting('dark') + ' ☾' : 'Jaipur · sardi 2026'}</p>
          <p className="night-greeting">Raat thandi hai. Kisi ko khana, kambal ya chhat chahiye? Board pe laga dijiye.</p>
          <h1>Is sardi, koi <span className="underlined">akela<Squiggle color="#b4442f" /></span> na rahe.</h1>
          <p className="lead">Seen someone hungry, cold or sick tonight? Pin it to the board. Neighbours, shelters
            and volunteers nearby see it, and a coordinator sends what is needed: food, blankets, medicine, a bed.</p>
          <div className="hero-actions">
            <a className="btn btn-ink big" href="#pin" onClick={(e) => { e.preventDefault(); document.getElementById('pin')?.scrollIntoView({ behavior: 'smooth' }); }}>Report a need</a>
            <Link className="btn btn-line big" to={me ? portalPath(me) : '/signup?role=volunteer'}>{me ? 'Open my desk' : 'I can help'}</Link>
          </div>
          <p className="fine">Reports come from verified accounts with a photo or video as proof. We never ask for names or faces.</p>
        </div>
        <div className="board" aria-label="Example requests on the needs board">
          {BOARD_NOTES.map((n, i) => (
            <PinnedNote key={i} tilt={n.tilt} color={n.paper} pin={['#b4442f', '#2f6b4f', '#3c6e9e'][i]} className={'board-note n' + i}>
              <span className="note-tag" style={{ '--c': CATEGORIES.find((c) => c.key === n.tag).color }}><CategoryIcon name={n.tag} size={18} />{CATEGORIES.find((c) => c.key === n.tag).label}</span>
              <p className="hand">{n.text}</p>
              <small>{n.where}</small>
            </PinnedNote>
          ))}
          {config.banners[0] && (
            <figure className="polaroid"><img src={config.banners[0].image} alt="" /><figcaption className="hand">{config.banners[0].credit || 'from the field'}</figcaption></figure>
          )}
        </div>
      </section>

      <Ticker items={ticker.length ? ['Live from the shelves', ...ticker] : ['Food', 'Blankets', 'Warm clothes', 'Medicine', 'Beds', 'Hygiene kits', 'Baby care']} />

      <section className="wrap section">
        <Reveal>
          <div className="station">
            <div className="station-head"><span>Aaj ka hisaab</span><small>today's count · updates live</small></div>
            <div className="station-rows">
              {[['Items on the shelves', stats?.items_available], ['People helped', stats?.people_helped],
                ['Open requests', stats?.open_cases], ['Helpers active', stats?.helpers]].map(([l, v]) => (
                <div className="station-row" key={l}><span>{l}</span><SplitFlap value={v ?? 0} digits={3} /></div>
              ))}
            </div>
          </div>
        </Reveal>
      </section>

      <section id="pin" className="wrap section">
        <Reveal>
          <div className="sheet">
            <div className="sheet-side">
              <h2>Pin a need</h2>
              <p>Four small steps. Your words are read by AI on AWS, so writing the way you speak is fine. Add a photo or short video so a coordinator can see it is real.</p>
              <p className="hand side-note">Tip: “4 log, khana, Sindhi Camp” is enough ✓</p>
              <p className="muted small">You need an account to pin a need. That keeps the board free of fake requests, and lets you follow yours to the doorstep.</p>
            </div>
            <ReportForm />
          </div>
        </Reveal>
      </section>

      <section className="wrap section">
        <Reveal><h2 className="center">What people can ask for</h2>
          <p className="center muted">Each tag shows what volunteers have on their shelves right now.</p></Reveal>
        <div className="clothesline">
          <svg className="line" viewBox="0 0 1000 60" preserveAspectRatio="none" aria-hidden="true"><path d="M0 10 Q500 60 1000 10" fill="none" stroke="#8b6b4a" strokeWidth="2" /></svg>
          {CATEGORIES.map((c, i) => (
            <div key={c.key} className="hang-tag" style={{ '--c': c.color, '--d': i * 0.4 + 's', '--y': Math.round(Math.sin(((i + 0.5) / CATEGORIES.length) * Math.PI) * 22) + 'px' }}>
              <span className="peg" />
              <div className="hang-card">
                <CategoryIcon name={c.key} size={34} />
                <b>{c.label}</b>
                <span className="hang-n">{stock[c.key] ?? '–'} <small>{c.unit}</small></span>
              </div>
            </div>
          ))}
        </div>
      </section>

      <section className="wrap section">
        <Reveal><h2 className="center">How a request travels</h2></Reveal>
        <div className="journey">
          {[['Reported', 'A signed-in neighbour pins a need in their own words, with a photo or video. AI on Amazon Bedrock reads how many, what and where.'],
            ['Matched', 'We look for a verified helper in the same PIN code with enough of that exact thing.'],
            ['On the way', 'A coordinator checks the proof and stamps it. Stock is taken out in the same instant, so it can’t be promised twice.'],
            ['Delivered', 'The volunteer marks it done. The person who reported sees the whole route.']].map(([t, d], i) => (
            <Reveal key={t} delay={i * 90} className="journey-stop"><span className="stn-big">{i + 1}</span><h3>{t}</h3><p>{d}</p></Reveal>
          ))}
        </div>
      </section>

      <section className="wrap section">
        <div className="cards3">
          {PORTALS.map(([role, title, text, cta], i) => (
            <Reveal key={role} delay={i * 90} className="index-card">
              <span className="index-no">No. {i + 1}</span>
              <h3>{title}</h3><p>{text}</p>
              <Link to={me ? portalPath(me) : role === 'volunteer' ? '/signup?role=volunteer' : '/login'}>{me ? 'Open my desk' : cta} →</Link>
            </Reveal>
          ))}
        </div>
      </section>

      <section className="wrap section">
        <Reveal>
          <div className="packing-slip">
            <div><h3>Packed with</h3><p className="muted">All serverless on AWS. It costs nothing while nobody is using it.</p></div>
            <ul>
              {[['AWS Amplify', 'hosts this site'], ['Amazon Cognito', 'logins for all three desks'], ['API Gateway', 'checks every login'],
                ['AWS Lambda ×4', 'one per desk'], ['Amazon DynamoDB', 'shelves, requests, deliveries'], ['Amazon Bedrock', 'reads Hinglish']].map(([a, b]) => (
                <li key={a}><b>{a}</b><span>{b}</span></li>
              ))}
            </ul>
          </div>
        </Reveal>
      </section>
    </>
  );
}
