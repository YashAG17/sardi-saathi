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

export const PROOF_TYPES = ['image/jpeg', 'image/png', 'image/webp', 'video/mp4', 'video/webm', 'video/quicktime'];

/** Upload one proof photo/video: get a 5-minute ticket from our API, then send the file straight to S3. */
export async function uploadProof(file) {
  if (!PROOF_TYPES.includes(file.type)) throw new Error('Use a photo (JPG, PNG, WebP) or a video (MP4, WebM, MOV)');
  const limit = file.type.startsWith('video/') ? 25 : 8;
  if (file.size > limit * 1024 * 1024) throw new Error(`Too big: ${file.type.startsWith('video/') ? 'videos' : 'photos'} up to ${limit} MB`);
  const ticket = await api('/citizen/proof-upload', { method: 'POST', body: { content_type: file.type, size: file.size } });
  const form = new FormData();
  Object.entries(ticket.fields).forEach(([k, v]) => form.append(k, v));
  form.append('file', file); // S3 needs the file last
  const headers = {};
  if (config.mode === 'local') headers.Authorization = 'Bearer ' + (await getToken());
  const url = ticket.url.startsWith('/') && config.mode !== 'local' ? config.apiUrl + ticket.url : ticket.url;
  let res;
  try { res = await fetch(url, { method: 'POST', body: form, headers }); } catch { throw new Error('Upload failed. Check your internet and try again.'); }
  if (!res.ok) throw new Error('Upload was refused (' + res.status + '). Try a smaller file.');
  return ticket.key;
}
