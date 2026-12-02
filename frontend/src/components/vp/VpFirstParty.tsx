import React, { useEffect, useState } from 'react';
import api from '../../services/api';
import { btn, card, lbl } from '../corr/CorrUI';
import { errOf, vp } from './vpUi';

const KINDS: [string, string, string][] = [['signature', 'signatory_signature_id', 'توقيع المسؤول'], ['stamp', 'college_stamp_id', 'ختم الكلية']];

const Slot = ({ kind, id, label, onChanged }: { kind: string; id: string; label: string; onChanged: () => void }) => {
  const [src, setSrc] = useState(''); const [err, setErr] = useState('');
  useEffect(() => {
    setSrc('');
    if (id) api.get(vp(`/assets/${id}`), { responseType: 'blob' }).then((r) => setSrc(URL.createObjectURL(r.data))).catch(() => setSrc(''));
  }, [id]);
  const send = async (image: string) => {
    setErr('');
    try { await api.post(vp(`/settings/first-party/${kind}`), { image }); onChanged(); } catch (e) { setErr(errOf(e)); }
  };
  const pick = (f?: File) => {
    if (!f) return;
    if (f.type !== 'image/png') { setErr('PNG بخلفية شفافة فقط'); return; }
    if (f.size > 500_000) { setErr('الحد 500KB'); return; }
    const rd = new FileReader(); rd.onload = () => send(String(rd.result)); rd.readAsDataURL(f);
  };
  return (
    <div style={{ flex: '1 1 240px', border: '1px dashed #cbd5e1', borderRadius: 12, padding: 12, textAlign: 'center' }} data-testid={`vp-fp-${kind}`}>
      <div style={{ ...lbl, marginBottom: 8 }}>{label}</div>
      <div style={{ height: 90, display: 'flex', alignItems: 'center', justifyContent: 'center', background: 'repeating-conic-gradient(#f1f5f9 0% 25%, #fff 0% 50%) 50% / 16px 16px', borderRadius: 8 }}>
        {src ? <img src={src} alt={label} style={{ maxHeight: 84, maxWidth: '100%' }} data-testid={`vp-fp-${kind}-img`} /> : <span style={{ color: '#94a3b8', fontSize: 12 }}>لم يُرفع</span>}
      </div>
      <div style={{ display: 'flex', gap: 6, justifyContent: 'center', marginTop: 8 }}>
        <label style={{ ...btn('#1565c0'), cursor: 'pointer' }} data-testid={`vp-fp-${kind}-upload`}>
          {id ? 'استبدال' : 'رفع PNG'}<input type="file" accept="image/png" style={{ display: 'none' }} onChange={(e) => pick(e.target.files?.[0])} />
        </label>
        {!!id && <button style={btn('#fee2e2', { color: '#b91c1c' })} onClick={() => window.confirm(`حذف ${label}؟`) && send('')} data-testid={`vp-fp-${kind}-remove`}>حذف</button>}
      </div>
      {!!err && <div style={{ color: '#b91c1c', fontSize: 12, marginTop: 6 }} data-testid={`vp-fp-${kind}-error`}>{err}</div>}
    </div>
  );
};

/** توقيع الطرف الأول وختم الكلية — يُلتقطان في العقد لحظة إرساله للمدرس */
export const VpFirstParty = ({ settings, onChanged }: { settings: any; onChanged: () => void }) => (
  <div style={card} data-testid="vp-first-party">
    <div style={{ fontWeight: 800, color: '#1a2540', marginBottom: 4 }}>توقيع الطرف الأول وختم الكلية</div>
    <div style={{ fontSize: 12, color: '#64748b', marginBottom: 10 }}>
      يُطبعان في PDF العقد من لحظة إرساله للمدرس (مع اسم «ممثل الطرف الأول» وصفته أعلاه وتاريخ الإرسال)، وفي ذيل كشف الحساب والسندات. لا يمكن إرسال عقد قبل رفعهما. تغييرهما لاحقاً لا يغيّر العقود المرسلة سابقاً.
    </div>
    <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap' }}>
      {KINDS.map(([k, key, label]) => <Slot key={k} kind={k} id={settings?.[key] || ''} label={label} onChanged={onChanged} />)}
    </div>
  </div>
);
