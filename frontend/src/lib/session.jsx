import { createContext, useCallback, useContext, useEffect, useState } from 'react';
import { api } from './api';
import { getToken, signOut } from './auth';

const SessionContext = createContext(null);

export function SessionProvider({ children }) {
  const [me, setMe] = useState(null);
  const [loading, setLoading] = useState(true);

  const refresh = useCallback(async () => {
    try {
      const token = await getToken();
      setMe(token ? await api('/me') : null);
    } catch {
      setMe(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { refresh(); }, [refresh]);
  useEffect(() => {
    const out = () => { signOut(); setMe(null); };
    window.addEventListener('sardi:signed-out', out);
    return () => window.removeEventListener('sardi:signed-out', out);
  }, []);

  const logout = useCallback(() => { signOut(); setMe(null); }, []);
  return <SessionContext.Provider value={{ me, setMe, loading, refresh, logout }}>{children}</SessionContext.Provider>;
}

export const useSession = () => useContext(SessionContext);

export const portalPath = (me) => (!me ? '/login' : me.role === 'admin' ? '/admin'
  : me.role === 'volunteer' ? '/volunteer' : '/citizen');
