import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { PROOF_TYPES, api, peopleText, uploadProof } from '../lib/api';
import { catOf, qtyText } from '../lib/categories';
import { useSession } from '../lib/session';
import { useToast } from '../lib/toast';
import { PinnedNote, Stamp, TagPicker } from './Craft';
import { Field, useBusy } from './UI';

// [words, PIN, area, people, {category: how many}]
const EXAMPLES = [
  ['station ke bahar 6 log bhookhe hain', '302017', 'Gandhinagar station', 6, { food: 6 }],
  ['teen log thand me hain, khana aur kambal chahiye', '302017', 'Malviya Nagar, near Gaurav Tower', 3, { food: 3, blankets: 3 }],
  ['ek aunty ko tez bukhar hai, dawai chahiye', '302021', 'Vaishali Nagar', 1, { medicine: 1 }],
];
const MAX_FILES = 3;

/** Shown instead of the form when nobody is logged in. */
export function LoginGate() {
  return (
    <div className="login-gate">
      <h3>Log in to pin a need</h3>
      <p>Every request on the board comes from a verified account and carries a photo or short video,
        so coordinators can trust it and nothing is wasted on fake requests.</p>
      <div className="hero-actions">
        <Link className="btn btn-ink" to="/login">Log in</Link>
        <Link className="btn btn-line" to="/signup">Make an account</Link>
      </div>
      <p className="fine">Takes a minute: a username, your email, a password, and the code we email you.</p>
    </div>
  );
}

/** Proof picker: uploads each file straight away and shows it as a little polaroid. */
function ProofPicker({ files, setFiles }) {
  const input = useRef(null);
  const camera = useRef(null);
  const toast = useToast();
  useEffect(() => () => files.forEach((f) => URL.revokeObjectURL(f.preview)), []); // eslint-disable-line

  const add = async (list) => {
    const room = MAX_FILES - files.length;
    for (const file of Array.from(list).slice(0, room)) {
      const id = Math.random().toString(36).slice(2);
      const item = { id, name: file.name, kind: file.type.split('/')[0], preview: URL.createObjectURL(file), state: 'uploading' };
      setFiles((fs) => [...fs, item]);
      try {
        const key = await uploadProof(file);
        setFiles((fs) => fs.map((f) => (f.id === id ? { ...f, key, state: 'done' } : f)));
      } catch (err) {
        toast(err.message);
        setFiles((fs) => fs.filter((f) => f.id !== id));
      }
    }
    if (input.current) input.current.value = '';
    if (camera.current) camera.current.value = '';
  };

  return (
    <div className="proof-picker">
      <div className="proof-row">
        {files.map((f) => (
          <figure key={f.id} className={'proof-thumb ' + f.state}>
            {f.kind === 'video' ? <video src={f.preview} muted playsInline /> : <img src={f.preview} alt="" />}
            <figcaption>{f.state === 'uploading' ? 'uploading…' : f.kind === 'video' ? 'video ✓' : 'photo ✓'}</figcaption>
            <button type="button" aria-label="Remove" onClick={() => setFiles((fs) => fs.filter((x) => x.id !== f.id))}>×</button>
          </figure>
        ))}
        {files.length < MAX_FILES && (
          <div className="proof-adds">
            <label className="proof-add">
              <input ref={camera} type="file" accept="image/*,video/*" capture="environment" onChange={(e) => add(e.target.files)} />
              <span className="proof-add-icon" aria-hidden="true">◉</span>
              <b>Take a photo or video</b>
              <small>opens the camera on phones</small>
            </label>
            <label className="proof-add">
              <input ref={input} type="file" accept={PROOF_TYPES.join(',')} multiple onChange={(e) => add(e.target.files)} />
              <span className="proof-add-icon" aria-hidden="true">＋</span>
              <b>Choose from gallery</b>
              <small>photo up to 8 MB, video up to 25 MB</small>
            </label>
          </div>
        )}
      </div>
      <p className="proof-note">Show the place and what is needed (the spot, the empty ration box, the thin
        blanket). <b>Please don't show faces.</b> Only coordinators can see it, and it is deleted after 30 days.</p>
    </div>
  );
}

/** Small −/+ stepper for "how many". */
function Stepper({ value, onChange, min = 1, max = 500, label }) {
  const n = Number(value) || 0;
  return (
    <span className="stepper">
      <button type="button" aria-label={'Fewer ' + label} onClick={() => onChange(Math.max(min, n - 1))} disabled={n <= min}>−</button>
      <input type="number" inputMode="numeric" min={min} max={max} value={value} aria-label={label}
        onChange={(e) => onChange(e.target.value === '' ? '' : Math.min(max, Math.max(0, Number(e.target.value))))} />
      <button type="button" aria-label={'More ' + label} onClick={() => onChange(Math.min(max, n + 1))}>+</button>
    </span>
  );
}

export default function ReportForm({ onDone }) {
  const { me } = useSession();
  const [amounts, setAmounts] = useState({}); // {category: how many}, in the order they were ticked
  const [text, setText] = useState('');
  const [pin, setPin] = useState(me?.pin || '');
  const [area, setArea] = useState('');
  const [people, setPeople] = useState('');
  const [contact, setContact] = useState('');
  const [spot, setSpot] = useState(null); // {lat, lng} from "use my location"
  const [locating, setLocating] = useState(false);
  const [files, setFiles] = useState([]);
  const [result, setResult] = useState(null);
  const [error, setError] = useState('');
  const [busy, run] = useBusy();
  const toast = useToast();

  if (!me) return <LoginGate />;

  const picked = Object.keys(amounts);
  const pick = (list) => setAmounts(Object.fromEntries(list.map((k) => [k, amounts[k] ?? (Number(people) || 1)])));
  const setPeopleAndFollow = (n) => {
    // amounts that still equal the old head count follow the new one (3 people -> 3 meals)
    setAmounts(Object.fromEntries(picked.map((k) => [k, Number(amounts[k]) === (Number(people) || 1) && n ? n : amounts[k]])));
    setPeople(n);
  };
  const locate = () => {
    if (!navigator.geolocation) return toast('This browser cannot share location', 'bad');
    setLocating(true);
    navigator.geolocation.getCurrentPosition(
      (p) => { setSpot({ lat: p.coords.latitude.toFixed(5), lng: p.coords.longitude.toFixed(5) }); setLocating(false); },
      () => { toast('Could not get your location. Type the area instead.', 'bad'); setLocating(false); },
      { enableHighAccuracy: true, timeout: 10000 });
  };

  const submit = (e) => run(async () => {
    e.preventDefault();
    setError(''); setResult(null);
    if (!picked.length) return setError('Tick at least one thing that is needed.');
    if (picked.some((k) => !(Number(amounts[k]) >= 1))) return setError('Say how many of each thing is needed.');
    if (!(Number(people) >= 1)) return setError('Say how many people need help.');
    if (!text.trim()) return setError('Write one line about what you saw.');
    if (!files.length) return setError('Add at least one photo or short video as proof.');
    if (files.some((f) => f.state !== 'done')) return setError('Wait for the upload to finish.');
    if (!/^\d{6}$/.test(pin)) return setError('PIN code must be 6 digits.');
    if (!area.trim()) return setError('Write the area or a landmark so the volunteer can find the place.');
    if (contact && !/^[+\d][\d -]{7,18}$/.test(contact)) return setError('Phone number looks wrong.');
    try {
      const c = await api('/citizen/reports', { method: 'POST', body: {
        text, pin, area, people: Number(people), contact, ...(spot || {}),
        items: picked.map((k) => ({ category: k, quantity: Number(amounts[k]) })), proof: files.map((f) => f.key) } });
      setResult(c); setText(''); setPeople(''); setFiles([]); setAmounts({}); setArea(''); setSpot(null);
      toast('Pinned. A coordinator will check your proof.');
      onDone?.(c);
    } catch (err) { setError(err.message); }
  });

  return (
    <form className="report-form" onSubmit={submit}>
      <p className="step-label"><span>1</span> What is needed? <em>(tick one or more, up to 4)</em></p>
      <TagPicker multiple value={picked} onChange={pick} />
      <div className="need-row">
        <label className="need-amount people">
          <span>People who need help</span>
          <Stepper value={people} onChange={setPeopleAndFollow} label="people" />
        </label>
        {picked.map((k) => (
          <label key={k} className="need-amount" style={{ '--c': catOf(k).color }}>
            <span>{catOf(k).label}: how many {catOf(k).unit}?</span>
            <Stepper value={amounts[k]} onChange={(n) => setAmounts({ ...amounts, [k]: n })} label={catOf(k).unit} />
          </label>
        ))}
      </div>
      {picked.length > 1 && <p className="multi-note hand">{picked.length} things in one report: each gets its own match and delivery ✓</p>}

      <p className="step-label"><span>2</span> What did you see?</p>
      <Field label="One line is enough. Hindi, English or Hinglish. No names of the person please.">
        <textarea rows={3} maxLength={500} value={text} onChange={(e) => setText(e.target.value)}
          placeholder="e.g. station ke bahar 6 log bhookhe hain" />
      </Field>
      <div className="examples">
        <span>Try:</span>
        {EXAMPLES.map(([t, p, a, n, m]) => (
          <button type="button" key={t} className="linklike" onClick={() => { setText(t); setPin(p); setArea(a); setPeople(n); setAmounts(m); }}>“{t}”</button>
        ))}
      </div>

      <p className="step-label"><span>3</span> Proof it's real</p>
      <ProofPicker files={files} setFiles={setFiles} />

      <p className="step-label"><span>4</span> Where, and how to reach you</p>
      <div className="grid2">
        <Field label="Area or landmark"><input maxLength={80} value={area} onChange={(e) => setArea(e.target.value)} placeholder="Sindhi Camp, near bus stand" /></Field>
        <Field label="PIN code"><input inputMode="numeric" maxLength={6} value={pin} onChange={(e) => setPin(e.target.value.replace(/\D/g, ''))} placeholder="302017" /></Field>
      </div>
      <div className="grid2">
        <div className="field"><span>Exact spot (optional)</span>
          <button type="button" className={'btn btn-line locate' + (spot ? ' got' : '')} onClick={locate} disabled={locating}>
            {locating ? 'Finding you…' : spot ? '📍 Location added ✓' : '📍 Use my location'}</button>
          <small>Lets the volunteer find the place and lets you watch them come.</small></div>
        <Field label="Your phone (optional)" hint="Only the coordinator and the volunteer bringing it can see it, to call you if they can't find the spot.">
          <input inputMode="tel" maxLength={20} value={contact} onChange={(e) => setContact(e.target.value)} placeholder="98290 12345" /></Field>
      </div>
      <div className="row-end">
        <button className="btn btn-ink big" disabled={busy}>{busy ? 'Pinning…' : 'Pin it to the board'}</button>
      </div>
      {error && <p className="form-error">{error}</p>}

      {result && (
        <PinnedNote tilt={-1.2} className="receipt">
          <div className="receipt-head">
            <span>{result.parsed_by === 'bedrock' ? 'Read by Amazon Bedrock' : 'Read by keyword reader'}</span>
            <Stamp show text="Proof sent" color="#3c6e9e" />
          </div>
          <p className="receipt-meta">{peopleText(result.people)} · {result.area || 'area not given'} · {result.pin || 'no PIN'} · {result.proof_count} proof file{result.proof_count === 1 ? '' : 's'}</p>
          <ul className="receipt-items">
            {(result.items || [result]).map((it) => (
              <li key={it.case_id}>
                <span className="hand">{qtyText(it.quantity || it.people, it.need)} · {catOf(it.need).label}</span>
                <small>{it.status === 'matched' ? `${it.resource_name} has enough` : 'nobody nearby has this yet'}</small>
              </li>
            ))}
          </ul>
          <p>A coordinator checks your proof once, then sends what is available. Updates come to the 🔔 at the top.</p>
        </PinnedNote>
      )}
    </form>
  );
}
