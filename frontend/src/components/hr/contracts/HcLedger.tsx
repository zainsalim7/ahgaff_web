import React, { useEffect, useState } from 'react';
import api from '../../../services/api';
import { Badge, btn, card, inp, lbl, td, th } from '../../corr/CorrUI';
import { PAY_AR, PAY_COLOR, errOf, hc, hcPdf, money, today } from './hcUi';

const ST_COLOR: Record<string, string> = { paid: '#16a34a', partial: '#d97706', unpaid: '#b91c1c' };
const KIND_HINT: Record<string, string> = { accrual: 'له', bonus: 'له', deduction: 'عليه', advance: 'عليه — يؤكد الموظف الاستلام', payment: 'عليه — يؤكد الموظف الاستلام' };

const AddEntry = ({ c, meta, onDone }: any) => {
  const [f, setF] = useState<any>({ kind: +c.fields?.salary > 0 ? 'accrual' : 'bonus', amount: c.fields?.salary || '', date: today(), note: '', period: today().slice(0, 7) }); const [err, setErr] = useState('');
  useEffect(() => { setF((p: any) => (p.kind === 'accrual' ? { ...p, amount: c.fields?.salary || '' } : p)); }, [c.fields?.salary]);
  const open = (c.periods || []).filter((p: any) => p.remaining > 0.009);
  const [pp, setPp] = useState<string>(open[0]?.key || '');
  useEffect(() => { if (pp && !open.some((p: any) => p.key === pp)) setPp(open[0]?.key || ''); }, [c.periods]); // eslint-disable-line react-hooks/exhaustive-deps
  const add = async () => { setErr(''); try { await api.post(hc(`/${c.id}/ledger`), { ...f, amount: +f.amount || 0, period: f.kind === 'accrual' ? f.period : f.kind === 'payment' ? pp : '' }); setF({ ...f, note: '' }); onDone(); } catch (e) { setErr(errOf(e)); } };
  return (
    <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'flex-end', background: '#f8fafc', padding: 8, borderRadius: 8 }} data-testid="hc-ledger-add">
      <div style={{ minWidth: 180 }}><span style={lbl}>النوع</span><select style={inp} value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })} data-testid="hc-l-kind">{Object.entries(meta.kinds).filter(([k]) => k !== 'accrual' || +c.fields?.salary > 0).map(([k, l]: any) => <option key={k} value={k}>{l} ({KIND_HINT[k]})</option>)}</select></div>
      {f.kind === 'accrual' && <div style={{ width: 140 }}><span style={lbl}>عن شهر</span><input type="month" style={inp} value={f.period} onChange={(e) => setF({ ...f, period: e.target.value })} data-testid="hc-l-period" /></div>}
      {f.kind === 'payment' && <div style={{ minWidth: 230 }}><span style={lbl}>عن الفترة (امسحها للصرف دون ربط)</span>
        <div style={{ display: 'flex', gap: 4 }}><select style={inp} value={pp} onChange={(e) => { setPp(e.target.value); const p = open.find((x: any) => x.key === e.target.value); if (p) setF({ ...f, amount: p.remaining }); }} data-testid="hc-l-pay-period">
          <option value="">— بدون فترة —</option>{open.map((p: any) => <option key={p.key} value={p.key}>{p.label} · المتبقي {money(p.remaining)}</option>)}</select>
          {!!pp && <button onClick={() => setPp('')} style={btn('#f1f5f9', { color: '#475569', padding: '3px 8px' })} title="مسح الفترة" data-testid="hc-l-pay-period-clear">✕</button>}</div></div>}
      <div style={{ width: 130 }}><span style={lbl}>المبلغ</span><input type="number" style={inp} value={f.amount} onChange={(e) => setF({ ...f, amount: e.target.value })} data-testid="hc-l-amount" /></div>
      <div style={{ width: 150 }}><span style={lbl}>التاريخ</span><input type="date" style={inp} value={f.date} onChange={(e) => setF({ ...f, date: e.target.value })} data-testid="hc-l-date" /></div>
      <div style={{ flex: 1, minWidth: 180 }}><span style={lbl}>{f.kind === 'deduction' ? 'سبب الخصم (مطلوب)' : 'البيان'}</span><input style={inp} value={f.note} onChange={(e) => setF({ ...f, note: e.target.value })} data-testid="hc-l-note" /></div>
      <button onClick={add} style={btn('#16a34a')} data-testid="hc-l-submit">تسجيل</button>
      {!!err && <div style={{ width: '100%', color: '#b91c1c', fontWeight: 700 }} data-testid="hc-l-error">{err}</div>}
    </div>
  );
};

export const HcLedger = ({ c, meta, admin, onChanged }: { c: any; meta?: any; admin: boolean; onChanged: () => void }) => {
  const [err, setErr] = useState('');
  const act = async (fn: () => Promise<any>) => { setErr(''); try { await fn(); onChanged(); } catch (e) { setErr(errOf(e)); } };
  const dispute = (x: any) => { const note = window.prompt('ملاحظتك على هذه الدفعة:'); if (note) act(() => api.post(hc(`/${c.id}/ledger/${x.id}/dispute`), { note })); };
  const b = c.balance; const rows = [...(c.ledger || [])].sort((a, z) => (a.date + a.created_at).localeCompare(z.date + z.created_at));
  return (
    <div style={card} data-testid="hc-ledger">
      <div style={{ display: 'flex', gap: 14, alignItems: 'center', flexWrap: 'wrap', marginBottom: 10 }}>
        <strong>كشف الحساب</strong>
        <span data-testid="hc-bal-credit">له: <b style={{ color: '#16a34a' }}>{money(b.credit)}</b></span>
        <span data-testid="hc-bal-debit">عليه: <b style={{ color: '#b91c1c' }}>{money(b.debit)}</b></span>
        <span data-testid="hc-bal-balance">الرصيد: <b style={{ color: '#0f2440' }}>{money(b.balance)}</b></span>
        {b.pending > 0 && <span style={{ color: '#d97706', fontSize: 12 }} data-testid="hc-bal-pending">بانتظار تأكيد الاستلام: {money(b.pending)}</span>}
        <span style={{ flex: 1 }} />
        <button onClick={() => hcPdf(`/${c.id}/statement`, `كشف-حساب-${c.ref_no}.pdf`)} style={btn('#0f766e')} data-testid="hc-statement-pdf">كشف الحساب PDF</button>
      </div>
      {!!c.summary && c.summary.entitled > 0 && <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginBottom: 10 }} data-testid="hc-summary">
        {([['entitled', 'إجمالي المستحق', '#0f2440'], ['received', `المستلم (${c.summary.percent}%)`, '#16a34a'], ['pending', 'بانتظار التأكيد', '#d97706'], ['remaining', 'المتبقي', '#b91c1c']] as const).map(([k, l, col]) => (
          <div key={k} style={{ flex: 1, minWidth: 130, background: '#f8fafc', borderRadius: 8, padding: '6px 10px', borderInlineStart: `4px solid ${col}` }} data-testid={`hc-sum-${k}`}><div style={{ fontSize: 11, color: '#64748b' }}>{l}</div><div style={{ fontSize: 17, fontWeight: 900, color: col }}>{money(c.summary[k])}</div></div>))}
      </div>}
      {(c.periods || []).length > 0 && <div style={{ overflowX: 'auto', marginBottom: 10 }} data-testid="hc-periods"><table style={{ width: '100%', borderCollapse: 'collapse' }}>
        <thead><tr>{['الفترة', 'المستحق', 'المستلم', 'بانتظار التأكيد', 'المتبقي', 'الحالة'].map((h) => <th key={h} style={th}>{h}</th>)}</tr></thead>
        <tbody>{c.periods.map((p: any) => <tr key={p.key} data-testid={`hc-period-${p.key}`}><td style={{ ...td, fontWeight: 800 }}>{p.label}</td><td style={td}>{money(p.due)}</td><td style={{ ...td, color: '#16a34a' }}>{money(p.paid)}</td><td style={{ ...td, color: '#d97706' }}>{money(p.pending)}</td><td style={{ ...td, fontWeight: 800 }}>{money(p.remaining)}</td><td style={td}><Badge text={p.status_ar} color={ST_COLOR[p.status]} /></td></tr>)}
          {c.summary?.unassigned > 0 && <tr data-testid="hc-period-unassigned"><td style={td}>دفعات غير محددة الفترة</td><td style={td}>—</td><td style={{ ...td, color: '#16a34a' }}>{money(c.summary.unassigned)}</td><td style={td}>—</td><td style={td}>—</td><td style={td}>—</td></tr>}</tbody>
      </table></div>}
      {admin && ['issued', 'ended'].includes(c.status) && <AddEntry c={c} meta={meta} onDone={onChanged} />}
      {!!err && <div style={{ color: '#b91c1c', fontWeight: 700, marginTop: 6 }} data-testid="hc-ledger-error">{err}</div>}
      {rows.length === 0 ? <div style={{ color: '#64748b', fontSize: 12.5, marginTop: 8 }}>لا توجد حركات بعد</div> : (
        <div style={{ overflowX: 'auto', marginTop: 8 }}><table style={{ width: '100%', borderCollapse: 'collapse' }}>
          <thead><tr>{['التاريخ', 'البيان', 'له', 'عليه', 'الحالة', ''].map((h) => <th key={h} style={th}>{h}</th>)}</tr></thead>
          <tbody>{rows.map((x: any) => (
            <tr key={x.id} data-testid={`hc-l-row-${x.id}`}>
              <td style={td}>{x.date}</td>
              <td style={td}><b>{x.kind_ar}</b>{x.period ? ` — ${x.period_label || x.period}` : ''}{x.note ? <div style={{ fontSize: 11, color: '#64748b' }}>{x.note}</div> : null}{x.employee_note ? <div style={{ fontSize: 11, color: '#b91c1c' }}>ملاحظة الموظف: {x.employee_note}</div> : null}</td>
              <td style={{ ...td, color: '#16a34a', fontWeight: 800 }}>{x.side === 'credit' ? money(x.amount) : ''}</td>
              <td style={{ ...td, color: '#b91c1c', fontWeight: 800 }}>{x.side === 'debit' ? money(x.amount) : ''}</td>
              <td style={td}>{x.status ? <Badge text={PAY_AR[x.status]} color={PAY_COLOR[x.status]} /> : '—'}</td>
              <td style={{ ...td, whiteSpace: 'nowrap' }}>
                {x.receipt_no && <button onClick={() => hcPdf(`/${c.id}/ledger/${x.id}/receipt`, `سند-${x.receipt_no}.pdf`)} style={btn('#ecfdf5', { color: '#166534', padding: '3px 8px' })} data-testid={`hc-l-receipt-${x.id}`}>🧾 {x.receipt_no}</button>}
                {!admin && ['pending', 'disputed'].includes(x.status) && <button onClick={() => act(() => api.post(hc(`/${c.id}/ledger/${x.id}/confirm`)))} style={btn('#16a34a', { padding: '3px 8px' })} data-testid={`hc-l-confirm-${x.id}`}>تأكيد الاستلام</button>}
                {!admin && x.status === 'pending' && <button onClick={() => dispute(x)} style={btn('#fee2e2', { color: '#b91c1c', padding: '3px 8px', marginInlineStart: 4 })} data-testid={`hc-l-dispute-${x.id}`}>لم أستلم</button>}
                {admin && x.status !== 'received' && !['hours', 'milestone'].includes(x.kind) && <button onClick={() => window.confirm('حذف هذه الحركة؟') && act(() => api.delete(hc(`/${c.id}/ledger/${x.id}`)))} style={btn('#fee2e2', { color: '#b91c1c', padding: '3px 8px' })} data-testid={`hc-l-del-${x.id}`}>حذف</button>}
              </td>
            </tr>))}</tbody>
        </table></div>)}
    </div>
  );
};
