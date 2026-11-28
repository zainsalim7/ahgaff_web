import React from 'react';
import { btn, inp, lbl } from '../../corr/CorrUI';
import { HcText } from './hcUi';

const area: any = { ...inp, minHeight: 80, fontFamily: 'inherit', resize: 'vertical' };
const small = (bg: string, color: string) => btn(bg, { color, padding: '4px 9px' });

export const HcVars = ({ vars }: { vars: Record<string, string> }) => (
  <div style={{ fontSize: 11.5, color: '#475569', background: '#f8fafc', padding: 8, borderRadius: 8, lineHeight: 1.9, marginBottom: 8 }} data-testid="hc-vars">
    متغيرات تُستبدل تلقائياً من بيانات العقد: {Object.entries(vars).map(([k, l]) => <code key={k} style={{ marginInlineEnd: 8 }}>{`{${k}}`} {l}</code>)}
    <div>بيانات الطرفين (الجهة والموظف) تُطبع تلقائياً بعد المقدمة.</div>
  </div>
);

export const HcTextEditor = ({ value: t, onChange, vars }: { value: HcText; onChange: (v: HcText) => void; vars: Record<string, string> }) => {
  const up = (p: Partial<HcText>) => onChange({ ...t, ...p });
  const setCl = (i: number, k: 'title' | 'body', v: string) => up({ clauses: t.clauses.map((c, j) => (j === i ? { ...c, [k]: v } : c)) });
  const move = (i: number, d: number) => { const a = [...t.clauses]; const j = i + d; if (j < 0 || j >= a.length) return; [a[i], a[j]] = [a[j], a[i]]; up({ clauses: a }); };
  const sigs = t.signatures || [];
  return (
    <div data-testid="hc-text-editor">
      <HcVars vars={vars} />
      <span style={lbl}>عنوان العقد</span><input style={inp} value={t.title} onChange={(e) => up({ title: e.target.value })} data-testid="hc-text-title" />
      <span style={{ ...lbl, marginTop: 6 }}>المقدمة</span><input style={inp} value={t.intro} onChange={(e) => up({ intro: e.target.value })} data-testid="hc-text-intro" />
      {t.clauses.map((c, i) => (
        <div key={i} style={{ border: '1px solid #e2e8f0', borderRadius: 8, padding: 8, marginTop: 8 }} data-testid={`hc-clause-${i}`}>
          <div style={{ display: 'flex', gap: 6 }}>
            <input style={{ ...inp, flex: 1, fontWeight: 700 }} placeholder="عنوان المادة (اختياري)" value={c.title} onChange={(e) => setCl(i, 'title', e.target.value)} data-testid={`hc-clause-title-${i}`} />
            <button onClick={() => move(i, -1)} style={small('#f1f5f9', '#0f2440')} data-testid={`hc-clause-up-${i}`}>▲</button>
            <button onClick={() => move(i, 1)} style={small('#f1f5f9', '#0f2440')} data-testid={`hc-clause-down-${i}`}>▼</button>
            <button onClick={() => up({ clauses: t.clauses.filter((_, j) => j !== i) })} style={small('#fee2e2', '#b91c1c')} data-testid={`hc-clause-del-${i}`}>✕</button>
          </div>
          <textarea style={{ ...area, marginTop: 6 }} value={c.body} onChange={(e) => setCl(i, 'body', e.target.value)} data-testid={`hc-clause-body-${i}`} />
        </div>))}
      <button onClick={() => up({ clauses: [...t.clauses, { title: `المادة (${t.clauses.filter((c) => c.title.includes('المادة')).length + 1}): `, body: '' }] })} style={btn('#f1f5f9', { color: '#0f2440', marginTop: 8 })} data-testid="hc-clause-add">+ مادة</button>
      <span style={{ ...lbl, marginTop: 8 }}>الخاتمة (اختياري)</span><input style={inp} value={t.closing} onChange={(e) => up({ closing: e.target.value })} data-testid="hc-text-closing" />
      <span style={{ ...lbl, marginTop: 8 }}>خانات التوقيع (عمودان، الأولى على اليمين — كل سطر في الخانة يُطبع سطراً)</span>
      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
        {sigs.map((x, i) => (
          <div key={i} style={{ flex: 1, minWidth: 240, display: 'flex', gap: 4 }}>
            <textarea style={{ ...area, flex: 1 }} value={x} onChange={(e) => up({ signatures: sigs.map((y, j) => (j === i ? e.target.value : y)) })} data-testid={`hc-sig-${i}`} />
            <button onClick={() => up({ signatures: sigs.filter((_, j) => j !== i) })} style={small('#fee2e2', '#b91c1c')} data-testid={`hc-sig-del-${i}`}>✕</button>
          </div>))}
      </div>
      <button onClick={() => up({ signatures: [...sigs, 'الاسم: ......................\nالتوقيع: ......................'] })} style={btn('#f1f5f9', { color: '#0f2440', marginTop: 8 })} data-testid="hc-sig-add">+ خانة توقيع</button>
    </div>
  );
};
