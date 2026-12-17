import { useState } from 'react';
import { Link, Navigate, useNavigate, useSearchParams } from 'react-router-dom';
import { Field, useBusy } from '../components/UI';
import { api } from '../lib/api';
import { USERNAME_RULE, confirmPassword, confirmSignUp, forgotPassword, resendCode, signIn, signUp } from '../lib/auth';
import { config } from '../lib/config';
import { portalPath, useSession } from '../lib/session';
import { useToast } from '../lib/toast';

function AuthShell({ title, sub, children }) {
  return (
    <div className="auth wrap">
      <div className="paper auth-card">
        <span className="tape" />
        <h1>{title}</h1>{sub && <p className="muted">{sub}</p>}
        {children}
      </div>
    </div>
  );
}

function afterLogin(profile) {
  const pending = JSON.parse(sessionStorage.getItem('sardi.pending') || 'null');
  sessionStorage.removeItem('sardi.pending');
  if (pending?.role === 'volunteer' && profile.role === 'citizen' && !profile.volunteer_request) return '/account?apply=1';
  return portalPath(profile);
}

const DEMO = [['rohan', 'Neighbour'], ['asha', 'Volunteer'], ['admin', 'Coordinator']];

export function Login() {
  const { me, refresh } = useSession();
  const nav = useNavigate();
  const [params] = useSearchParams();
  const [login, setLogin] = useState(params.get('user') || params.get('email') || '');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [busy, run] = useBusy();
  if (me) return <Navigate to={portalPath(me)} replace />;

  const submit = (e, em = login, pw = password) => run(async () => {
    e?.preventDefault(); setError('');
    try {
      await signIn(em.trim().toLowerCase(), pw);
      await refresh();
      nav(afterLogin(await api('/me')));
    } catch (err) {
      if (err.code === 'UserNotConfirmedException') nav('/verify?user=' + encodeURIComponent(em.trim().toLowerCase()));
      setError(err.message);
    }
  });

  return (
    <AuthShell title="Log in" sub="One login for neighbours, volunteers and coordinators.">
      <form onSubmit={submit} className="stack">
        <Field label="Username or email"><input autoComplete="username" autoCapitalize="none" spellCheck={false} value={login} onChange={(e) => setLogin(e.target.value)} required /></Field>
        <Field label="Password"><input type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required /></Field>
        {error && <p className="form-error">{error}</p>}
        <button className="btn btn-ink big full" disabled={busy}>{busy ? 'Opening…' : 'Log in'}</button>
      </form>
      <p className="auth-links"><Link to="/forgot">Forgot password?</Link> · New here? <Link to="/signup">Join</Link></p>
      {config.mode === 'local' && (
        <div className="demo-box">
          <p className="hand">Demo accounts (laptop only) · rohan / asha / admin · password demo1234</p>
          <div className="demo-btns">
            {DEMO.map(([em, label]) => <button key={em} className="btn btn-line sm" disabled={busy} onClick={() => submit(null, em, 'demo1234')}>{label}</button>)}
          </div>
        </div>
      )}
    </AuthShell>
  );
}

export function Signup() {
  const [params] = useSearchParams();
  const { me, refresh } = useSession();
  const nav = useNavigate();
  const [role, setRole] = useState(params.get('role') === 'volunteer' ? 'volunteer' : 'citizen');
  const [username, setUsername] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [busy, run] = useBusy();
  if (me) return <Navigate to={portalPath(me)} replace />;

  const submit = (e) => run(async () => {
    e.preventDefault(); setError('');
    try {
      const em = email.trim().toLowerCase();
      const un = username.trim().toLowerCase();
      if (!USERNAME_RULE.test(un)) return setError('Username: 3 to 20 letters, numbers, _ or . (no spaces)');
      sessionStorage.setItem('sardi.pending', JSON.stringify({ email: em, username: un, role }));
      const { needsCode } = await signUp(un, em, password);
      if (needsCode) return nav('/verify?user=' + encodeURIComponent(un) + '&email=' + encodeURIComponent(em));
      await refresh();
      nav(afterLogin(await api('/me')));
    } catch (err) { setError(err.message); }
  });

  return (
    <AuthShell title="Join Sardi Saathi" sub="Volunteers are checked by a coordinator before they get deliveries.">
      <div className="role-pick">
        {[['citizen', 'I want to report', 'and follow what happens'], ['volunteer', 'I can help', 'with food, blankets, medicine, a bed…']].map(([r, t, d]) => (
          <button type="button" key={r} className={'role-opt' + (role === r ? ' on' : '')} onClick={() => setRole(r)}>
            <b>{t}</b><small>{d}</small>
          </button>
        ))}
      </div>
      <form onSubmit={submit} className="stack">
        <Field label="Username (you can log in with it)">
          <div className="at-input"><span aria-hidden="true">@</span>
            <input autoComplete="username" autoCapitalize="none" spellCheck={false} maxLength={20} placeholder="e.g. neha_jaipur"
              value={username} onChange={(e) => setUsername(e.target.value.toLowerCase().replace(/[^a-z0-9_.]/g, ''))} required /></div>
        </Field>
        <Field label="Email"><input type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} required /></Field>
        <Field label="Password (8+ characters, with a number)"><input type="password" autoComplete="new-password" minLength={8} value={password} onChange={(e) => setPassword(e.target.value)} required /></Field>
        {error && <p className="form-error">{error}</p>}
        <button className="btn btn-ink big full" disabled={busy}>{busy ? 'Creating…' : 'Create account'}</button>
      </form>
      <p className="auth-links">Already have an account? <Link to="/login">Log in</Link></p>
    </AuthShell>
  );
}

export function Verify() {
  const [params] = useSearchParams();
  const email = params.get('email') || '';
  const username = params.get('user') || email;
  const nav = useNavigate();
  const toast = useToast();
  const [code, setCode] = useState('');
  const [error, setError] = useState('');
  const [busy, run] = useBusy();

  const submit = (e) => run(async () => {
    e.preventDefault(); setError('');
    try {
      await confirmSignUp(username, code);
      toast('Email verified. Please log in.');
      nav('/login?user=' + encodeURIComponent(username));
    } catch (err) { setError(err.message); }
  });

  return (
    <AuthShell title="Check your email" sub={`We sent a 6-digit code to ${email || 'your email'}.`}>
      <form onSubmit={submit} className="stack">
        <Field label="Code"><input inputMode="numeric" maxLength={6} value={code} onChange={(e) => setCode(e.target.value)} required autoFocus /></Field>
        {error && <p className="form-error">{error}</p>}
        <button className="btn btn-ink big full" disabled={busy}>{busy ? 'Checking…' : 'Verify'}</button>
      </form>
      <p className="auth-links"><button className="linklike" onClick={() => resendCode(username).then(() => toast('New code sent')).catch((e) => setError(e.message))}>Send a new code</button></p>
    </AuthShell>
  );
}

export function Forgot() {
  const nav = useNavigate();
  const toast = useToast();
  const [step, setStep] = useState(1);
  const [email, setEmail] = useState('');
  const [code, setCode] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [busy, run] = useBusy();
  if (config.mode === 'local') return <AuthShell title="Reset password" sub="Not needed in laptop demo mode. The password is demo1234." />;

  const submit = (e) => run(async () => {
    e.preventDefault(); setError('');
    try {
      if (step === 1) { await forgotPassword(email.trim().toLowerCase()); setStep(2); return; }
      await confirmPassword(email.trim().toLowerCase(), code, password);
      toast('Password changed. Please log in.'); nav('/login');
    } catch (err) { setError(err.message); }
  });

  return (
    <AuthShell title="Reset password" sub={step === 1 ? 'We will email you a code.' : 'Enter the code and a new password.'}>
      <form onSubmit={submit} className="stack">
        <Field label="Username or email"><input autoCapitalize="none" value={email} onChange={(e) => setEmail(e.target.value)} required disabled={step === 2} /></Field>
        {step === 2 && <>
          <Field label="Code"><input value={code} onChange={(e) => setCode(e.target.value)} required /></Field>
          <Field label="New password"><input type="password" minLength={8} value={password} onChange={(e) => setPassword(e.target.value)} required /></Field>
        </>}
        {error && <p className="form-error">{error}</p>}
        <button className="btn btn-ink big full" disabled={busy}>{step === 1 ? 'Send code' : 'Change password'}</button>
      </form>
    </AuthShell>
  );
}
