import React, { useState } from 'react';
import { btn, card } from './CorrUI';

export type BulkAction = { key: string; label: string; color: string; ok: (c: any) => boolean; run: (c: any) => Promise<any>; confirm?: string };

const errText = (e: any) => e?.response?.data?.detail || e?.message || 'خطأ';

export const useSelection = () => {
  const [sel, setSel] = useState<Set<string>>(new Set());
  const toggle = (id: string) => setSel((s) => { const n = new Set(s); n.has(id) ? n.delete(id) : n.add(id); return n; });
  const setMany = (ids: string[], on: boolean) => setSel((s) => { const n = new Set(s); ids.forEach((i) => (on ? n.add(i) : n.delete(i))); return n; });
  return { sel, toggle, setMany, clear: () => setSel(new Set()) };
};

export const SelBox = ({ checked, onChange, testID }: { checked: boolean; onChange: (v: boolean) => void; testID: string }) => (
  <input type="checkbox" checked={checked} onClick={(e) => e.stopPropagation()} onChange={(e) => onChange(e.target.checked)} style={{ width: 16, height: 16, cursor: 'pointer' }} data-testid={testID} />
);

export const BulkBar = ({ items, actions, onClear, onDone, prefix }: { items: any[]; actions: BulkAction[]; onClear: () => void; onDone: () => void; prefix: string }) => {
  const [busy, setBusy] = useState(''); const [msg, setMsg] = useState<{ t: string; fails: string[] } | null>(null);
  if (!items.length && !msg) return null;
  const go = async (a: BulkAction) => {
    const good = items.filter(a.ok);
    if (!good.length) { setMsg({ t: `لا يوجد بين المحدد عقد يقبل «${a.label}»`, fails: [] }); return; }
    if (!window.confirm(`${a.confirm || a.label}؟\nسيُنفّذ على ${good.length} عقد${items.length - good.length ? ` ويُتجاوز ${items.length - good.length} لا تقبل هذا الإجراء` : ''}.`)) return;
    setBusy(a.key); let done = 0; const fails: string[] = [];
    for (const c of good) { try { await a.run(c); done++; } catch (e) { fails.push(`${c.ref_no}: ${errText(e)}`); } }
    setBusy(''); setMsg({ t: `«${a.label}»: نُفّذ على ${done}${items.length - good.length ? ` · تُجووز ${items.length - good.length} (حالتها لا تسمح)` : ''}${fails.length ? ` · تعذّر ${fails.length}` : ''}`, fails });
    onClear(); onDone();
  };
  return (
    <div style={{ ...card, background: '#f0f9ff', borderColor: '#bae6fd', display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center', marginBottom: 10 }} data-testid={`${prefix}-bulk-bar`}>
      {!!items.length && <><b data-testid={`${prefix}-bulk-count`}>محدد: {items.length}</b>
        {actions.map((a) => { const n = items.filter(a.ok).length; return (
          <button key={a.key} disabled={!!busy || !n} onClick={() => go(a)} style={btn(a.color, { opacity: !n ? 0.4 : 1, padding: '5px 10px', fontSize: 12.5 })} data-testid={`${prefix}-bulk-${a.key}`}>{busy === a.key ? 'جارٍ التنفيذ…' : `${a.label} (${n})`}</button>); })}
        <button onClick={onClear} disabled={!!busy} style={btn('#f1f5f9', { color: '#0f2440', padding: '5px 10px', fontSize: 12.5 })} data-testid={`${prefix}-bulk-clear`}>إلغاء التحديد</button></>}
      {msg && <div style={{ flexBasis: '100%', fontSize: 12.5, fontWeight: 700 }} data-testid={`${prefix}-bulk-result`}>{msg.t}{msg.fails.map((f) => <div key={f} style={{ color: '#b91c1c', fontWeight: 400 }}>{f}</div>)}
        <button onClick={() => setMsg(null)} style={{ border: 0, background: 'none', color: '#64748b', cursor: 'pointer', fontSize: 12, marginInlineStart: 10 }} data-testid={`${prefix}-bulk-result-close`}>إخفاء</button></div>}
    </div>
  );
};
