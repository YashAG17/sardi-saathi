import { HashRouter, Link, Route, Routes, useLocation } from 'react-router-dom';
import { useEffect } from 'react';
import { ClickSpark, Snowfall } from './components/Craft';
import ReportForm from './components/ReportForm';
import { Navbar, RequireRole } from './components/UI';
import { isConfigured } from './lib/config';
import { SessionProvider } from './lib/session';
import { ToastProvider } from './lib/toast';
import About from './pages/About';
import Account from './pages/Account';
import Admin from './pages/Admin';
import { Forgot, Login, Signup, Verify } from './pages/Auth';
import Citizen from './pages/Citizen';
import Landing from './pages/Landing';
import Volunteer from './pages/Volunteer';

function ScrollTop() {
  const { pathname } = useLocation();
  useEffect(() => { window.scrollTo(0, 0); }, [pathname]);
  return null;
}

function ReportPage() {
  return (
    <div className="wrap page narrow">
      <p className="hand page-hand">with proof, from a verified account</p>
      <h1>Pin a need</h1>
      <div className="paper"><ReportForm /></div>
    </div>
  );
}

const NotFound = () => <div className="wrap page narrow center"><h1>Lost in the fog</h1><Link className="btn btn-ink" to="/">Back to the board</Link></div>;

export default function App() {
  return (
    <HashRouter>
      <ToastProvider>
        <SessionProvider>
          <Snowfall />
          <ClickSpark />
          <ScrollTop />
          {!isConfigured && <div className="config-warn">Setup needed: fill in apiUrl, userPoolId and userPoolClientId in config.js</div>}
          <Navbar />
          <main className="routes">
            <Routes>
              <Route path="/" element={<Landing />} />
              <Route path="/about" element={<About />} />
              <Route path="/report" element={<ReportPage />} />
              <Route path="/login" element={<Login />} />
              <Route path="/signup" element={<Signup />} />
              <Route path="/verify" element={<Verify />} />
              <Route path="/forgot" element={<Forgot />} />
              <Route path="/account" element={<RequireRole roles={['citizen', 'volunteer', 'admin']}><Account /></RequireRole>} />
              <Route path="/citizen" element={<RequireRole roles={['citizen', 'volunteer', 'admin']}><Citizen /></RequireRole>} />
              <Route path="/volunteer" element={<RequireRole roles={['volunteer']}><Volunteer /></RequireRole>} />
              <Route path="/admin" element={<RequireRole roles={['admin']}><Admin /></RequireRole>} />
              <Route path="*" element={<NotFound />} />
            </Routes>
          </main>
          <footer className="foot wrap">
            <span className="hand">Sardi Saathi · made in Jaipur for Winter Hacks 2026</span>
            <span>We never ask for names or faces. Proof photos are seen only by coordinators and deleted after 30 days.</span>
            <span><Link to="/about">About &amp; how it's built</Link> · interaction ideas from React Bits</span>
          </footer>
        </SessionProvider>
      </ToastProvider>
    </HashRouter>
  );
}
