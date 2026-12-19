import { useCallback, useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { PinnedNote, RouteLine, SplitFlap, Stamp, StockStack, TagLabel } from '../components/Craft';
import { Empty, Loading, Pill } from '../components/UI';
import { DECLINE_REASONS, MOVING, ago, api, declineText, peopleText, shownStatus } from '../lib/api';
import { WeatherAlert } from '../components/Live';
import { WARMTH_FIRST, isColdNight, useWeather } from '../lib/weather';
import { CATEGORIES, catOf, qtyText } from '../lib/categories';
import { useToast } from '../lib/toast';

const TABS = [['board', 'Needs board'], ['volunteers', 'Volunteers'], ['shelves', 'Shelves'], ['deliveries', 'Deliveries']];
const FILTERS = [['open', 'Open'], ['proof', 'Proof to check'], ['matched', 'Ready to send'], ['waiting', 'Waiting for stock'], ['approved', 'On the way'], ['delivered', 'Delivered'], ['declined', 'Not sent'], ['all', 'All']];
const PAPERS = ['#fffdf6', '#fff6d8', '#eaf3ff', '#f0f7ec', '#fdeef0'];

const PROOF_LABEL = { pending: 'Proof not checked', verified: 'Proof checked ✓', rejected: 'Proof rejected' };

/** Lightbox: the coordinator looks at the photos / videos and decides if the need is genuine. */
function ProofViewer({ c, onClose, onAct }) {
  const [proof, setProof] = useState(null);
  const [error, setError] = useState('');
  const [whys, setWhys] = useState({}); // {case_id: {reason, note}} for crossed items
  useEffect(() => {
    api(`/admin/cases/${c.case_id}/proof`).then(setProof).catch((e) => setError(e.message));
    const esc = (e) => e.key === 'Escape' && onClose();
    window.addEventListener('keydown', esc);
    return () => window.removeEventListener('keydown', esc);
  }, [c.case_id]); // eslint-disable-line react-hooks/exhaustive-deps
  const decide = async (genuine) => {
    const ok = await onAct(c.case_id, `/admin/cases/${c.case_id}/verify`,
      genuine ? 'Marked genuine. Tick what to send.' : 'Marked fake. The report is closed.', { genuine, note });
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

const isOpen = (c) => ['matched', 'unmatched'].includes(c.status);

/** Where an open item would come from right now (live; nothing is reserved until Send). */
function planText(c) {
  const parts = (c.plan || []).map((p) => `${p.take} from ${p.resource_name} (${p.volunteer_name})`);
  if (!parts.length) return `No ${catOf(c.need).unit} in PIN ${c.pin || '?'} right now: it will wait for stock`;
  return parts.join(' + ') + (c.short ? ` · ${qtyText(c.short, c.need)} will wait for stock` : '');
}

/** One row of the checklist: tick = send what is there, cross = decline, blank = decide later. */
function ItemRow({ c, mark, setMark, why, setWhy, onAct, working }) {
  const [fixing, setFixing] = useState(false);
  const open = isOpen(c);
  const asked = Number(c.quantity_asked || 0) > Number(c.quantity) ? ` (part of ${c.quantity_asked})` : '';
  return (
    <li className={'item-row ' + (open ? mark : 'done')}>
      {open ? (
        <span className="tick-box" role="group" aria-label={'Decision for ' + catOf(c.need).label}>
          <button type="button" className={mark === 'send' ? 'on send' : ''} aria-pressed={mark === 'send'} title="Send what is available" onClick={() => setMark(mark === 'send' ? '' : 'send')}>✓</button>
          <button type="button" className={mark === 'decline' ? 'on decline' : ''} aria-pressed={mark === 'decline'} title="Do not send" onClick={() => setMark(mark === 'decline' ? '' : 'decline')}>✗</button>
        </span>
      ) : <span className="tick-box shut" aria-hidden="true">{c.status === 'declined' ? '✗' : '✓'}</span>}
      <div className="item-body">
        <div className="note-top"><span><TagLabel need={c.need} /> <b>{qtyText(c.quantity, c.need)}</b>{asked}</span><Pill status={shownStatus(c)} /></div>
        {open && <p className="meta plan-line">{planText(c)}</p>}
        {!open && c.volunteer_name && c.status !== 'declined' && <p className="meta">🛵 {c.volunteer_name}{c.resource_name ? ' from ' + c.resource_name : ''}</p>}
        {c.status === 'declined' && <p className="meta">Reason: {declineText(c)}</p>}
        {open && mark === 'decline' && (
          <div className="why-row">
            <select value={why.reason || ''} onChange={(e) => setWhy({ ...why, reason: e.target.value })} aria-label="Why not send it?" required>
              <option value="" disabled>Why not send it? (the reporter sees this)</option>
              {DECLINE_REASONS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
            </select>
            <input maxLength={200} value={why.note || ''} onChange={(e) => setWhy({ ...why, note: e.target.value })}
              placeholder={why.reason === 'other' ? 'Write the reason' : 'Add a note (optional)'} />
            <small className="muted">Only out of stock? Tick it instead: it waits and is sent when stock arrives.</small>
          </div>
        )}
        {open && <button type="button" className="linklike small" onClick={() => setFixing(!fixing)}>Wrong kind?</button>}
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
      </div>
    </li>
  );
}

/** One pinned note per report: the words, the proof, the warnings, and a checklist of every item. */
function ReportNote({ items, i, onAct, working, warmthFirst }) {
  const head = items.find((c) => (c.proof || []).length) || items[0];
  const openItems = items.filter(isOpen);
  const [marks, setMarks] = useState({});
  const [whys, setWhys] = useState({}); // {case_id: {reason, note}} for crossed items
  const [stamped, setStamped] = useState(false);
  const [viewing, setViewing] = useState(false);
  const markOf = (c) => (c.case_id in marks ? marks[c.case_id] : 'send'); // ticked by default
  const send = openItems.filter((c) => markOf(c) === 'send').map((c) => c.case_id);
  const decline = openItems.filter((c) => markOf(c) === 'decline').map((c) => c.case_id);
  const proofOk = items.some((c) => c.proof_status === 'verified');
  const proofStatus = items.some((c) => c.proof_status === 'rejected') ? 'rejected' : proofOk ? 'verified' : 'pending';
  const checks = (items.find((c) => (c.checks || []).length) || {}).checks || [];
  const groupId = head.group_id || head.case_id;
  const missingWhy = decline.some((id) => { const w = whys[id] || {}; return !w.reason || (w.reason === 'other' && !(w.note || '').trim()); });
  const decide = async () => {
    const parts = [send.length && `${send.length} sent`, decline.length && `${decline.length} declined`].filter(Boolean).join(', ');
    const reasons = Object.fromEntries(decline.map((id) => [id, (whys[id] || {}).reason || '']));
    const notes = Object.fromEntries(decline.map((id) => [id, ((whys[id] || {}).note || '').trim()]));
    if (await onAct(groupId, `/admin/reports/${groupId}/decide`, `Done: ${parts}. The reporter got a message for each item.`, { send, decline, reasons, notes })) {
      setStamped(true); setMarks({}); setWhys({});
    }
  };
  const status = openItems.length ? (openItems.every((c) => c.waiting) ? 'waiting' : 'open') : shownStatus(items[0]);
  return (
    <PinnedNote tilt={[-1.4, 1, -0.6, 1.6][i % 4]} color={PAPERS[i % PAPERS.length]} pin={catOf(items[0].need).color} className={'case-note report-note ' + status}>
      <div className="note-top"><span className="tag-row">{[...new Set(items.map((c) => c.need))].map((n) => <TagLabel key={n} need={n} />)}</span>
        {status === 'open' ? <span className="pill matched">{openItems.length} to decide</span> : <Pill status={status} />}</div>
      <p className="hand big-hand">“{head.text}”</p>
      {warmthFirst && <p className="warm-first">❄ cold night: send this first</p>}
      <p className="meta">For <b>{peopleText(head.people)}</b> · {head.area || 'area?'} · {head.pin || 'no PIN'} · {ago(head.created)}</p>
      {head.contact && <p className="meta">📞 <a href={'tel:' + head.contact}>{head.contact}</a> (reporter){head.lat && <> · <a href={`https://www.openstreetmap.org/?mlat=${head.lat}&mlon=${head.lng}#map=17/${head.lat}/${head.lng}`} target="_blank" rel="noreferrer">exact spot</a></>}</p>}
      <p className="meta">signed-in neighbour · read by {head.parsed_by === 'bedrock' ? 'Bedrock' : 'keywords'}</p>
      {checks.length > 0 && (
        <div className="checks-box" role="note">
          <b>Words and numbers don't match</b>
          <ul>{checks.map((t) => <li key={t}>{t}</li>)}</ul>
          <small>Read the description and the proof before sending. Fix a wrong kind below.</small>
        </div>
      )}
      <button type="button" className={'proof-chip ' + proofStatus} onClick={() => setViewing(true)}>
        <span aria-hidden="true">📎</span> {(head.proof || []).length} proof · {PROOF_LABEL[proofStatus]}
      </button>
      <ul className="item-list">
        {items.map((c) => <ItemRow key={c.case_id} c={c} mark={markOf(c)} onAct={onAct} working={working}
          setMark={(m) => setMarks({ ...marks, [c.case_id]: m })}
          why={whys[c.case_id] || {}} setWhy={(w) => setWhys({ ...whys, [c.case_id]: w })} />)}
      </ul>
      {items.length === 1 && <RouteLine history={items[0].history} status={items[0].status} />}
      {openItems.length > 0 && head.proof_status !== 'rejected' && (
        <div className="decide-box">
          <div className="actions">
            {!proofOk && <button className="btn btn-ink sm" disabled={working} onClick={() => setViewing(true)}>Check proof</button>}
            <button className="btn btn-stamp" disabled={working || (!send.length && !decline.length) || (send.length > 0 && !proofOk) || missingWhy}
              title={send.length && !proofOk ? 'Check the proof first' : missingWhy ? 'Pick a reason for each crossed item' : ''} onClick={decide}>
              {working ? 'Stamping…' : [send.length && `Send ${send.length}`, decline.length && `decline ${decline.length}`].filter(Boolean).join(', ') || 'Tick or cross'}
            </button>
          </div>
          <small className="muted">✓ sends what is in stock now (split over NGOs if needed); anything missing waits and the reporter is told. ✗ means not sent: pick a reason, the reporter sees it.</small>
        </div>
      )}
      <Stamp show={stamped} text="Decided" color="#b4442f" />
      {status === 'rejected' && <Stamp show text="Fake" color="#7a7a7a" />}
      {viewing && <ProofViewer c={head} onClose={() => setViewing(false)} onAct={onAct} />}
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
  const open = isOpen;
  const warm = (c) => cold && open(c) && WARMTH_FIRST.includes(c.need);
  const fits = (c) => filter === 'all' || (filter === 'open' ? open(c)
    : filter === 'proof' ? open(c) && c.proof_status === 'pending'
      : filter === 'matched' ? open(c) && c.proof_status === 'verified' && (c.plan || []).length > 0
        : filter === 'waiting' ? open(c) && (c.waiting || !(c.plan || []).length)
          : filter === 'approved' ? MOVING.includes(c.status) : c.status === filter);
  // one note per report: all items asked together (and the pieces they were split into) stay together
  const groups = {};
  (data.cases || []).forEach((c) => { (groups[c.group_id || c.case_id] ||= []).push(c); });
  const reports = Object.values(groups).filter((g) => g.some(fits))
    .map((g) => g.sort((a, b) => (a.need > b.need ? 1 : a.need < b.need ? -1 : Number(a.created) - Number(b.created))))
    .sort((a, b) => (b.some(warm) ? 1 : 0) - (a.some(warm) ? 1 : 0)
      || Math.max(...b.map((c) => Number(c.created))) - Math.max(...a.map((c) => Number(c.created)))); // cold night: warmth first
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
          {[['Ready to send', by.matched], ['Waiting for stock', o.waiting_for_stock || by.unmatched], ['On the way', MOVING.reduce((n, k) => n + (by[k] || 0), 0)],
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
            {reports.length === 0 ? <Empty title="Nothing pinned here">No requests with this status.</Empty> : (
              <div className="corkboard">{reports.map((g, i) => {
                const id = g[0].group_id || g[0].case_id;
                return <ReportNote key={id} items={g} i={i} onAct={act} working={working === id || g.some((c) => working === c.case_id)} warmthFirst={g.some(warm)} />;
              })}</div>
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
                <span>{(d.items || [d]).map((it, n) => <span key={n} className="trip-item"><TagLabel need={it.need} /> {qtyText(it.quantity, it.need)} </span>)}→ {d.area || '?'} {d.pin} <small className="muted">by {d.volunteer_name || 'volunteer'} from {d.resource_name}</small></span>
                <span><Pill status={d.status} /> <small className="muted">{ago(d.delivered_at || d.created)}</small></span>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}
