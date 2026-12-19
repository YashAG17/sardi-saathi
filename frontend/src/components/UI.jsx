import { useEffect, useRef, useState } from 'react';
import { Link, NavLink, Navigate, useNavigate } from 'react-router-dom';
import { STATUS_LABEL } from '../lib/api';
import { Snowflake } from './Icons';
import Bell from './Bell';
import { portalPath, useSession } from '../lib/session';
import { useTheme } from '../lib/theme';

export function Navbar() {
  const { me, logout } = useSession();
  const [theme, toggleTheme] = useTheme();
  const [open, setOpen] = useState(false);
  const nav = useNavigate();
  const out = () => { logout(); setOpen(false); nav('/'); };
  const menu = useRef(null);
  const burger = useRef(null);
  // the open menu closes on a tap anywhere outside it (or on Escape), not only on ☰ or a link
  useEffect(() => {
    if (!open) return undefined;
    const away = (e) => {
      if (!menu.current?.contains(e.target) && !burger.current?.contains(e.target)) setOpen(false);
    };
    const esc = (e) => { if (e.key === 'Escape') setOpen(false); };
    document.addEventListener('pointerdown', away);
    document.addEventListener('keydown', esc);
    return () => { document.removeEventListener('pointerdown', away); document.removeEventListener('keydown', esc); };
  }, [open]);
  return (
    <header className="nav">
      <div className="wrap nav-in">
        <Link to="/" className="brand" onClick={() => setOpen(false)}><span className="flake"><Snowflake size={22} /></span><span>Sardi Saathi<small>sardi ka saathi</small></span></Link>
        <div className="nav-right">
          {me && <Bell />}
          <button ref={burger} className="burger" onClick={() => setOpen(!open)} aria-label="Menu" aria-expanded={open}>☰</button>
        </div>
        <nav ref={menu} className={'nav-links' + (open ? ' open' : '')} onClick={() => setOpen(false)}>
          <button type="button" className="theme-toggle" onClick={(e) => { e.stopPropagation(); toggleTheme(); }}
            aria-label={theme === 'dark' ? 'Switch to day mode' : 'Switch to night mode'} title={theme === 'dark' ? 'Day mode' : 'Night mode'}>
            <span className="ico" aria-hidden="true">{theme === 'dark' ? '☀' : '☾'}</span>{theme === 'dark' ? 'Day' : 'Night'}
          </button>
          <NavLink to="/" end>Home</NavLink>
          <NavLink to="/report">Report</NavLink>
          <NavLink to="/about">About</NavLink>
          {me && <NavLink to={portalPath(me)}>{me.role === 'admin' ? 'Admin' : me.role === 'volunteer' ? 'Volunteer' : 'My reports'}</NavLink>}
          {me && <NavLink to="/account">Account</NavLink>}
          {me
            ? <button className="btn ghost sm" onClick={out}>Log out <span className="who">{me.username ? '@' + me.username : me.display_name}</span></button>
            : <><NavLink to="/login">Log in</NavLink><Link className="btn sm" to="/signup">Join</Link></>}
        </nav>
      </div>
    </header>
  );
}

export function RequireRole({ roles, children }) {
  const { me, loading } = useSession();
  if (loading) return <Loading />;
  if (!me) return <Navigate to="/login" replace />;
  if (!roles.includes(me.role)) return <Navigate to={portalPath(me)} replace />;
  return children;
}

export const Loading = ({ text = 'Loading…' }) => <div className="loading"><span className="spinner" />{text}</div>;

export function Empty({ title, children }) {
  return <div className="empty"><b>{title}</b>{children && <p>{children}</p>}</div>;
}

export const Pill = ({ status }) => <span className={'pill ' + status}>{STATUS_LABEL[status] || status}</span>;

export function Field({ label, hint, children }) {
  return <label className="field"><span>{label}</span>{children}{hint && <small>{hint}</small>}</label>;
}

export function useBusy() {
  const [busy, setBusy] = useState(false);
  const run = async (fn) => { setBusy(true); try { return await fn(); } finally { setBusy(false); } };
  return [busy, run];
}
