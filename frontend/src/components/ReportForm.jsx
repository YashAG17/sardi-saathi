import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { PROOF_TYPES, api, uploadProof } from '../lib/api';
import { catOf, qtyText } from '../lib/categories';
import { useSession } from '../lib/session';
import { useToast } from '../lib/toast';
import { PinnedNote, Stamp, TagPicker } from './Craft';
import { Field, useBusy } from './UI';

const EXAMPLES = [
  ['station ke bahar 6 log bhookhe hain', '302017', ['food']],
  ['teen log thand me hain, khana aur kambal chahiye', '302017', ['food', 'blankets']],
  ['ek aunty ko tez bukhar hai, dawai chahiye', '302021', ['medicine']],
];
const MAX_FILES = 3;

/** Shown instead of the form when nobody is logged in. */
export function LoginGate() {
  return (
    <div className="login-gate">
      <Stamp show text="Members only" color="#b4442f" />
      <h3>Log in to pin a need</h3>
      <p>Every request on the board comes from a verified account and carries a photo or short video,
        so coordinators can trust it and nothing is wasted on fake requests.</p>
      <div className="hero-actions">
        <Link className="btn btn-ink" to="/login">Log in</Link>
        <Link className="btn btn-line" to="/signup">Make an account</Link>
      </div>
      <p className="fine">Takes a minute: email, password, and the code we email you.</p>
    </div>
  );
}

/** Proof picker: uploads each file straight away and shows it as a little polaroid. */
function ProofPicker({ files, setFiles }) {
  const input = useRef(null);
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
          <label className="proof-add">
            <input ref={input} type="file" accept={PROOF_TYPES.join(',')} capture="environment" multiple
              onChange={(e) => add(e.target.files)} />
            <span className="proof-add-icon" aria-hidden="true">＋</span>
            <b>Add photo or video</b>
            <small>photo up to 8 MB, video up to 25 MB</small>
          </label>
        )}
      </div>
      <p className="proof-note">Show the place and what is needed (the spot, the empty ration box, the thin
        blanket). <b>Please don't show faces.</b> Only coordinators can see it, and it is deleted after 30 days.</p>
    </div>
  );
}

export default function ReportForm({ onDone }) {
  const { me } = useSession();
  const [categories, setCategories] = useState([]);
  const [text, setText] = useState('');
  const [pin, setPin] = useState('');
  const [people, setPeople] = useState('');
  const [files, setFiles] = useState([]);
  const [result, setResult] = useState(null);
  const [error, setError] = useState('');
  const [busy, run] = useBusy();
  const toast = useToast();

  if (!me) return <LoginGate />;

  const submit = (e) => run(async () => {
    e.preventDefault();
    setError(''); setResult(null);
    if (!text.trim()) return setError('Write one line about what you saw.');
    if (!files.length) return setError('Add at least one photo or short video as proof.');
    if (files.some((f) => f.state !== 'done')) return setError('Wait for the upload to finish.');
    if (pin && !/^\d{6}$/.test(pin)) return setError('PIN code must be 6 digits.');
    try {
      const c = await api('/citizen/reports', { method: 'POST', body: { text, pin, categories, people, proof: files.map((f) => f.key) } });
      setResult(c); setText(''); setPeople(''); setFiles([]); setCategories([]);
      toast('Pinned. A coordinator will check your proof.');
      onDone?.(c);
    } catch (err) { setError(err.message); }
  });

  return (
    <form className="report-form" onSubmit={submit}>
      <p className="step-label"><span>1</span> What is needed? <em>(tick one or more, up to 4, or leave it and we'll read it from your words)</em></p>
      <TagPicker multiple value={categories} onChange={setCategories} />
      {categories.length > 1 && <p className="multi-note hand">{categories.length} things in one report: each gets its own match and delivery ✓</p>}

      <p className="step-label"><span>2</span> What did you see?</p>
      <Field label="One line is enough. Hindi, English or Hinglish. No names or phone numbers of the person please.">
        <textarea rows={3} maxLength={500} value={text} onChange={(e) => setText(e.target.value)}
          placeholder="e.g. station ke bahar 6 log bhookhe hain" />
      </Field>
      <div className="examples">
        <span>Try:</span>
        {EXAMPLES.map(([t, p, c]) => (
          <button type="button" key={t} className="linklike" onClick={() => { setText(t); setPin(p); setCategories(c); }}>“{t}”</button>
        ))}
      </div>

      <p className="step-label"><span>3</span> Proof it's real</p>
      <ProofPicker files={files} setFiles={setFiles} />

      <p className="step-label"><span>4</span> Where?</p>
      <div className="row-end">
        <Field label="PIN code"><input inputMode="numeric" maxLength={6} value={pin} onChange={(e) => setPin(e.target.value.replace(/\D/g, ''))} placeholder="302017" /></Field>
        <Field label="How many people? (optional)"><input type="number" min="1" max="500" value={people} onChange={(e) => setPeople(e.target.value)} placeholder="—" /></Field>
        <button className="btn btn-ink big" disabled={busy}>{busy ? 'Pinning…' : 'Pin it to the board'}</button>
      </div>
      {error && <p className="form-error">{error}</p>}

      {result && (
        <PinnedNote tilt={-1.2} className="receipt">
          <div className="receipt-head">
            <span>{result.parsed_by === 'bedrock' ? 'Read by Amazon Bedrock' : 'Read by keyword reader'}</span>
            <Stamp show text="Proof sent" color="#3c6e9e" />
          </div>
          <p className="receipt-meta">{result.area || 'area not given'} · {result.pin || 'no PIN'} · {result.proof_count} proof file{result.proof_count === 1 ? '' : 's'}</p>
          <ul className="receipt-items">
            {(result.items || [result]).map((it) => (
              <li key={it.case_id}>
                <span className="hand">{qtyText(it.quantity || it.people, it.need)} · {catOf(it.need).label}</span>
                <small>{it.status === 'matched' ? `${it.resource_name} has enough` : 'nobody nearby has this yet'}</small>
              </li>
            ))}
          </ul>
          <p>A coordinator checks your proof once, then sends what is available.</p>
        </PinnedNote>
      )}
    </form>
  );
}
