import React, { useCallback, useEffect, useState } from 'react';
import api from '../../../services/api';
import { Badge, btn, card } from '../../corr/CorrUI';
import { HcLedger } from './HcLedger';
import { HcHours, HcMilestones } from './HcWork';
import { HC_COLOR, errOf, hc, hcPdf, money } from './hcUi';
import { HcSignModal } from './HcSignModal';
import { HcAmendments } from './HcAmendments';

const Info = ({ c }: { c: any }) => { const f = c.fields || {}; const rows: [string, any][] = [['الموظف', `${c.employee_name}${c.employee_no ? ` (${c.employee_no})` : ''}`], ['المسمى الوظيفي', f.job_title], ['الوحدة', f.unit_name], ['المسؤول المباشر', f.manager_name], ['المباشرة', f.start_date], ['المدة', f.duration_type === 'fixed' ? `محددة حتى ${f.end_date}` : 'غير محددة'], ['نوع التعاقد', c.pay_type_ar], ...(f.pay_type === 'piece' ? [['قيمة العمل', money(+f.piece_total || 0)], ['التسليم النهائي', f.delivery_date]] as [string, any][] : []),
    ...(+f.salary ? [['الراتب الشهري', money(+f.salary)]] as [string, any][] : []), ...(+f.hourly_rate ? [['سعر الساعة', money(+f.hourly_rate)]] as [string, any][] : []), ...(f.work_description ? [['وصف العمل', f.work_description]] as [string, any][] : []), ...((f.pay_type || 'monthly') === 'monthly' || f.work_days ? [['الدوام', [f.work_days, f.work_start && `${f.work_start}–${f.work_end}`].filter(Boolean).join(' · ')]] as [string, any][] : [])];
  return <div style={{ display: 'flex', flexWrap: 'wrap', gap: '6px 18px', fontSize: 12.5 }}>{rows.map(([k, v]) => <div key={k} style={{ minWidth: 200 }}><span style={{ color: '#64748b' }}>{k}: </span><b>{v || '—'}</b></div>)}</div>; };

export const HcContractDetail = ({ id, meta, admin, onEdit, onChanged, onDeleted }: { id: string; meta?: any; admin: boolean; onEdit?: (c: any) => void; onChanged?: () => void; onDeleted?: () => void }) => {
  const [c, setC] = useState<any>(null); const [err, setErr] = useState(''); const [sign, setSign] = useState<{ path: string; title: string } | null>(null);
  const load = useCallback(() => api.get(hc(`/${id}`)).then((r) => setC(r.data)).catch((e) => setErr(errOf(e))), [id]);
  useEffect(() => { load(); }, [load]);
  const act = async (path: string, body?: any, confirm?: string) => { if (confirm && !window.confirm(confirm)) return; setErr(''); try { await api.post(hc(`/${id}${path}`), body); await load(); onChanged?.(); } catch (e) { setErr(errOf(e)); } };
  const del = async () => { if (!window.confirm('حذف مسودة العقد؟')) return; try { await api.delete(hc(`/${id}`)); onChanged?.(); onDeleted?.(); } catch (e) { setErr(errOf(e)); } };
  const withNote = (path: string, q: string, required = false) => { const note = window.prompt(q); if (note === null || (required && !note.trim())) return; act(path, { note }); };
  if (!c) return <div style={{ padding: 20 }}>{err || 'جارٍ التحميل…'}</div>;
  const s = c.status;
  return (
    <div style={{ direction: 'rtl' }} data-testid="hc-detail">
      <div style={{ ...card, display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
        <b style={{ fontSize: 16 }} data-testid="hc-d-ref">{c.ref_no}</b><Badge text={c.status_ar} color={HC_COLOR[s]} testID="hc-d-status" />
        <span style={{ flex: 1 }} />
        <button onClick={() => hcPdf(`/${id}/pdf`, `${c.ref_no}.pdf`)} style={btn('#475569')} data-testid="hc-d-pdf">طباعة العقد PDF</button>
        {admin && ['draft', 'returned'].includes(s) && <><button onClick={() => onEdit?.(c)} style={btn('#f1f5f9', { color: '#0f2440' })} data-testid="hc-d-edit">تعديل</button>
          <button onClick={() => act('/send', undefined, 'إرسال العقد للموظف للموافقة؟')} style={btn('#d97706')} data-testid="hc-d-send">إرسال للموظف</button></>}
        {admin && s === 'draft' && <button onClick={del} style={btn('#fee2e2', { color: '#b91c1c' })} data-testid="hc-d-delete">حذف</button>}
        {admin && ['sent', 'employee_accepted', 'returned'].includes(s) && <button onClick={() => act('/recall', undefined, 'استرجاع العقد إلى مسودة للتعديل؟ (تُلغى موافقة الموظف إن وُجدت)')} style={btn('#f1f5f9', { color: '#0f2440' })} data-testid="hc-d-recall">استرجاع للتعديل</button>}
        {admin && s === 'employee_accepted' && <button onClick={() => act('/issue', undefined, 'تعميد العقد؟ يصبح ملزماً للطرفين')} style={btn('#16a34a')} data-testid="hc-d-issue">تعميد العقد</button>}
        {admin && s === 'issued' && !c.amendment && <button onClick={() => onEdit?.({ ...c, _amend: true })} style={btn('#0891b2')} data-testid="hc-d-amend">ملحق تعديل</button>}
        {admin && s === 'issued' && <button onClick={() => withNote('/end', 'سبب/ملاحظة إنهاء العقد (اختياري):')} style={btn('#fee2e2', { color: '#b91c1c' })} data-testid="hc-d-end">إنهاء العقد</button>}
        {!admin && s === 'sent' && <><button onClick={() => setSign({ path: `/${id}/accept`, title: 'التوقيع على عقد العمل' })} style={btn('#16a34a')} data-testid="hc-d-accept">التوقيع والموافقة</button>
          <button onClick={() => withNote('/return', 'اكتب ملاحظتك على العقد:', true)} style={btn('#fee2e2', { color: '#b91c1c' })} data-testid="hc-d-return">إعادته بملاحظة</button></>}
      </div>
      {!!err && <div style={{ color: '#b91c1c', fontWeight: 700, marginBottom: 8 }} data-testid="hc-d-error">{err}</div>}
      {c.employee_note && ['returned', 'draft'].includes(s) && <div style={{ ...card, borderColor: '#f59e0b', background: '#fffbeb' }} data-testid="hc-d-note">ملاحظة الموظف: {c.employee_note}</div>}
      {c.employee_signature && <div style={{ ...card, fontSize: 12.5, color: '#0f766e' }} data-testid="hc-d-signed">✍️ وقّع الموظف إلكترونياً {c.employee_signature.at?.slice(0, 16).replace('T', ' ')} · {c.employee_signature.biometric === 'verified' ? 'مع تأكيد البصمة' : 'دون بصمة (الجهاز لا يدعمها)'} · رمز التحقق <b>{c.employee_signature.code}</b></div>}
      <HcAmendments c={c} admin={admin} onAct={act} onSign={() => setSign({ path: `/${id}/amendment/accept`, title: `التوقيع على ملحق التعديل رقم (${c.amendment?.no})` })}
        onEdit={() => onEdit?.({ ...c, ...c.amendment, id: c.id, ref_no: c.ref_no, employee_id: c.employee_id, _amend: true, _note: c.amendment?.note })} />
      <div style={card}><Info c={c} /></div>
      <details style={card} data-testid="hc-d-text"><summary style={{ cursor: 'pointer', fontWeight: 800 }}>نص العقد وبنوده</summary>
        <div style={{ fontSize: 12.5, lineHeight: 1.9, marginTop: 8 }}><b>{c.text_view?.title}</b>{c.text_view?.intro && <div>{c.text_view.intro}</div>}{(c.text_view?.clauses || []).map((x: any, i: number) => <div key={i} style={{ marginTop: 6 }}>{x.title && <b>{x.title}</b>}<div style={{ whiteSpace: 'pre-wrap' }}>{x.body}</div></div>)}</div>
      </details>
      {(c.fields || {}).pay_type === 'piece' && <HcMilestones c={c} admin={admin} onChanged={() => { load(); onChanged?.(); }} />}
      {['issued', 'ended'].includes(s) && +(c.fields || {}).hourly_rate > 0 && <HcHours c={c} admin={admin} onChanged={() => { load(); onChanged?.(); }} />}
      {['issued', 'ended'].includes(s) && <HcLedger c={c} meta={meta} admin={admin} onChanged={() => { load(); onChanged?.(); }} />}
      <details style={card} data-testid="hc-d-history"><summary style={{ cursor: 'pointer', fontWeight: 800 }}>سجل العقد</summary>
        {(c.history || []).map((h: any, i: number) => <div key={i} style={{ fontSize: 12, padding: '4px 0', borderTop: '1px solid #f1f5f9' }}>{h.at?.slice(0, 16).replace('T', ' ')} — <b>{h.action}</b> · {h.by}{h.note ? ` — ${h.note}` : ''}</div>)}
      </details>
      {sign && <HcSignModal path={sign.path} title={sign.title} onClose={() => setSign(null)} onDone={async () => { setSign(null); await load(); onChanged?.(); }} />}
    </div>
  );
};
