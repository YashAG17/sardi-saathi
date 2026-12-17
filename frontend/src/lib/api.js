import { config } from './config';
import { getToken } from './auth';

export async function api(path, { method = 'GET', body, auth = true } = {}) {
  const headers = {};
  if (body) headers['Content-Type'] = 'application/json';
  if (auth) {
    const token = await getToken();
    if (token) headers.Authorization = 'Bearer ' + token;
  }
  let res;
  try {
    res = await fetch(config.apiUrl + path, { method, headers, body: body ? JSON.stringify(body) : undefined });
  } catch {
    throw new Error('Cannot reach the server. Check apiUrl in config.js and your internet connection.');
  }
  const data = await res.json().catch(() => ({}));
  if (res.status === 401 && auth) window.dispatchEvent(new Event('sardi:signed-out'));
  if (res.status === 401) throw Object.assign(new Error('Please sign in again'), { status: 401 });
  if (!res.ok) throw Object.assign(new Error(data.error || data.message || 'Error ' + res.status), { status: res.status });
  return data;
}

export const STATUS_LABEL = {
  reported: 'Reported', unmatched: 'Looking for stock', matched: 'Matched', approved: 'On the way',
  delivered: 'Delivered', cancelled: 'Cancelled', assigned: 'To deliver', pending: 'Pending', active: 'Active',
  rejected: 'Rejected',
};

export function ago(sec) {
  const d = Math.max(0, Date.now() / 1000 - Number(sec || 0));
  if (d < 60) return 'just now';
  if (d < 3600) return Math.floor(d / 60) + ' min ago';
  if (d < 86400) return Math.floor(d / 3600) + ' h ago';
  return Math.floor(d / 86400) + ' d ago';
}

export const peopleText = (n) => (Number(n) === 1 ? '1 person' : (Number(n) || 'Some') + ' people');
