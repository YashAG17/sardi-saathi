import { useCallback, useEffect, useState } from 'react';
import ReportForm from '../components/ReportForm';
import { PinnedNote, RouteLine, TagLabel } from '../components/Craft';
import Tracker from '../components/Tracker';
import { Empty, Loading, Pill } from '../components/UI';
import { MOVING, ago, api, peopleText } from '../lib/api';
import { qtyText } from '../lib/categories';
import { useSession } from '../lib/session';
import { useToast } from '../lib/toast';

const PAPERS = ['#fffdf6', '#fff6d8', '#eaf3ff', '#f0f7ec'];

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
  const groups = {};
  (reports || []).filter((r) => r.status === 'delivered').forEach((r) => { groups[r.group_id || r.case_id] = Number(r.people || 0); });
  const helped = Object.values(groups).reduce((a, b) => a + b, 0);
  const onRoad = (reports || []).filter((r) => [...MOVING, 'delivered'].includes(r.status) && r.volunteer_name)
    .sort((a, b) => (MOVING.includes(b.status) ? 1 : 0) - (MOVING.includes(a.status) ? 1 : 0)).slice(0, 4);

  return (
    <div className="wrap page">
      <header className="page-head">
        <div><p className="hand page-hand">neighbour's desk</p><h1>Namaste, {me.display_name}</h1>
          <p className="muted">{helped ? `Because of your reports, ${helped} ${helped === 1 ? 'person was' : 'people were'} helped.` : 'Your reports show up here with their whole journey.'}</p></div>
        {me.role === 'volunteer' && me.status === 'pending' && <div className="notice">Your volunteer application is waiting for a coordinator.</div>}
      </header>
      {onRoad.some((r) => MOVING.includes(r.status)) && (
        <section className="block">
          <h2>Coming to you</h2>
          <div className="trackers">{onRoad.filter((r) => MOVING.includes(r.status)).map((r) => <Tracker key={r.case_id} c={r} />)}</div>
        </section>
      )}
      <div className="split">
        <div className="paper"><h2>Report a need</h2><ReportForm onDone={load} /></div>
        <section>
          <h2>My reports</h2>
          {reports == null ? <Loading /> : reports.length === 0
            ? <Empty title="Nothing pinned yet">When you report something, you can follow it here, stop by stop.</Empty>
            : <div className="notes-col">{reports.map((r, i) => (
              <PinnedNote key={r.case_id} tilt={i % 2 ? 0.8 : -0.8} color={PAPERS[i % PAPERS.length]}>
                <div className="note-top"><TagLabel need={r.need} /><Pill status={r.status} /></div>
                <p className="hand big-hand">“{r.text}”</p>
                <p className="meta"><b>{qtyText(r.quantity || r.people, r.need)}</b> for {peopleText(r.people)} · {r.area || 'area not given'} · {r.pin || 'no PIN'} · {ago(r.created)}</p>
                {r.group_size > 1 && <p className="meta">one of {r.group_size} things in the same report</p>}
                {r.resource_name && <p className="meta">{r.volunteer_name ? <>{r.volunteer_name} · </> : 'Coming from '}<b>{r.resource_name}</b></p>}
                {r.proof_status && <p className={'proof-chip static ' + r.proof_status}>📎 {r.proof_count || 0} proof · {
                  { pending: 'waiting for a coordinator to check', verified: 'checked, looks genuine', rejected: 'could not be confirmed' }[r.proof_status]}</p>}
                {r.status === 'rejected' && r.proof_note && <p className="meta">Coordinator's note: {r.proof_note}</p>}
                <RouteLine history={r.history} status={r.status} />
                {['unmatched', 'matched'].includes(r.status) && <button className="linklike small" onClick={() => cancel(r.case_id)}>Take it off the board</button>}
              </PinnedNote>
            ))}</div>}
        </section>
      </div>
    </div>
  );
}
