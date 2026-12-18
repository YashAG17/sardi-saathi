// The bell in the top bar: each person's own updates (approved, picked up, on the way, delivered...).
// If they allow it, new updates also pop up as phone/desktop notifications while the site is open.
import { useCallback, useEffect, useRef, useState } from 'react';
import { ago, api } from '../lib/api';

const LAST = 'sardi.lastNotified';
const canPop = () => typeof Notification !== 'undefined';

export default function Bell() {
  const [box, setBox] = useState({ items: [], unread: 0 });
  const [open, setOpen] = useState(false);
  const [perm, setPerm] = useState(canPop() ? Notification.permission : 'unsupported');
  const ref = useRef(null);

  const load = useCallback(async () => {
    try {
      const b = await api('/me/notifications');
      setBox(b);
      const newest = b.items.find((i) => i.new);
      const last = localStorage.getItem(LAST) || '';
      if (newest && newest.nid > last) {
        localStorage.setItem(LAST, newest.nid);
        if (last && canPop() && Notification.permission === 'granted') {
          try { new Notification(newest.title, { body: newest.body, tag: newest.nid }); } catch { /* phones need a service worker */ }
        }
      }
    } catch { /* signed out or offline: try again next round */ }
  }, []);
  useEffect(() => { load(); const t = setInterval(load, 15000); return () => clearInterval(t); }, [load]);
  useEffect(() => {
    const close = (e) => { if (open && ref.current && !ref.current.contains(e.target)) setOpen(false); };
    document.addEventListener('pointerdown', close);
    return () => document.removeEventListener('pointerdown', close);
  }, [open]);

  const toggle = async () => {
    const next = !open;
    setOpen(next);
    if (next && box.unread) {
      try { await api('/me/notifications/read', { method: 'POST' }); } catch { /* ignore */ }
      setTimeout(() => setBox((b) => ({ ...b, unread: 0 })), 2500); // let them see which ones are new first
    }
  };
  const allow = async () => { if (canPop()) setPerm(await Notification.requestPermission()); };

  return (
    <div className="bell-wrap" ref={ref} onClick={(e) => e.stopPropagation()}>
      <button type="button" className={'bell' + (box.unread ? ' ring' : '')} onClick={toggle} aria-label={`Updates, ${box.unread} new`} aria-expanded={open}>
        <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path d="M12 3a6 6 0 0 0-6 6v4l-2 3h16l-2-3V9a6 6 0 0 0-6-6zm-2 15a2 2 0 0 0 4 0" fill="none" stroke="currentColor" strokeWidth="2" strokeLinejoin="round" /></svg>
        {box.unread > 0 && <span className="bell-n">{box.unread > 9 ? '9+' : box.unread}</span>}
      </button>
      {open && (
        <div className="bell-panel" role="dialog" aria-label="Your updates">
          <div className="bell-top"><b>Your updates</b>{perm === 'default' && <button className="linklike small" onClick={allow}>Turn on pop-up alerts</button>}
            {perm === 'granted' && <small className="muted">pop-ups on ✓</small>}</div>
          {box.items.length === 0 ? <p className="muted bell-empty">Nothing yet. Updates about your reports and deliveries show up here.</p> : (
            <ul>{box.items.map((n) => (
              <li key={n.nid} className={n.new ? 'new' : ''}><b>{n.title}</b>{n.body && <span>{n.body}</span>}<small>{ago(n.at)}</small></li>
            ))}</ul>
          )}
        </div>
      )}
    </div>
  );
}
