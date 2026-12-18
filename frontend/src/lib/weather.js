// Tonight's weather and air for the city, from Open-Meteo (free, no key, CC BY 4.0 - credited on the
// About page). Used for the cold-wave alert: when it is very cold, blankets and shelter go first.
import { useEffect, useState } from 'react';
import { config } from './config';

const CITY = { name: 'Jaipur', lat: 26.91, lng: 75.79, ...(config.city || {}) };
const KEY = 'sardi.weather';
const FRESH = 30 * 60 * 1000;

/** How cold tonight is, in words. The thresholds follow the usual Indian plains rule of thumb. */
export function coldLevel(min) {
  if (min == null) return null;
  if (min <= 4) return { level: 'severe', label: 'Severe cold wave' };
  if (min <= 7) return { level: 'wave', label: 'Cold wave' };
  if (min <= 10) return { level: 'cold', label: 'Cold night' };
  return { level: 'mild', label: 'Chilly' };
}

export function aqiWords(aqi) {
  if (aqi == null) return '';
  if (aqi <= 50) return 'good';
  if (aqi <= 100) return 'moderate';
  if (aqi <= 150) return 'unhealthy for some';
  if (aqi <= 200) return 'unhealthy';
  return 'very unhealthy';
}

async function fetchWeather() {
  const q = `latitude=${CITY.lat}&longitude=${CITY.lng}&timezone=auto`;
  const [w, a] = await Promise.all([
    fetch(`https://api.open-meteo.com/v1/forecast?${q}&current=temperature_2m,apparent_temperature,wind_speed_10m&daily=temperature_2m_min,temperature_2m_max,sunset&forecast_days=2`).then((r) => r.json()),
    fetch(`https://air-quality-api.open-meteo.com/v1/air-quality?${q}&current=us_aqi,pm2_5`).then((r) => r.json()).catch(() => ({})),
  ]);
  // tonight's low is the lower of today's and tomorrow's minimum (the coldest hour is before dawn)
  const mins = w.daily?.temperature_2m_min || [];
  const low = mins.length ? Math.min(...mins.slice(0, 2)) : null;
  return {
    city: CITY.name,
    now: w.current?.temperature_2m ?? null,
    feels: w.current?.apparent_temperature ?? null,
    wind: w.current?.wind_speed_10m ?? null,
    low: low == null ? null : Math.round(low),
    sunset: w.daily?.sunset?.[0] || null,
    aqi: a.current?.us_aqi ?? null,
    at: Date.now(),
  };
}

/** {city, now, feels, low, sunset, aqi} or null while loading / offline. Cached for 30 minutes. */
export function useWeather() {
  const [data, setData] = useState(() => {
    try { const c = JSON.parse(sessionStorage.getItem(KEY)); return c && Date.now() - c.at < FRESH ? c : null; } catch { return null; }
  });
  useEffect(() => {
    if (data) return undefined;
    let alive = true;
    fetchWeather().then((d) => {
      if (!alive || d.low == null) return;
      sessionStorage.setItem(KEY, JSON.stringify(d)); setData(d);
    }).catch(() => {});
    return () => { alive = false; };
  }, [data]);
  return data;
}

/** True when tonight is cold enough to put warmth first. */
export const isColdNight = (w) => w && w.low != null && w.low <= 10;
export const WARMTH_FIRST = ['blankets', 'shelter', 'warm_clothes'];
