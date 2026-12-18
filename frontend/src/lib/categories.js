// Mirrors backend/sardi/categories.py. Colours are the "tag" colours used across the UI.
export const CATEGORIES = [
  { key: 'food', label: 'Food', unit: 'meals', color: '#e3a018', hint: 'hot meals, ration, chai' },
  { key: 'blankets', label: 'Blankets', unit: 'blankets', color: '#b4442f', hint: 'kambal, razai' },
  { key: 'warm_clothes', label: 'Warm clothes', unit: 'sets', color: '#2f6b4f', hint: 'sweater, jacket, topi, socks' },
  { key: 'medicine', label: 'Medicine', unit: 'kits', color: '#3c6e9e', hint: 'fever, cough, first aid' },
  { key: 'shelter', label: 'Shelter / bed', unit: 'beds', color: '#6b4c9a', hint: 'a safe place to sleep' },
  { key: 'hygiene', label: 'Hygiene kit', unit: 'kits', color: '#2b8a8a', hint: 'soap, pads, toothbrush' },
  { key: 'baby_care', label: 'Baby care', unit: 'kits', color: '#c2577a', hint: 'diapers, baby food, warm wrap' },
];
export const CAT = Object.fromEntries(CATEGORIES.map((c) => [c.key, c]));
export const catOf = (key) => CAT[key] || { key: 'other', label: 'Other', unit: 'items', color: '#6b7280' };
export const qtyText = (n, key) => {
  const unit = catOf(key).unit;
  return `${n} ${Number(n) === 1 && unit.endsWith('s') ? unit.slice(0, -1) : unit}`; // 1 set, 3 sets
};
