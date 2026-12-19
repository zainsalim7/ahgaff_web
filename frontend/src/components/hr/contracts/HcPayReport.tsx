import React, { useEffect, useState } from 'react';
import api from '../../../services/api';
import { downloadBlob } from '../../../utils/exportName';
import { Badge, Empty, btn, card, inp, td, th } from '../../corr/CorrUI';
import { errOf, hc, money } from './hcUi';

const ST_COLOR: Record<string, string> = { paid: '#16a34a', partial: '#d97706', unpaid: '#b91c1c' };
const COLS = [['entitled', 'إجمالي المستحق', '#0f2440'], ['received', 'المستلم', '#16a34a'], ['pending', 'بانتظار التأكيد', '#d97706'], ['remaining', 'المتبقي', '#b91c1c']] as const;

/** المستلم والمدفوع لكل العقود المعمَّدة وفتراتها */
export const HcPayReport = () => {
  const [d, setD] = useState<any>(null); const [err, setErr] = useState(''); const [q, setQ] = useState(''); const [open, setOpen] = useState('');
  useEffect(() => { api.get(hc('/payments-report')).then((r) => setD(r.data)).catch((e) => setErr(errOf(e))); }, []);
  const xlsx = async () => { try { const r = await api.get(hc('/payments-report'), { params: { fmt: 'xlsx' }, responseType: 'blob' }); downloadBlob(r.data, 'المستلم-والمدفوع-عقود-الموظفين.xlsx', 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'); } catch { window.alert('تعذر التصدير'); } };
  if (err) return <div style={{ color: '#b91c1c' }} data-testid="hc-pay-error">{err}</div>;
  if (!d) return <Empty text="جارٍ التحميل…" />;
  const items = d.items.filter((r: any) => !q.trim() || `${r.employee_name} ${r.ref_no} ${r.employee_no}`.includes(q.trim()));
  return (
    <div data-testid="hc-pay-report">
      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginBottom: 12 }}>
        {COLS.map(([k, l, col]) => <div key={k} style={{ ...card, flex: 1, minWidth: 140, marginBottom: 0, textAlign: 'center' }} data-testid={`hc-pay-total-${k}`}><div style={{ fontSize: 11.5, color: '#64748b' }}>{l}</div><div style={{ fontSize: 20, fontWeight: 900, color: col }}>{money(d.totals[k])}</div></div>)}
      </div>
      <div style={card}>
        <div style={{ display: 'flex', gap: 8, marginBottom: 10 }}>
          <input style={{ ...inp, width: 280 }} placeholder="بحث بالموظف / رقم العقد" value={q} onChange={(e) => setQ(e.target.value)} data-testid="hc-pay-search" />
          <span style={{ flex: 1 }} />
          <button onClick={xlsx} style={btn('#0f766e')} data-testid="hc-pay-xlsx">تصدير Excel</button>
        </div>
        {items.length === 0 ? <Empty text="لا توجد عقود معمَّدة" /> : (
          <div style={{ overflowX: 'auto' }}><table style={{ width: '100%', borderCollapse: 'collapse' }}>
            <thead><tr>{['رقم العقد', 'الموظف', 'نوع التعاقد', 'إجمالي المستحق', 'المستلم', 'بانتظار التأكيد', 'المتبقي', 'الفترات'].map((h) => <th key={h} style={th}>{h}</th>)}</tr></thead>
            <tbody>{items.map((r: any) => { const late = r.periods.filter((p: any) => p.status !== 'paid').length; return (
              <React.Fragment key={r.id}>
                <tr onClick={() => setOpen(open === r.id ? '' : r.id)} style={{ cursor: 'pointer' }} data-testid={`hc-pay-row-${r.id}`}>
                  <td style={{ ...td, fontWeight: 800 }}>{r.ref_no}</td><td style={td}>{r.employee_name}<div style={{ fontSize: 10.5, color: '#64748b' }}>{r.employee_no}</div></td><td style={td}>{r.pay_type_ar}</td>
                  <td style={td}>{money(r.entitled)}</td><td style={{ ...td, color: '#16a34a', fontWeight: 800 }}>{money(r.received)} <span style={{ fontSize: 10.5 }}>({r.percent}%)</span></td>
                  <td style={{ ...td, color: '#d97706' }}>{money(r.pending)}</td><td style={{ ...td, fontWeight: 800 }}>{money(r.remaining)}</td>
                  <td style={td}>{r.periods.length ? (late ? <Badge text={`${late} غير مسدَّدة`} color="#b91c1c" /> : <Badge text="كلها مسدَّدة" color="#16a34a" />) : '—'} {open === r.id ? '▲' : '▼'}</td>
                </tr>
                {open === r.id && <tr><td colSpan={8} style={{ ...td, background: '#f8fafc' }} data-testid={`hc-pay-periods-${r.id}`}>
                  {r.periods.length === 0 && !r.unassigned ? 'لا فترات مسجَّلة' : <table style={{ width: '100%', borderCollapse: 'collapse' }}>
                    <thead><tr>{['الفترة', 'المستحق', 'المستلم', 'بانتظار التأكيد', 'المتبقي', 'الحالة'].map((h) => <th key={h} style={th}>{h}</th>)}</tr></thead>
                    <tbody>{r.periods.map((p: any) => <tr key={p.key}><td style={td}>{p.label}</td><td style={td}>{money(p.due)}</td><td style={td}>{money(p.paid)}</td><td style={td}>{money(p.pending)}</td><td style={td}>{money(p.remaining)}</td><td style={td}><Badge text={p.status_ar} color={ST_COLOR[p.status]} /></td></tr>)}
                      {r.unassigned > 0 && <tr><td style={td}>دفعات غير محددة الفترة</td><td style={td}>—</td><td style={td}>{money(r.unassigned)}</td><td style={td}>—</td><td style={td}>—</td><td style={td}>—</td></tr>}</tbody>
                  </table>}
                </td></tr>}
              </React.Fragment>); })}</tbody>
          </table></div>)}
      </div>
    </div>
  );
};
