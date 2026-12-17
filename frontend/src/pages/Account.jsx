import { useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { Field, Pill, useBusy } from '../components/UI';
import { api } from '../lib/api';
import { portalPath, useSession } from '../lib/session';
import { useToast } from '../lib/toast';

const ROLE_NAME = { citizen: 'Neighbour', volunteer: 'Volunteer', admin: 'Coordinator' };

export default function Account() {
  const { me, setMe } = useSession();
  const [params] = useSearchParams();
  const nav = useNavigate();
  const toast = useToast();
  const [apply, setApply] = useState(params.get('apply') === '1' && me.role === 'citizen');
  const [form, setForm] = useState({
    display_name: me.display_name || '', area: me.area || '', pin: me.pin || '', org: me.org || '', phone: me.phone || '',
  });
  const [error, setError] = useState('');
  const [busy, run] = useBusy();
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });

  const save = (e) => run(async () => {
    e.preventDefault(); setError('');
    try {
      const updated = await api('/me', { method: 'PUT', body: { ...form, ...(apply ? { role: 'volunteer' } : {}) } });
      setMe(updated);
      toast(apply ? 'Application sent. A coordinator will check it.' : 'Saved');
      setApply(false);
      if (apply) nav(portalPath(updated));
    } catch (err) { setError(err.message); }
  });

  const isVol = me.role === 'volunteer' || apply;
  return (
    <div className="wrap page narrow">
      <header className="page-head">
        <div><p className="hand page-hand">your card</p><h1>{me.display_name}</h1><p className="muted">{me.username && <b>@{me.username} · </b>}{me.email}</p></div>
        <div className="head-pills"><span className={'role-badge ' + me.role}>{ROLE_NAME[me.role]}</span><Pill status={me.status} /></div>
      </header>
      {me.volunteer_request === 'rejected' && me.role === 'citizen' && (
        <div className="notice warn">Your last volunteer application was not approved. You can update your details and apply again.</div>
      )}
      <div className="paper">
        <form className="stack" onSubmit={save}>
          <div className="grid2">
            <Field label="Name to show"><input maxLength={40} value={form.display_name} onChange={set('display_name')} required /></Field>
            <Field label="Your area"><input maxLength={80} value={form.area} onChange={set('area')} placeholder="Malviya Nagar" /></Field>
          </div>
          <Field label="PIN code"><input inputMode="numeric" maxLength={6} value={form.pin} onChange={set('pin')} placeholder="302017" /></Field>
          {isVol && (
            <div className="grid2">
              <Field label="Shelter, NGO or group name"><input maxLength={80} value={form.org} onChange={set('org')} required /></Field>
              <Field label="Phone (only coordinators see it)"><input inputMode="tel" maxLength={20} value={form.phone} onChange={set('phone')} required /></Field>
            </div>
          )}
          {me.role === 'citizen' && (
            <label className="check"><input type="checkbox" checked={apply} onChange={(e) => setApply(e.target.checked)} />
              I want to volunteer or register a shelter. A coordinator will check my details first.</label>
          )}
          {error && <p className="form-error">{error}</p>}
          <button className="btn btn-ink big" disabled={busy}>{busy ? 'Saving…' : apply ? 'Send volunteer application' : 'Save'}</button>
        </form>
      </div>
    </div>
  );
}
