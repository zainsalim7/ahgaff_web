import React, { useState } from 'react';
import api from '../../../services/api';
import { Badge, btn, card, inp, lbl, td, th } from '../../corr/CorrUI';
import { errOf, hc, money, today } from './hcUi';

const H_AR: Record<string, [string, string]> = { pending: ['بانتظار الاعتماد', '#d97706'], approved: ['معتمد', '#16a34a'], rejected: ['مرفوض', '#b91c1c'] };
const SRC: Record<string, string> = { admin: 'الإدارة', employee: 'الموظف', attendance: 'البصمة' };
const M_AR: Record<string, [string, string]> = { open: ['لم تُسلَّم', '#64748b'], submitted: ['مسلّمة — بانتظار الاعتماد', '#d97706'], approved: ['معتمدة ومستحقة', '#16a34a'], rejected: ['مطلوب تعديل', '#b91c1c'] };
const sm = (bg: string, color: string) => btn(bg, { color, padding: '3px 8px' });

const useAct = (onChanged: () => void) => {
  const [err, setErr] = useState('');
  const act = async (fn: () => Promise<any>, ok?: (r: any) => void) => { setErr(''); try { const r = await fn(); ok?.(r.data); onChanged(); } catch (e) { setErr(errOf(e)); } };
  return { err, setErr, act };
};

export const HcHours = ({ c, admin, onChanged }: { c: any; admin: boolean; onChanged: () => void }) => {
  const f = c.fields || {};
  const [n, setN] = useState({ date: today(), hours: '', note: '' }); const [rg, setRg] = useState({ date_from: today().slice(0, 8) + '01', date_to: today() }); const [msg, setMsg] = useState('');
  const { err, act } = useAct(onChanged);
  const live = c.status === 'issued';
  const month = today().slice(0, 7);
  const monthH = (c.hours || []).filter((h: any) => h.status === 'approved' && h.date.startsWith(month)).reduce((a: number, h: any) => a + h.hours, 0);
  const reject = (h: any) => { const note = window.prompt('سبب الرفض:'); if (note) act(() => api.post(hc(`/${c.id}/hours/${h.id}/reject`), { note })); };
  return (
    <div style={card} data-testid="hc-hours">
      <div style={{ display: 'flex', gap: 14, alignItems: 'center', flexWrap: 'wrap', marginBottom: 8 }}>
        <strong>سجل الساعات</strong>
        <span data-testid="hc-h-rate">سعر الساعة: <b>{money(+f.hourly_rate)}</b></span>
        <span data-testid="hc-h-approved">المعتمد: <b style={{ color: '#16a34a' }}>{c.hours_sum?.approved || 0}</b> ساعة</span>
        {!!c.hours_sum?.pending && <span style={{ color: '#d97706' }} data-testid="hc-h-pending">بانتظار الاعتماد: {c.hours_sum.pending}</span>}
        <span style={{ fontSize: 12, color: '#64748b' }} data-testid="hc-h-month">هذا الشهر: {monthH}{+f.max_hours_month ? ` / ${f.max_hours_month}` : ''}{+f.max_hours_total ? ` · الحد الكلي ${f.max_hours_total}` : ''}</span>
      </div>
      {live && (
        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'flex-end', background: '#f8fafc', padding: 8, borderRadius: 8 }} data-testid="hc-h-add">
          <div style={{ width: 150 }}><span style={lbl}>التاريخ</span><input type="date" style={inp} value={n.date} onChange={(e) => setN({ ...n, date: e.target.value })} data-testid="hc-h-date" /></div>
          <div style={{ width: 100 }}><span style={lbl}>الساعات</span><input type="number" step="0.5" style={inp} value={n.hours} onChange={(e) => setN({ ...n, hours: e.target.value })} data-testid="hc-h-hours" /></div>
          <div style={{ flex: 1, minWidth: 180 }}><span style={lbl}>وصف العمل</span><input style={inp} value={n.note} onChange={(e) => setN({ ...n, note: e.target.value })} data-testid="hc-h-note" /></div>
          <button onClick={() => act(() => api.post(hc(`/${c.id}/hours`), { ...n, hours: +n.hours || 0 }), () => setN({ ...n, hours: '', note: '' }))} style={btn('#16a34a')} data-testid="hc-h-submit">{admin ? 'تسجيل (معتمد)' : 'رفع للاعتماد'}</button>
        </div>)}
      {live && admin && (
        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'flex-end', marginTop: 6 }} data-testid="hc-h-att">
          <span style={{ fontSize: 12, fontWeight: 700 }}>سحب من البصمة:</span>
          <input type="date" style={{ ...inp, width: 150 }} value={rg.date_from} onChange={(e) => setRg({ ...rg, date_from: e.target.value })} data-testid="hc-h-att-from" />
          <input type="date" style={{ ...inp, width: 150 }} value={rg.date_to} onChange={(e) => setRg({ ...rg, date_to: e.target.value })} data-testid="hc-h-att-to" />
          <button onClick={() => act(() => api.post(hc(`/${c.id}/hours/from-attendance`), rg), (d) => setMsg(d.message))} style={btn('#0f766e')} data-testid="hc-h-att-btn">سحب الساعات</button>
          {!!msg && <span style={{ fontSize: 12, fontWeight: 700 }} data-testid="hc-h-att-msg">{msg}</span>}
        </div>)}
      {!!err && <div style={{ color: '#b91c1c', fontWeight: 700, marginTop: 6 }} data-testid="hc-h-error">{err}</div>}
      {(c.hours || []).length > 0 && (
        <div style={{ overflowX: 'auto', marginTop: 8, maxHeight: 320, overflowY: 'auto' }}><table style={{ width: '100%', borderCollapse: 'collapse' }}>
          <thead><tr>{['التاريخ', 'الساعات', 'المبلغ', 'الوصف', 'المصدر', 'الحالة', ''].map((x) => <th key={x} style={th}>{x}</th>)}</tr></thead>
          <tbody>{c.hours.map((h: any) => (
            <tr key={h.id} data-testid={`hc-h-row-${h.id}`}>
              <td style={td}>{h.date}</td><td style={{ ...td, fontWeight: 800 }}>{h.hours}</td><td style={td}>{h.status === 'approved' ? money(h.hours * +f.hourly_rate) : '—'}</td>
              <td style={td}>{h.note}{h.reject_note ? <div style={{ color: '#b91c1c', fontSize: 11 }}>سبب الرفض: {h.reject_note}</div> : null}</td>
              <td style={td}>{SRC[h.source]}</td><td style={td}><Badge text={H_AR[h.status][0]} color={H_AR[h.status][1]} /></td>
              <td style={{ ...td, whiteSpace: 'nowrap' }}>
                {admin && h.status === 'pending' && <><button onClick={() => act(() => api.post(hc(`/${c.id}/hours/${h.id}/approve`)))} style={sm('#16a34a', '#fff')} data-testid={`hc-h-approve-${h.id}`}>اعتماد</button>
                  <button onClick={() => reject(h)} style={{ ...sm('#fee2e2', '#b91c1c'), marginInlineStart: 4 }} data-testid={`hc-h-reject-${h.id}`}>رفض</button></>}
                {(admin || (h.status === 'pending' && h.source === 'employee')) && <button onClick={() => window.confirm('حذف قيد الساعات؟') && act(() => api.delete(hc(`/${c.id}/hours/${h.id}`)))} style={{ ...sm('#f1f5f9', '#b91c1c'), marginInlineStart: 4 }} data-testid={`hc-h-del-${h.id}`}>حذف</button>}
              </td>
            </tr>))}</tbody>
        </table></div>)}
    </div>
  );
};

const Submit = ({ c, m, onDone }: { c: any; m: any; onDone: () => void }) => {
  const [note, setNote] = useState(''); const [file, setFile] = useState<File | null>(null); const { err, act } = useAct(onDone);
  const send = () => { const fd = new FormData(); fd.append('note', note); if (file) fd.append('file', file); act(() => api.post(hc(`/${c.id}/milestones/${m.id}/submit`), fd, { headers: { 'Content-Type': 'multipart/form-data' } })); };
  return (
    <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center', marginTop: 6 }} data-testid={`hc-m-submit-box-${m.id}`}>
      <input style={{ ...inp, flex: 1, minWidth: 200 }} placeholder="ملاحظة الإنجاز / رابط العمل" value={note} onChange={(e) => setNote(e.target.value)} data-testid={`hc-m-note-${m.id}`} />
      <input type="file" onChange={(e: any) => setFile(e.target.files?.[0] || null)} data-testid={`hc-m-file-${m.id}`} />
      <button onClick={send} style={btn('#0f766e')} data-testid={`hc-m-submit-${m.id}`}>تسليم المرحلة</button>
      {!!err && <span style={{ color: '#b91c1c', fontWeight: 700 }}>{err}</span>}
    </div>
  );
};

export const HcMilestones = ({ c, admin, onChanged }: { c: any; admin: boolean; onChanged: () => void }) => {
  const { err, act } = useAct(onChanged);
  const total = +(c.fields || {}).piece_total || 0; const done = c.milestones_done || 0; const pct = total ? Math.round((done / total) * 100) : 0;
  const openFile = async (m: any) => { const r = await api.get(hc(`/${c.id}/milestones/${m.id}/file`), { responseType: 'blob' }); window.open(URL.createObjectURL(r.data), '_blank'); };
  const reject = (m: any) => { const note = window.prompt('الملاحظات المطلوب تعديلها:'); if (note) act(() => api.post(hc(`/${c.id}/milestones/${m.id}/reject`), { note })); };
  return (
    <div style={card} data-testid="hc-milestones">
      <div style={{ display: 'flex', gap: 14, alignItems: 'center', flexWrap: 'wrap', marginBottom: 6 }}>
        <strong>مراحل العمل المقطوع</strong>
        <span data-testid="hc-m-progress">المنجز المعتمد: <b style={{ color: '#16a34a' }}>{money(done)}</b> من {money(total)} ({pct}%)</span>
        {(c.fields || {}).delivery_date && <span style={{ fontSize: 12, color: '#64748b' }}>التسليم النهائي: {c.fields.delivery_date}</span>}
      </div>
      <div style={{ height: 8, background: '#e2e8f0', borderRadius: 4, overflow: 'hidden', marginBottom: 8 }}><div style={{ width: `${pct}%`, height: '100%', background: '#16a34a' }} /></div>
      {!!err && <div style={{ color: '#b91c1c', fontWeight: 700 }} data-testid="hc-m-error">{err}</div>}
      {(c.milestones || []).map((m: any, i: number) => (
        <div key={m.id} style={{ borderTop: '1px solid #eef0f3', padding: '8px 0' }} data-testid={`hc-m-${m.id}`}>
          <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
            <b>{i + 1}. {m.name}</b><span>{money(m.amount)}</span>{m.due_date && <span style={{ fontSize: 12, color: m.status !== 'approved' && m.due_date < today() ? '#b91c1c' : '#64748b' }}>الموعد {m.due_date}{m.status !== 'approved' && m.due_date < today() ? ' (متأخرة)' : ''}</span>}
            <Badge text={M_AR[m.status][0]} color={M_AR[m.status][1]} testID={`hc-m-status-${m.id}`} />
            <span style={{ flex: 1 }} />
            {m.has_file && <button onClick={() => openFile(m)} style={sm('#e0f2fe', '#075985')} data-testid={`hc-m-open-file-${m.id}`}>📎 {m.file_name}</button>}
            {admin && c.status === 'issued' && m.status !== 'approved' && <button onClick={() => window.confirm(`اعتماد إنجاز «${m.name}» واستحقاق ${money(m.amount)}؟`) && act(() => api.post(hc(`/${c.id}/milestones/${m.id}/approve`)))} style={sm('#16a34a', '#fff')} data-testid={`hc-m-approve-${m.id}`}>اعتماد الإنجاز</button>}
            {admin && m.status === 'submitted' && <button onClick={() => reject(m)} style={sm('#fee2e2', '#b91c1c')} data-testid={`hc-m-reject-${m.id}`}>طلب تعديل</button>}
            {admin && m.status === 'approved' && <button onClick={() => window.confirm('إلغاء اعتماد المرحلة؟ يُحذف استحقاقها من الكشف') && act(() => api.post(hc(`/${c.id}/milestones/${m.id}/reopen`)))} style={sm('#f1f5f9', '#0f2440')} data-testid={`hc-m-reopen-${m.id}`}>إلغاء الاعتماد</button>}
          </div>
          {m.submit_note && <div style={{ fontSize: 12, color: '#334155', marginTop: 4 }}>ملاحظة الموظف: {m.submit_note}</div>}
          {m.reject_note && <div style={{ fontSize: 12, color: '#b91c1c', marginTop: 4 }}>المطلوب تعديله: {m.reject_note}</div>}
          {!admin && c.status === 'issued' && ['open', 'rejected'].includes(m.status) && <Submit c={c} m={m} onDone={onChanged} />}
        </div>))}
    </div>
  );
};
