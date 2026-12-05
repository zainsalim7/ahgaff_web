import React, { useEffect, useMemo, useState } from 'react';
import api from '../../services/api';
import { Badge, Empty, btn, card, inp, td, th } from '../corr/CorrUI';
import { C_COLOR, errOf, money, pdf, vp } from './vpUi';

const COLS: [string, string][] = [['total', 'قيمة العقد'], ['accrued', 'المستحق'], ['paid', 'المستلم'], ['pending', 'معلّق'], ['balance', 'المتبقي']];

/** 💰 كشف حساب مبالغ العقود (للمدير والمالية فقط) */
export const VpStatement = () => {
  const [items, setItems] = useState<any[]>([]); const [q, setQ] = useState(''); const [st, setSt] = useState('live'); const [err, setErr] = useState('');
  useEffect(() => { api.get(vp('/contracts')).then((r) => setItems(r.data.items)).catch((e) => setErr(errOf(e))); }, []);
  const rows = useMemo(() => items.filter((c) => (st === 'live' ? ['issued', 'completed'].includes(c.status) : !st || c.status === st)
    && (!q || `${c.teacher_name} ${c.course_name} ${c.ref_no}`.includes(q.trim()))), [items, q, st]);
  const sum = (k: string) => rows.reduce((a, c) => a + (+c.progress?.[k] || 0), 0);
  const csv = () => {
    const lines = [['رقم العقد', 'المدرس', 'المقرر', 'الحالة', ...COLS.map((x) => x[1])], ...rows.map((c) => [c.ref_no, c.teacher_name, c.course_name, c.status_ar, ...COLS.map(([k]) => c.progress?.[k] || 0)]), ['الإجمالي', '', '', '', ...COLS.map(([k]) => sum(k))]];
    const blob = new Blob(['\ufeff' + lines.map((l) => l.map((x) => `"${String(x).replace(/"/g, '""')}"`).join(',')).join('\n')], { type: 'text/csv;charset=utf-8' });
    const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = `كشف حساب عقود الإنتاج المرئي ${new Date().toISOString().slice(0, 10)}.csv`; a.click();
  };
  return (
    <div style={card} data-testid="vp-statement-tab">
      <div style={{ display: 'flex', gap: 8, marginBottom: 10, flexWrap: 'wrap', alignItems: 'center' }}>
        <b>💰 كشف حساب العقود</b>
        <input style={{ ...inp, width: 240 }} placeholder="بحث بالمعلم / المقرر / رقم العقد" value={q} onChange={(e) => setQ(e.target.value)} data-testid="vp-st-search" />
        <select style={{ ...inp, width: 170 }} value={st} onChange={(e) => setSt(e.target.value)} data-testid="vp-st-status">
          <option value="live">السارية والمنتهية</option><option value="issued">معمّد / ساري</option><option value="completed">منتهٍ</option><option value="">كل العقود</option></select>
        <span style={{ flex: 1 }} />
        <button onClick={csv} style={btn('#0f2440')} data-testid="vp-st-csv">⬇ تصدير Excel (CSV)</button>
      </div>
      {!!err && <div style={{ color: '#b91c1c' }} data-testid="vp-st-error">{err}</div>}
      {rows.length === 0 ? <Empty text="لا توجد عقود" /> : <div style={{ overflowX: 'auto' }}><table style={{ width: '100%', borderCollapse: 'collapse' }}>
        <thead><tr>{['رقم العقد', 'المدرس', 'المقرر', 'الحالة', ...COLS.map((x) => x[1]), ''].map((h) => <th key={h} style={th}>{h}</th>)}</tr></thead>
        <tbody>
          {rows.map((c) => <tr key={c.id} data-testid={`vp-st-row-${c.id}`}>
            <td style={{ ...td, fontWeight: 800 }}>{c.ref_no}</td><td style={td}>{c.teacher_name}</td><td style={td}>{c.course_name}</td>
            <td style={td}><Badge text={c.status_ar} color={C_COLOR[c.status]} /></td>
            {COLS.map(([k]) => <td key={k} style={{ ...td, fontWeight: k === 'balance' ? 800 : 400, color: k === 'balance' && c.progress?.[k] > 0 ? '#b45309' : undefined }}>{money(c.progress?.[k] || 0)}</td>)}
            <td style={td}><button onClick={() => pdf(`/contracts/${c.id}/statement`, `كشف حساب ${c.ref_no} ${c.teacher_name}.pdf`).catch((e) => setErr(errOf(e)))} style={btn('#f1f5f9', { color: '#0f2440', padding: '4px 10px' })} data-testid={`vp-st-pdf-${c.id}`}>📄 الكشف</button></td>
          </tr>)}
          <tr style={{ background: '#f8fafc' }} data-testid="vp-st-total"><td style={{ ...td, fontWeight: 900 }} colSpan={4}>الإجمالي ({rows.length} عقد)</td>
            {COLS.map(([k]) => <td key={k} style={{ ...td, fontWeight: 900 }}>{money(sum(k))}</td>)}<td style={td} /></tr>
        </tbody></table></div>}
    </div>
  );
};
