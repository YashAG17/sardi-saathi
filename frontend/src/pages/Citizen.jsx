import { useCallback, useEffect, useState } from 'react';
import ReportForm from '../components/ReportForm';
import { PinnedNote, RouteLine, TagLabel } from '../components/Craft';
import Tracker from '../components/Tracker';
import { Empty, Loading, Pill } from '../components/UI';
import { MOVING, ago, api, peopleText, shownStatus } from '../lib/api';
import { qtyText } from '../lib/categories';
import { useSession } from '../lib/session';
import { useToast } from '../lib/toast';

const PAPERS = ['#fffdf6', '#fff6d8', '#eaf3ff', '#f0f7ec'];
const PROOF_TEXT = { pending: 'waiting for a coordinator to check', verified: 'checked, looks genuine', rejected: 'could not be confirmed' };

/** What happened to one item, in plain words. */
function itemWhy(r) {
  const of = Number(r.quantity_asked || 0) > Number(r.quantity) ? ` (part of ${r.quantity_asked})` : '';
  if (r.status === 'declined') return 'Not sent' + (r.decline_note ? `: ${r.decline_note}` : '. You can report again if it is still needed.');
  if (r.status === 'rejected') return r.proof_note ? `Closed: ${r.proof_note}` : 'Closed: the proof could not be confirmed.';
  if (r.status === 'cancelled') return 'You took it off the board.';
  if (r.waiting) return 'No stock nearby yet. It stays on the board and is sent as soon as someone adds some.';
  if (['unmatched', 'matched'].includes(r.status)) return r.status === 'matched' ? 'Stock found nearby. Waiting for the coordinator.' : 'Looking for stock nearby.';
  return `${r.volunteer_name || 'A volunteer'}${r.resource_name ? ' from ' + r.resource_name : ''}${of}`;
}

function ReportCard({ g, i, cancel }) {
  const head = g[0];
  const open = g.filter((r) => ['unmatched', 'matched'].includes(r.status));
  const furthest = g.find((r) => r.status === 'delivered') || g.find((r) => MOVING.includes(r.status)) || head;
  return (
    <PinnedNote tilt={i % 2 ? 0.8 : -0.8} color={PAPERS[i % PAPERS.length]}>
      <div className="note-top"><span className="tag-row">{[...new Set(g.map((r) => r.need))].map((n) => <TagLabel key={n} need={n} />)}</span>
        <small className="muted">{ago(head.created)}</small></div>
      <p className="hand big-hand">“{head.text}”</p>
      <p className="meta">For {peopleText(head.people)} · {head.area || 'area not given'} · {head.pin || 'no PIN'}</p>
      {head.proof_status && <p className={'proof-chip static ' + head.proof_status}>📎 {head.proof_count || 0} proof · {PROOF_TEXT[head.proof_status]}</p>}
      <ul className="item-status">
        {g.map((r) => (
          <li key={r.case_id}><TagLabel need={r.need} /> <b>{qtyText(r.quantity, r.need)}</b> <Pill status={shownStatus(r)} />
            <span className="why">{itemWhy(r)}</span></li>
        ))}
      </ul>
      {g.length === 1 && <RouteLine history={furthest.history} status={furthest.status} />}
      {open.length > 0 && <button className="linklike small" onClick={() => open.forEach((r) => cancel(r.case_id))}>
        {open.length === g.length ? 'Take it off the board' : `Cancel the ${open.length} item${open.length > 1 ? 's' : ''} not sent yet`}</button>}
    </PinnedNote>
  );
}

export default function Citizen() {
  const { me } = useSession();
  const toast = useToast();
  const [reports, setReports] = useState(null);
  const load = useCallback(() => api('/citizen/reports').then(setReports).catch((e) => toast(e.message, 'bad')), [toast]);
  const moving = (reports || []).some((r) => ['picked_up', 'on_the_way'].includes(r.status));
  // refresh faster while something is on the road, so the rider moves on the map
  useEffect(() => { load(); const t = setInterval(load, moving ? 10000 : 20000); return () => clearInterval(t); }, [load, moving]);

  const cancel = async (id) => {
    try { await api(`/citizen/reports/${id}/cancel`, { method: 'POST' }); toast('Report taken off the board'); load(); }
    catch (e) { toast(e.message, 'bad'); }
  };
  const helpedBy = {};
  (reports || []).filter((r) => r.status === 'delivered').forEach((r) => { helpedBy[r.group_id || r.case_id] = Number(r.people || 0); });
  const helped = Object.values(helpedBy).reduce((a, b) => a + b, 0);
  // one trip can carry several things (food + blankets): show it once, saying everything it brings
  const trips = {};
  (reports || []).filter((r) => MOVING.includes(r.status) && r.volunteer_name).forEach((r) => {
    const k = r.delivery_id || r.case_id;
    if (!trips[k]) trips[k] = { ...r, parts: [] };
    trips[k].parts.push(qtyText(r.quantity, r.need));
  });
  const onRoad = Object.values(trips).map((t) => ({ ...t, what: t.parts.join(' + ') }));
  // one note per report, with every item and what happened to it
  const byReport = {};
  (reports || []).forEach((r) => { (byReport[r.group_id || r.case_id] ||= []).push(r); });
  const notes = Object.values(byReport).map((g) => g.sort((a, b) => (a.need > b.need ? 1 : a.need < b.need ? -1 : 0)));

  return (
    <div className="wrap page">
      <header className="page-head">
        <div><p className="hand page-hand">neighbour's desk</p><h1>Namaste, {me.display_name}</h1>
          <p className="muted">{helped ? `Because of your reports, ${helped} ${helped === 1 ? 'person was' : 'people were'} helped.` : 'Your reports show up here with their whole journey.'}</p></div>
        {me.role === 'volunteer' && me.status === 'pending' && <div className="notice">Your volunteer application is waiting for a coordinator.</div>}
      </header>
      {onRoad.length > 0 && (
        <section className="block">
          <h2>Coming to you</h2>
          <div className="trackers">{onRoad.map((r) => <Tracker key={r.delivery_id || r.case_id} c={r} />)}</div>
        </section>
      )}
      <div className="split">
        <div className="paper"><h2>Report a need</h2><ReportForm onDone={load} /></div>
        <section>
          <h2>My reports</h2>
          {reports == null ? <Loading /> : notes.length === 0
            ? <Empty title="Nothing pinned yet">When you report something, you can follow it here, stop by stop.</Empty>
            : <div className="notes-col">{notes.map((g, i) => <ReportCard key={g[0].group_id || g[0].case_id} g={g} i={i} cancel={cancel} />)}</div>}
        </section>
      </div>
    </div>
  );
}
