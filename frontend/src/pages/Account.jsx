import { useRef, useState } from 'react';
import { SantaFigure } from '../components/Live';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { Field, Pill, useBusy } from '../components/UI';
import { api, uploadProof } from '../lib/api';
import { portalPath, useSession } from '../lib/session';
import { useToast } from '../lib/toast';

const ROLE_NAME = { citizen: 'Neighbour', volunteer: 'Volunteer', admin: 'Coordinator' };

/** Volunteers can put their own face on the Santa who appears on the home page after a delivery. */
function SantaPhoto({ me, setMe }) {
  const toast = useToast();
  const input = useRef(null);
  const [busy, run] = useBusy();
  const save = (body, msg) => run(async () => {
    try { setMe(await api('/me', { method: 'PUT', body: { display_name: me.display_name, ...body } })); toast(msg); }
    catch (e) { toast(e.message, 'bad'); }
  });
  const pick = async (file) => {
    if (!file) return;
    try { const key = await uploadProof(file, 'avatar'); save({ avatar_key: key, show_face: true }, 'Your Santa has your face now'); }
    catch (e) { toast(e.message, 'bad'); }
    if (input.current) input.current.value = '';
  };
  const showing = me.show_face && me.avatar_url;
  return (
    <div className="paper santa-card">
      <SantaFigure face={showing ? me.avatar_url : ''} name={me.display_name} size={110} />
      <div>
        <h2>Your Santa</h2>
        <p className="muted">After each delivery a Santa joins the parade on the home page with what you brought and the
          area. It says "A Santa" unless you choose to show your first name (and photo). Never who received it.</p>
        <div className="row-start">
          <label className="btn btn-line">
            <input ref={input} type="file" accept="image/jpeg,image/png,image/webp" hidden onChange={(e) => pick(e.target.files[0])} />
            {busy ? 'Uploading…' : me.avatar_url ? 'Change my photo' : 'Add my photo'}
          </label>
          <label className="check"><input type="checkbox" checked={!!me.show_face} disabled={busy}
            onChange={(e) => save({ show_face: e.target.checked }, e.target.checked ? 'You are shown by name' : 'You are shown as "A Santa"')} />
            Show my first name{me.avatar_url ? ' and photo' : ''} on the home page</label>
          <label className="check"><input type="checkbox" checked={!!me.show_org} disabled={busy}
            onChange={(e) => save({ show_org: e.target.checked }, e.target.checked ? 'Your group is on the "Who\'s helping" board' : 'Your group is no longer listed')} />
            List {me.org || 'my group'} on the home page "Who's helping" board (name, area and what you handed over)</label>
        </div>
        <p className="fine">A clear face photo, up to 3 MB. You can hide it any time.</p>
      </div>
    </div>
  );
}

export default function Account() {
  const { me, setMe } = useSession();
  const [params] = useSearchParams();
  const nav = useNavigate();
  const toast = useToast();
  const [apply, setApply] = useState(params.get('apply') === '1' && me.role === 'citizen');
  const [form, setForm] = useState({
    display_name: me.display_name || '', area: me.area || '', pin: me.pin || '', org: me.org || '', phone: (me.phone || '').replace(/\D/g, '').slice(-10),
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
      {me.role === 'volunteer' && me.status === 'active' && <SantaPhoto me={me} setMe={setMe} />}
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
              <Field label="Phone, 10 digits (only coordinators see it)"><input type="tel" inputMode="numeric" maxLength={10} pattern="[6-9][0-9]{9}" title="10-digit mobile number" placeholder="9829012345" value={form.phone} onChange={(e) => setForm({ ...form, phone: e.target.value.replace(/\D/g, '').slice(0, 10) })} required /></Field>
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
