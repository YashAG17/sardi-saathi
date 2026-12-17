import { useState } from 'react';
import { api } from '../lib/api';
import { catOf, qtyText } from '../lib/categories';
import { useToast } from '../lib/toast';
import { PinnedNote, Stamp, TagPicker } from './Craft';
import { Field, useBusy } from './UI';

const EXAMPLES = [
  ['station ke bahar 6 log bhookhe hain', '302017', 'food'],
  ['teen log hain, kambal chahiye, Malviya Nagar', '302017', 'blankets'],
  ['ek aunty ko tez bukhar hai, dawai chahiye', '302021', 'medicine'],
];

/** Used anonymously on the home page and signed-in in the citizen portal. */
export default function ReportForm({ signedIn = false, onDone }) {
  const [category, setCategory] = useState('');
  const [text, setText] = useState('');
  const [pin, setPin] = useState('');
  const [people, setPeople] = useState('');
  const [result, setResult] = useState(null);
  const [error, setError] = useState('');
  const [busy, run] = useBusy();
  const toast = useToast();

  const submit = (e) => run(async () => {
    e.preventDefault();
    setError(''); setResult(null);
    if (!text.trim()) return setError('Write one line about what you saw.');
    if (pin && !/^\d{6}$/.test(pin)) return setError('PIN code must be 6 digits.');
    try {
      const c = await api(signedIn ? '/citizen/reports' : '/public/reports',
        { method: 'POST', body: { text, pin, category, people }, auth: signedIn });
      setResult(c); setText(''); setPeople('');
      toast(c.status === 'matched' ? 'Matched with ' + c.resource_name : 'Report pinned to the board');
      onDone?.(c);
    } catch (err) { setError(err.message); }
  });

  return (
    <form className="report-form" onSubmit={submit}>
      <p className="step-label"><span>1</span> What is needed? <em>(or leave it, we'll read it from your words)</em></p>
      <TagPicker value={category} onChange={setCategory} />

      <p className="step-label"><span>2</span> What did you see?</p>
      <Field label="One line is enough. Hindi, English or Hinglish. No names or phone numbers of the person please.">
        <textarea rows={3} maxLength={500} value={text} onChange={(e) => setText(e.target.value)}
          placeholder="e.g. station ke bahar 6 log bhookhe hain" />
      </Field>
      <div className="examples">
        <span>Try:</span>
        {EXAMPLES.map(([t, p, c]) => (
          <button type="button" key={t} className="linklike" onClick={() => { setText(t); setPin(p); setCategory(c); }}>“{t}”</button>
        ))}
      </div>

      <p className="step-label"><span>3</span> Where?</p>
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
            <Stamp show text={result.status === 'matched' ? 'Matched' : 'Received'} color={result.status === 'matched' ? '#2f6b4f' : '#3c6e9e'} />
          </div>
          <p className="hand">{qtyText(result.quantity || result.people, result.need)} · {catOf(result.need).label}</p>
          <p className="receipt-meta">{result.area || 'area not given'} · {result.pin || 'no PIN'}</p>
          <p>{result.status === 'matched'
            ? `${result.resource_name} has enough. A coordinator will confirm it now.`
            : 'Nobody nearby has this right now. Coordinators can see it on the board.'}</p>
        </PinnedNote>
      )}
    </form>
  );
}
