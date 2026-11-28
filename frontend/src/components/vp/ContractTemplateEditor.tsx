import React, { useEffect, useState } from 'react';
import api from '../../services/api';
import { btn, card, inp, lbl } from '../corr/CorrUI';
import { pdf, vp } from './vpUi';

type Tpl = { title: string; intro: string; clauses: { title: string; body: string }[]; closing: string; signatures: string[] };
const area: any = { ...inp, minHeight: 70, fontFamily: 'inherit', resize: 'vertical' };
const small = (bg: string, color: string) => btn(bg, { color, padding: '4px 9px' });

export const ContractTemplateEditor = ({ value, onChange }: { value: Tpl | null; onChange: (v: Tpl | null) => void }) => {
  const [info, setInfo] = useState<{ default: Tpl; vars: Record<string, string> } | null>(null);
  const [open, setOpen] = useState(false);
  useEffect(() => { api.get(vp('/settings/contract-template')).then((r) => setInfo(r.data)).catch(() => {}); }, []);
  if (!info) return null;
  const t: Tpl = value || info.default;
  const up = (p: Partial<Tpl>) => onChange({ ...t, ...p });
  const setCl = (i: number, k: 'title' | 'body', v: string) => up({ clauses: t.clauses.map((c, j) => (j === i ? { ...c, [k]: v } : c)) });
  const move = (i: number, d: number) => { const a = [...t.clauses]; const j = i + d; if (j < 0 || j >= a.length) return; [a[i], a[j]] = [a[j], a[i]]; up({ clauses: a }); };
  return (
    <div style={card} data-testid="vp-tpl">
      <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
        <strong>نص العقد وخانات التوقيع</strong>
        <span style={{ fontSize: 11.5, color: '#64748b' }}>{value ? 'نص مخصص' : 'النص الافتراضي'}</span>
        <div style={{ flex: 1 }} />
        <button onClick={() => setOpen(!open)} style={small('#f1f5f9', '#0f2440')} data-testid="vp-tpl-toggle">{open ? 'إخفاء' : 'تعديل النص'}</button>
        <button onClick={() => pdf('/settings/contract-preview', 'معاينة-العقد.pdf')} style={small('#e0f2fe', '#075985')} data-testid="vp-tpl-preview">معاينة PDF (النص المحفوظ)</button>
        {value && <button onClick={() => onChange(null)} style={small('#fee2e2', '#b91c1c')} data-testid="vp-tpl-reset">استعادة الافتراضي</button>}
      </div>
      {open && <div style={{ marginTop: 10 }}>
        <div style={{ fontSize: 11.5, color: '#475569', background: '#f8fafc', padding: 8, borderRadius: 8, lineHeight: 1.9 }} data-testid="vp-tpl-vars">
          متغيرات تُستبدل تلقائياً من بيانات العقد: {Object.entries(info.vars).map(([k, l]) => <code key={k} style={{ marginInlineEnd: 8 }} title={l}>{`{${k}}`} {l}</code>)}
          <div>بيانات الطرفين تُطبع تلقائياً بعد المقدمة.</div>
        </div>
        <span style={lbl}>عنوان العقد</span><input style={inp} value={t.title} onChange={(e) => up({ title: e.target.value })} data-testid="vp-tpl-title" />
        <span style={lbl}>المقدمة</span><input style={inp} value={t.intro} onChange={(e) => up({ intro: e.target.value })} data-testid="vp-tpl-intro" />
        {t.clauses.map((c, i) => (
          <div key={i} style={{ border: '1px solid #e2e8f0', borderRadius: 8, padding: 8, marginTop: 8 }} data-testid={`vp-tpl-clause-${i}`}>
            <div style={{ display: 'flex', gap: 6 }}>
              <input style={{ ...inp, flex: 1, fontWeight: 700 }} placeholder="عنوان المادة" value={c.title} onChange={(e) => setCl(i, 'title', e.target.value)} data-testid={`vp-tpl-clause-title-${i}`} />
              <button onClick={() => move(i, -1)} style={small('#f1f5f9', '#0f2440')} data-testid={`vp-tpl-clause-up-${i}`}>▲</button>
              <button onClick={() => move(i, 1)} style={small('#f1f5f9', '#0f2440')} data-testid={`vp-tpl-clause-down-${i}`}>▼</button>
              <button onClick={() => up({ clauses: t.clauses.filter((_, j) => j !== i) })} style={small('#fee2e2', '#b91c1c')} data-testid={`vp-tpl-clause-del-${i}`}>✕</button>
            </div>
            <textarea style={{ ...area, marginTop: 6 }} value={c.body} onChange={(e) => setCl(i, 'body', e.target.value)} data-testid={`vp-tpl-clause-body-${i}`} />
          </div>))}
        <button onClick={() => up({ clauses: [...t.clauses, { title: `مادة (${t.clauses.length}): `, body: '' }] })} style={btn('#f1f5f9', { color: '#0f2440', marginTop: 8 })} data-testid="vp-tpl-clause-add">+ مادة</button>
        <span style={lbl}>الخاتمة</span><input style={inp} value={t.closing} onChange={(e) => up({ closing: e.target.value })} data-testid="vp-tpl-closing" />
        <span style={lbl}>خانات التوقيع (تُطبع في عمودين، الأول على اليمين)</span>
        {t.signatures.map((x, i) => (
          <div key={i} style={{ display: 'flex', gap: 6, marginTop: 4 }}>
            <input style={{ ...inp, flex: 1 }} value={x} onChange={(e) => up({ signatures: t.signatures.map((y, j) => (j === i ? e.target.value : y)) })} data-testid={`vp-tpl-sig-${i}`} />
            <button onClick={() => up({ signatures: t.signatures.filter((_, j) => j !== i) })} style={small('#fee2e2', '#b91c1c')} data-testid={`vp-tpl-sig-del-${i}`}>✕</button>
          </div>))}
        <button onClick={() => up({ signatures: [...t.signatures, 'التوقيع: ......................'] })} style={btn('#f1f5f9', { color: '#0f2440', marginTop: 8 })} data-testid="vp-tpl-sig-add">+ خانة توقيع</button>
      </div>}
    </div>
  );
};
