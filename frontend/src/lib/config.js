const raw = window.SARDI_CONFIG || {};
export const config = {
  mode: raw.mode || 'local',
  apiUrl: (raw.apiUrl || '/api').replace(/\/$/, ''),
  region: raw.region,
  userPoolId: raw.userPoolId,
  userPoolClientId: raw.userPoolClientId,
  banners: Array.isArray(raw.banners) ? raw.banners : [],
};
export const isConfigured = config.mode === 'local' || !/YOUR-|XXXX/.test(config.apiUrl + config.userPoolId + config.userPoolClientId);
