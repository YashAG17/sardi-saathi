import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Barcode, Stamp, StockStack, TagLabel, TagPicker } from '../components/Craft';
import { Empty, Field, Loading, useBusy } from '../components/UI';
import { ago, api } from '../lib/api';
import { catOf, qtyText } from '../lib/categories';
import { useSession } from '../lib/session';
import { useToast } from '../lib/toast';

function Pending({ me }) {
  return (
    <div className="wrap page narrow">
      <div className="paper center-card">
        <span className="tape" />
        <Stamp show text="Under review" color="#3c6e9e" />
        <h1>Thank you, {me.display_name}</h1>
        <p className="muted">A coordinator is checking the details for <b>{me.org}</b>. This keeps fake “shelters” away from
          people who are already in a hard place. You can still report needs meanwhile.</p>
        <div className="row-center"><Link className="btn btn-ink" to="/citizen">Report a need</Link><Link className="btn btn-line" to="/account">Edit my details</Link></div>
      </div>
    </div>
  );
}

function Crate({ r, onChange }) {
  const toast = useToast();
  const [busy, run] = useBusy();
  const c = catOf(r.category);
  const update = (body) => run(async () => {
    try { onChange(await api('/volunteer/resources/' + r.resource_id, { method: 'PUT', body })); }
    catch (e) { toast(e.message, 'bad'); }
  });
  return (
    <div className={'crate' + (r.active ? '' : ' paused')} style={{ '--c': c.color }}>
      <div className="crate-label">
        <TagLabel need={r.category} />
        <span className="crate-name">{r.name}</span>
        <small>{r.area || '—'} · {r.pin} · updated {ago(r.updated)}</small>
      </div>
      <StockStack quantity={r.quantity} need={r.category} />
      <div className="crate-controls">
        <button className="knob" disabled={busy || r.quantity <= 0} onClick={() => update({ quantity: r.quantity - 1 })} aria-label="One less">−</button>
        <span className="crate-n"><b>{r.quantity}</b> {c.unit}</span>
        <button className="knob" disabled={busy} onClick={() => update({ quantity: r.quantity + 1 })} aria-label="One more">+</button>
        <button className="knob wide" disabled={busy} onClick={() => update({ quantity: r.quantity + 10 })}>+10</button>
        <button className="linklike small" disabled={busy} onClick={() => update({ active: !r.active })}>{r.active ? 'Pause' : 'Resume'}</button>
      </div>
    </div>
  );
}

function Slip({ d, onDone }) {
  const toast = useToast();
  const [done, setDone] = useState(false);
  const deliver = async () => {
    try {
      await api(`/volunteer/deliveries/${d.delivery_id}/delivered`, { method: 'POST' });
      setDone(true); toast('Marked delivered. Thank you!');
      setTimeout(onDone, 1200);
    } catch (err) { toast(err.message, 'bad'); }
  };
  return (
    <div className="slip">
      <div className="slip-main">
        <div className="slip-top"><span className="slip-kicker">Delivery slip</span><Barcode id={d.delivery_id} /></div>
        <p className="slip-what"><TagLabel need={d.need} /> <b>{qtyText(d.quantity, d.need)}</b></p>
        <p className="slip-to">To: <b>{d.area || 'area not given'}</b> · {d.pin}</p>
        <p className="meta">Take from {d.resource_name} · approved {ago(d.created)}</p>
      </div>
      <div className="slip-stub">
        <button className="btn btn-ink" onClick={deliver} disabled={done}>Mark delivered</button>
      </div>
      <Stamp show={done} text="Delivered" color="#2f6b4f" />
    </div>
  );
}

export default function Volunteer() {
  const { me } = useSession();
  const toast = useToast();
  const [stock, setStock] = useState(null);
  const [deliveries, setDeliveries] = useState(null);
  const [form, setForm] = useState({ name: me.org || '', area: me.area || '', pin: me.pin || '', quantity: '', type: 'shelter', category: '' });
  const [busy, run] = useBusy();

  const load = useCallback(async () => {
    try {
      const [s, d] = await Promise.all([api('/volunteer/resources'), api('/volunteer/deliveries')]);
      setStock(s); setDeliveries(d);
    } catch (e) { toast(e.message, 'bad'); }
  }, [toast]);
  useEffect(() => { if (me.status === 'active') { load(); const t = setInterval(load, 20000); return () => clearInterval(t); } return undefined; }, [load, me.status]);

  if (me.status !== 'active') return <Pending me={me} />;

  const add = (e) => run(async () => {
    e.preventDefault();
    if (!form.category) return toast('Pick what kind of stock this is', 'bad');
    try {
      await api('/volunteer/resources', { method: 'POST', body: { ...form, quantity: Number(form.quantity || 0) } });
      toast('Added to your shelf'); setForm({ ...form, quantity: '', category: '' }); load();
    } catch (err) { toast(err.message, 'bad'); }
  });

  const todo = (deliveries || []).filter((d) => d.status === 'assigned');
  const done = (deliveries || []).filter((d) => d.status === 'delivered');

  return (
    <div className="wrap page">
      <header className="page-head">
        <div><p className="hand page-hand">volunteer's desk · {me.org}</p><h1>Shukriya, {me.display_name}</h1>
          <p className="muted">{todo.length ? `${todo.length} ${todo.length === 1 ? 'delivery is' : 'deliveries are'} waiting for you.` : 'No deliveries waiting right now.'} {done.length} done so far.</p></div>
      </header>

      <section className="block">
        <h2>To deliver</h2>
        {deliveries == null ? <Loading /> : todo.length === 0
          ? <Empty title="Your slip tray is empty">When a coordinator approves a request using your stock, a slip appears here.</Empty>
          : <div className="slips">{todo.map((d) => <Slip key={d.delivery_id} d={d} onDone={load} />)}</div>}
      </section>

      <div className="split">
        <section className="block">
          <h2>My shelf</h2>
          {stock == null ? <Loading /> : stock.length === 0
            ? <Empty title="The shelf is empty">Add what you can give, one line per kind of help.</Empty>
            : <div className="shelf">{stock.map((r) => <Crate key={r.resource_id} r={r} onChange={(u) => setStock(stock.map((x) => x.resource_id === u.resource_id ? u : x))} />)}</div>}
        </section>
        <div className="paper">
          <h2>Add to my shelf</h2>
          <form className="stack" onSubmit={add}>
            <TagPicker compact value={form.category} onChange={(category) => setForm({ ...form, category })} />
            <div className="grid2">
              <Field label={'How many ' + (form.category ? catOf(form.category).unit : 'units')}><input type="number" min="0" max="100000" value={form.quantity} onChange={(e) => setForm({ ...form, quantity: e.target.value })} required /></Field>
              <Field label="Kind of place"><select value={form.type} onChange={(e) => setForm({ ...form, type: e.target.value })}>
                <option value="shelter">Shelter</option><option value="ngo">NGO store</option><option value="volunteer">My own stock</option></select></Field>
            </div>
            <Field label="Place name"><input maxLength={80} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} required /></Field>
            <div className="grid2">
              <Field label="Area"><input maxLength={80} value={form.area} onChange={(e) => setForm({ ...form, area: e.target.value })} /></Field>
              <Field label="PIN code"><input inputMode="numeric" maxLength={6} value={form.pin} onChange={(e) => setForm({ ...form, pin: e.target.value.replace(/\D/g, '') })} required /></Field>
            </div>
            <button className="btn btn-ink big" disabled={busy}>{busy ? 'Adding…' : 'Add to shelf'}</button>
          </form>
        </div>
      </div>

      {done.length > 0 && (
        <section className="block">
          <h2>Delivered</h2>
          <ul className="ledger">{done.map((d) => <li key={d.delivery_id}><span>✓ {qtyText(d.quantity, d.need)} → {d.area} {d.pin}</span><small>{ago(d.delivered_at)}</small></li>)}</ul>
        </section>
      )}
    </div>
  );
}
