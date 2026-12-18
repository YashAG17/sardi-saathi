import { useCallback, useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { PinnedNote, RouteLine, SplitFlap, Stamp, StockStack, TagLabel } from '../components/Craft';
import { Empty, Loading, Pill } from '../components/UI';
import { MOVING, ago, api, peopleText } from '../lib/api';
import { WeatherAlert } from '../components/Live';
import { WARMTH_FIRST, isColdNight, useWeather } from '../lib/weather';
import { CATEGORIES, catOf, qtyText } from '../lib/categories';
import { useToast } from '../lib/toast';

const TABS = [['board', 'Needs board'], ['volunteers', 'Volunteers'], ['shelves', 'Shelves'], ['deliveries', 'Deliveries']];
const FILTERS = [['open', 'Open'], ['proof', 'Proof to check'], ['matched', 'Ready to stamp'], ['unmatched', 'No stock yet'], ['approved', 'On the way'], ['delivered', 'Delivered'], ['all', 'All']];
const PAPERS = ['#fffdf6', '#fff6d8', '#eaf3ff', '#f0f7ec', '#fdeef0'];

const PROOF_LABEL = { pending: 'Proof not checked', verified: 'Proof checked ✓', rejected: 'Proof rejected' };

/** Lightbox: the coordinator looks at the photos / videos and decides if the need is genuine. */
function ProofViewer({ c, onClose, onAct }) {
  const [proof, setProof] = useState(null);
  const [error, setError] = useState('');
  const [note, setNote] = useState('');
  useEffect(() => {
    api(`/admin/cases/${c.case_id}/proof`).then(setProof).catch((e) => setError(e.message));
    const esc = (e) => e.key === 'Escape' && onClose();
    window.addEventListener('keydown', esc);
    return () => window.removeEventListener('keydown', esc);
  }, [c.case_id]); // eslint-disable-line react-hooks/exhaustive-deps
  const decide = async (genuine) => {
    const ok = await onAct(c.case_id, `/admin/cases/${c.case_id}/verify`,
      genuine ? 'Marked genuine. You can stamp it now.' : 'Marked fake. The report is closed.', { genuine, note });
    if (ok) onClose();
  };
  return createPortal(
    <div className="lightbox" role="dialog" aria-modal="true" aria-label="Proof for this request" onClick={onClose}>
      <div className="lightbox-card paper" onClick={(e) => e.stopPropagation()}>
        <button className="lightbox-x" onClick={onClose} aria-label="Close">×</button>
        <p className="hand page-hand">proof for</p>
        <h3>“{c.text}”</h3>
        <p className="meta">{qtyText(c.quantity || c.people, c.need)} · {c.area || 'area?'} · {c.pin || 'no PIN'} · {ago(c.created)}</p>
        {error && <p className="form-error">{error}</p>}
        {!proof && !error && <Loading text="Fetching the photos…" />}
        {proof && (
          <div className="proof-gallery">
            {proof.files.length === 0 && <p className="muted">No proof was attached.</p>}
            {proof.files.map((f, n) => (
              <figure key={n} className="proof-big">
                {f.kind === 'video' ? <video src={f.url} controls playsInline preload="metadata" /> : <a href={f.url} target="_blank" rel="noreferrer"><img src={f.url} alt={'Proof ' + (n + 1)} /></a>}
                <figcaption className="hand">{f.kind} {n + 1} of {proof.files.length}</figcaption>
              </figure>
            ))}
          </div>
        )}
        {proof && proof.proof_status === 'pending' ? (
          <div className="verdict">
            <input placeholder="Note if it looks fake (optional, e.g. photo from the internet)" maxLength={200} value={note} onChange={(e) => setNote(e.target.value)} />
            <button className="btn btn-ink" onClick={() => decide(true)}>Looks genuine</button>
            <button className="btn btn-line danger" onClick={() => decide(false)}>Looks fake, close it</button>
          </div>
        ) : proof && <p className="muted">{PROOF_LABEL[proof.proof_status]}. Links expire after 10 minutes.</p>}
      </div>
    </div>,
    document.body,
  );
}

function CaseNote({ c, i, onAct, working, warmthFirst }) {
  const [stamped, setStamped] = useState(false);
  const [fixing, setFixing] = useState(false);
  const [viewing, setViewing] = useState(false);
  const proofOk = c.proof_status === 'verified';
  const approve = async () => { if (await onAct(c.case_id, `/admin/cases/${c.case_id}/approve`, 'Stamped and sent to the volunteer')) setStamped(true); };
  return (
    <PinnedNote tilt={[-1.4, 1, -0.6, 1.6][i % 4]} color={PAPERS[i % PAPERS.length]} pin={catOf(c.need).color} className={'case-note ' + c.status}>
      <div className="note-top"><TagLabel need={c.need} /><Pill status={c.status} /></div>
      <p className="hand big-hand">“{c.text}”</p>
      {warmthFirst && <p className="warm-first">❄ cold night: send this first</p>}
      <p className="meta"><b>{qtyText(c.quantity || c.people, c.need)}</b> for {peopleText(c.people)} · {c.area || 'area?'} · {c.pin || 'no PIN'} · {ago(c.created)}</p>
      {c.contact && <p className="meta">📞 <a href={'tel:' + c.contact.replace(/\s/g, '')}>{c.contact}</a> (reporter){c.lat && <> · <a href={`https://www.openstreetmap.org/?mlat=${c.lat}&mlon=${c.lng}#map=17/${c.lat}/${c.lng}`} target="_blank" rel="noreferrer">exact spot</a></>}</p>}
      {c.volunteer_name && MOVING.includes(c.status) && <p className="meta">🛵 {c.volunteer_name} · {c.status.replace(/_/g, ' ')}</p>}
      {(c.group_cases || []).length > 1 && <p className="meta group-line">🔗 one of {c.group_cases.length} things in the same report · one proof check covers all</p>}
      <p className="meta">signed-in neighbour · read by {c.parsed_by === 'bedrock' ? 'Bedrock' : 'keywords'}</p>
      <button type="button" className={'proof-chip ' + (c.proof_status || 'pending')} onClick={() => setViewing(true)}>
        <span aria-hidden="true">📎</span> {(c.proof || []).length} proof · {PROOF_LABEL[c.proof_status] || PROOF_LABEL.pending}
      </button>
      {c.resource_name && <p className="match-line">{c.status === 'matched' ? 'Can come from' : 'From'} <b>{c.resource_name}</b></p>}
      <RouteLine history={c.history} status={c.status} />
      {['matched', 'unmatched'].includes(c.status) && (
        <div className="actions">
          {!proofOk && <button className="btn btn-ink sm" disabled={working} onClick={() => setViewing(true)}>Check proof</button>}
          {c.status === 'matched' && <button className="btn btn-stamp" disabled={working || !proofOk} title={proofOk ? '' : 'Check the proof first'} onClick={approve}>{working ? 'Stamping…' : 'Approve & send'}</button>}
          <button className="linklike small" disabled={working} onClick={() => onAct(c.case_id, `/admin/cases/${c.case_id}/rematch`, 'Found stock for it')}>Look for stock again</button>
          <button className="linklike small" onClick={() => setFixing(!fixing)}>Wrong kind?</button>
        </div>
      )}
      {fixing && (
        <div className="fix-row">
          {CATEGORIES.map((k) => (
            <button key={k.key} className="mini-tag" style={{ '--c': k.color }} disabled={working}
              onClick={() => { setFixing(false); onAct(c.case_id, `/admin/cases/${c.case_id}/category`, 'Changed to ' + k.label, { category: k.key }); }}>
              {k.label}
            </button>
          ))}
        </div>
      )}
      <Stamp show={stamped} text="Approved" color="#b4442f" />
      {c.status === 'rejected' && <Stamp show text="Fake" color="#7a7a7a" />}
      {viewing && <ProofViewer c={c} onClose={() => setViewing(false)} onAct={onAct} />}
    </PinnedNote>
  );
}

export default function Admin() {
  const toast = useToast();
  const [tab, setTab] = useState('board');
  const [filter, setFilter] = useState('open');
  const [data, setData] = useState({});
  const [working, setWorking] = useState(null);
  const weather = useWeather();
  const cold = isColdNight(weather);

  const load = useCallback(async () => {
    try {
      const [overview, cases, volunteers, stock, deliveries] = await Promise.all([
        api('/admin/overview'), api('/admin/cases'), api('/admin/volunteers'), api('/admin/resources'), api('/admin/deliveries')]);
      setData({ overview, cases, volunteers, stock, deliveries });
    } catch (e) { toast(e.message, 'bad'); }
  }, [toast]);
  useEffect(() => { load(); const t = setInterval(load, 15000); return () => clearInterval(t); }, [load]);

  const act = async (key, path, okText, body) => {
    setWorking(key);
    let ok = false;
    try {
      const out = await api(path, { method: 'POST', body });
      toast(out?.message || okText, out?.message ? 'bad' : 'ok'); ok = !out?.message;
    } catch (e) { toast(e.message, 'bad'); }
    setWorking(null);
    setTimeout(load, ok ? 900 : 0);
    return ok;
  };

  const o = data.overview;
  if (!o) return <div className="wrap page"><Loading text="Opening the coordinator desk…" /></div>;
  const by = o.cases_by_status || {};
  const open = (c) => ['matched', 'unmatched'].includes(c.status);
  const warm = (c) => cold && open(c) && WARMTH_FIRST.includes(c.need);
  const cases = (data.cases || []).filter((c) => filter === 'all' || (filter === 'open' ? open(c)
    : filter === 'proof' ? open(c) && c.proof_status === 'pending'
      : filter === 'approved' ? MOVING.includes(c.status) : c.status === filter))
    .sort((a, b) => (warm(b) ? 1 : 0) - (warm(a) ? 1 : 0)); // on a cold night, warmth goes to the top
  const pending = (data.volunteers || []).filter((v) => v.status === 'pending' && v.role === 'volunteer');
  const byCat = {};
  (data.stock || []).forEach((r) => { if (r.active) byCat[r.category] = (byCat[r.category] || 0) + Number(r.quantity); });

  return (
    <div className="wrap page">
      <header className="page-head">
        <div><p className="hand page-hand">coordinator's desk</p><h1>The city tonight</h1><p className="muted">Refreshes every 15 seconds.</p></div>
        <button className="btn btn-line" onClick={load}>Refresh</button>
      </header>

      <WeatherAlert compact forWho="admin" />

      <div className="station compact">
        <div className="station-rows six">
          {[['Ready to stamp', by.matched], ['No stock yet', by.unmatched], ['On the way', MOVING.reduce((n, k) => n + (by[k] || 0), 0)],
            ['People helped', o.people_helped], ['Proof to check', o.proof_to_check], ['Volunteers to check', o.volunteers_pending]].map(([l, v]) => (
            <div className="station-row" key={l}><span>{l}</span><SplitFlap value={v || 0} digits={2} /></div>
          ))}
        </div>
      </div>

      <div className="cat-strip">
        {CATEGORIES.map((c) => (
          <div key={c.key} className="cat-cell" style={{ '--c': c.color }}><span>{c.label}</span><b>{byCat[c.key] || 0}</b><small>{c.unit}</small></div>
        ))}
      </div>

      <nav className="folder-tabs" role="tablist">
        {TABS.map(([k, l]) => (
          <button key={k} role="tab" aria-selected={tab === k} className={tab === k ? 'on' : ''} onClick={() => setTab(k)}>
            {l}{k === 'volunteers' && pending.length > 0 && <span className="badge">{pending.length}</span>}
          </button>
        ))}
      </nav>

      <div className="folder">
        {tab === 'board' && (
          <>
            <div className="filters">{FILTERS.map(([k, l]) => <button key={k} className={'filter' + (filter === k ? ' on' : '')} onClick={() => setFilter(k)}>{l}</button>)}</div>
            {cases.length === 0 ? <Empty title="Nothing pinned here">No requests with this status.</Empty> : (
              <div className="corkboard">{cases.map((c, i) => <CaseNote key={c.case_id} c={c} i={i} onAct={act} working={working === c.case_id} warmthFirst={warm(c)} />)}</div>
            )}
          </>
        )}

        {tab === 'volunteers' && (
          <div className="cards-grid">
            {(data.volunteers || []).length === 0 && <Empty title="No applications yet" />}
            {(data.volunteers || []).map((v) => (
              <div key={v.user_id} className="id-card">
                <div className="id-photo">{(v.org || v.display_name || '?').slice(0, 1).toUpperCase()}</div>
                <div className="id-body">
                  <div className="note-top"><b>{v.org || v.display_name}</b><Pill status={v.role === 'citizen' ? 'rejected' : v.status} /></div>
                  <p className="meta">{v.display_name} · {v.email}</p>
                  <p className="meta">Phone {v.phone || '—'} · {v.area || '—'} {v.pin || ''}</p>
                  {v.status === 'pending' && v.role === 'volunteer' && (
                    <div className="actions">
                      <button className="btn btn-ink sm" disabled={working === v.user_id} onClick={() => act(v.user_id, `/admin/volunteers/${v.user_id}/approve`, 'Volunteer verified')}>Verify</button>
                      <button className="btn btn-line sm" disabled={working === v.user_id} onClick={() => act(v.user_id, `/admin/volunteers/${v.user_id}/reject`, 'Application declined')}>Decline</button>
                    </div>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}

        {tab === 'shelves' && (
          <div className="shelf">
            {(data.stock || []).map((r) => (
              <div key={r.resource_id} className={'crate' + (r.active ? '' : ' paused')} style={{ '--c': catOf(r.category).color }}>
                <div className="crate-label"><TagLabel need={r.category} /><span className="crate-name">{r.name}</span><small>{r.area} · {r.pin} · {r.active ? 'live' : 'paused'}</small></div>
                <StockStack quantity={r.quantity} need={r.category} />
                <div className="crate-controls"><span className="crate-n"><b>{r.quantity}</b> {catOf(r.category).unit}</span></div>
              </div>
            ))}
          </div>
        )}

        {tab === 'deliveries' && (
          <ul className="ledger">
            {(data.deliveries || []).length === 0 && <Empty title="No deliveries yet">Approve a request to create one.</Empty>}
            {(data.deliveries || []).map((d) => (
              <li key={d.delivery_id}>
                <span><TagLabel need={d.need} /> {qtyText(d.quantity, d.need)} → {d.area || '?'} {d.pin} <small className="muted">by {d.volunteer_name || 'volunteer'} from {d.resource_name}</small></span>
                <span><Pill status={d.status} /> <small className="muted">{ago(d.delivered_at || d.created)}</small></span>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}
