import React, { useEffect, useState } from 'react';
import api from '../../../services/api';
import { btn, inp, lbl } from '../../corr/CorrUI';
import { EmployeeSelect } from '../HrSelect';
import { HcTextEditor } from './HcTextEditor';
import { errOf, hc, today } from './hcUi';

type Fd = [string, string, string?];
const COMMON: Fd[] = [['job_title', 'المسمى الوظيفي / طبيعة العمل'], ['unit_name', 'الإدارة / القسم / الوحدة'], ['manager_name', 'المسؤول المباشر'], ['work_place', 'مكان العمل'], ['start_date', 'تاريخ المباشرة', 'date']];
const BY_TYPE: Record<string, Fd[]> = {
  monthly: [['probation', 'فترة التجربة (مثال: 3 أشهر)'], ['work_days', 'أيام العمل'], ['work_start', 'بدء الدوام', 'time'], ['work_end', 'انتهاء الدوام', 'time'], ['salary', 'الراتب الأساسي الشهري', 'number'], ['pay_day', 'يوم صرف الراتب من كل شهر'],
    ['hourly_rate', 'سعر الساعة الإضافية (اختياري)', 'number'], ['max_hours_month', 'حد الساعات الإضافية شهرياً (اختياري)', 'number']],
  hourly: [['work_description', 'وصف العمل'], ['hourly_rate', 'سعر الساعة', 'number'], ['max_hours_month', 'الحد الشهري للساعات (اختياري)', 'number'], ['max_hours_total', 'الحد الكلي للساعات (اختياري)', 'number'], ['work_days', 'أيام العمل (اختياري)']],
  piece: [['work_description', 'وصف العمل المطلوب'], ['piece_total', 'المبلغ الإجمالي المقطوع', 'number'], ['delivery_date', 'موعد التسليم النهائي', 'date']],
};
const TAIL: Fd[] = [['pay_method', 'طريقة الصرف'], ['first_party_name', 'ممثل جهة العمل'], ['first_party_title', 'صفته']];

const Milestones = ({ list, onChange, total }: { list: any[]; onChange: (v: any[]) => void; total: number }) => {
  const sum = list.reduce((a, m) => a + (+m.amount || 0), 0);
  const set = (i: number, k: string, v: string) => onChange(list.map((m, j) => (j === i ? { ...m, [k]: v } : m)));
  return (
    <div style={{ border: '1px solid #e2e8f0', borderRadius: 8, padding: 8, marginTop: 10 }} data-testid="hc-f-milestones">
      <b style={{ fontSize: 13 }}>مراحل التسليم والاستحقاق</b>
      <span style={{ marginInlineStart: 10, fontSize: 12, fontWeight: 800, color: Math.abs(sum - total) < 0.01 ? '#16a34a' : '#b91c1c' }} data-testid="hc-f-ms-sum">المجموع {sum.toLocaleString()} من {(+total || 0).toLocaleString()}</span>
      {list.map((m, i) => (
        <div key={i} style={{ display: 'flex', gap: 6, marginTop: 6 }}>
          <input style={{ ...inp, flex: 2 }} placeholder="اسم المرحلة (مثال: تسليم المسودة)" value={m.name || ''} onChange={(e) => set(i, 'name', e.target.value)} data-testid={`hc-f-ms-name-${i}`} />
          <input type="number" style={{ ...inp, width: 130 }} placeholder="المبلغ" value={m.amount ?? ''} onChange={(e) => set(i, 'amount', e.target.value)} data-testid={`hc-f-ms-amount-${i}`} />
          <input type="date" style={{ ...inp, width: 150 }} value={m.due_date || ''} onChange={(e) => set(i, 'due_date', e.target.value)} data-testid={`hc-f-ms-due-${i}`} />
          <button onClick={() => onChange(list.filter((_, j) => j !== i))} style={btn('#fee2e2', { color: '#b91c1c', padding: '4px 9px' })} disabled={m.status === 'approved'} data-testid={`hc-f-ms-del-${i}`}>✕</button>
        </div>))}
      <button onClick={() => onChange([...list, { name: '', amount: '', due_date: '' }])} style={btn('#f1f5f9', { color: '#0f2440', marginTop: 6 })} data-testid="hc-f-ms-add">+ مرحلة</button>
    </div>
  );
};

export const HcContractForm = ({ initial, meta, onDone }: { initial?: any; meta: any; onDone: () => void }) => {
  const [emps, setEmps] = useState<any[]>([]); const [tpls, setTpls] = useState<any[]>([]);
  const [eid, setEid] = useState(initial?.employee_id || ''); const [tid, setTid] = useState('');
  const [date, setDate] = useState(initial?.contract_date || today()); const [f, setF] = useState<any>(initial?.fields || {});
  const [ms, setMs] = useState<any[]>(initial?.milestones || []); const amend = !!initial?._amend; const [note, setNote] = useState(initial?._note || '');
  const pt = f.pay_type || 'monthly';
  const [text, setText] = useState<any>(initial?.text || null); const [showText, setShowText] = useState(false); const [err, setErr] = useState(''); const [busy, setBusy] = useState(false);
  useEffect(() => { api.get(hc('/employees')).then((r) => setEmps(r.data)).catch(() => {}); api.get(hc('/templates')).then((r) => { setTpls(r.data); if (!initial) { setTid(r.data[0]?.id || ''); setF((p: any) => ({ pay_type: r.data[0]?.pay_type || 'monthly', ...p })); } }).catch(() => {}); }, [initial]);
  const pickEmp = async (v: string) => { setEid(v); if (!v || initial) return; try { const r = await api.get(hc(`/prefill/${v}`)); setF((p: any) => ({ ...p, ...r.data.fields })); } catch (e) { setErr(errOf(e)); } };
  const pickTpl = (v: string) => { setTid(v); setText(null); const t = tpls.find((x) => x.id === v); if (t?.pay_type) setF((p: any) => ({ ...p, pay_type: t.pay_type })); };
  const editText = () => { if (!text) { const t = tpls.find((x) => x.id === tid); if (t) setText({ title: t.title, intro: t.intro, clauses: t.clauses, closing: t.closing, signatures: t.signatures }); } setShowText(!showText); };
  useEffect(() => { setErr(''); }, [f, ms]);
  const save = async () => {
    setErr(''); setBusy(true);
    const clean = { ...f, salary: pt === 'monthly' ? f.salary : 0, piece_total: pt === 'piece' ? f.piece_total : 0, hourly_rate: pt === 'piece' ? 0 : f.hourly_rate,
      max_hours_total: pt === 'hourly' ? f.max_hours_total : 0, max_hours_month: pt === 'piece' ? 0 : f.max_hours_month };
    const body = { employee_id: eid, template_id: tid, contract_date: date, fields: clean, text: text || undefined, milestones: pt === 'piece' ? ms : [] };
    try { if (amend) await api.post(hc(`/${initial.id}/amendment`), { ...body, note }); else if (initial) await api.put(hc(`/${initial.id}`), body); else await api.post(hc(''), body); onDone(); } catch (e) { setErr(errOf(e)); } finally { setBusy(false); }
  };
  const fld = ([k, l, type]: [string, string, string?]) => <div key={k} style={{ flex: 1, minWidth: 200 }}><span style={lbl}>{l}</span><input type={type || 'text'} style={inp} value={f[k] ?? ''} onChange={(e) => setF({ ...f, [k]: e.target.value })} data-testid={`hc-f-${k}`} /></div>;
  return (
    <div style={{ direction: 'rtl' }} data-testid="hc-form">
      {amend && <div style={{ background: '#ecfeff', border: '1px solid #67e8f9', borderRadius: 10, padding: 10, marginBottom: 10 }} data-testid="hc-f-amend">
        <b style={{ fontSize: 13 }}>ملحق تعديل على عقد معمّد</b><div style={{ fontSize: 12, color: '#475569' }}>عدّل ما يلزم ثم أرسل الملحق للموظف للتوقيع. يبقى العقد سارياً ببنوده الحالية حتى يوقّع الموظف ويُعمَّد الملحق.</div>
        <span style={lbl}>سبب / وصف التعديل</span><input style={inp} value={note} onChange={(e) => setNote(e.target.value)} placeholder="مثال: زيادة الراتب بقرار الإدارة" data-testid="hc-f-amend-note" /></div>}
      <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
        <div style={{ flex: 2, minWidth: 260 }}><span style={lbl}>الموظف</span><EmployeeSelect value={eid} onChange={pickEmp} emps={emps} testID="hc-f-employee" disabled={!!initial} /></div>
        {!initial && <div style={{ flex: 1, minWidth: 200 }}><span style={lbl}>نموذج العقد</span><select style={inp} value={tid} onChange={(e) => pickTpl(e.target.value)} data-testid="hc-f-template">{tpls.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}</select></div>}
        <div style={{ flex: 1, minWidth: 160 }}><span style={lbl}>تاريخ العقد</span><input type="date" style={inp} value={date} onChange={(e) => setDate(e.target.value)} data-testid="hc-f-date" /></div>
      </div>
      <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', marginTop: 10 }}>
        <div style={{ flex: 1, minWidth: 200 }}><span style={lbl}>نوع التعاقد</span><select style={inp} value={pt} onChange={(e) => setF({ ...f, pay_type: e.target.value })} data-testid="hc-f-pay_type">
          {Object.entries(meta.pay_types || { monthly: 'راتب شهري', hourly: 'بالساعة', piece: 'عمل مقطوع' }).map(([k, l]: any) => <option key={k} value={k}>{l}</option>)}</select></div>
        <div style={{ flex: 1, minWidth: 200 }}><span style={lbl}>مدة العقد</span><select style={inp} value={f.duration_type || 'open'} onChange={(e) => setF({ ...f, duration_type: e.target.value })} data-testid="hc-f-duration_type"><option value="open">غير محددة المدة</option><option value="fixed">محددة المدة</option></select></div>
        {f.duration_type === 'fixed' && fld(['end_date', 'تاريخ انتهاء العقد', 'date'])}
        {[...COMMON, ...(BY_TYPE[pt] || []), ...TAIL].map(fld)}
      </div>
      {pt === 'piece' && <Milestones list={ms} onChange={setMs} total={+f.piece_total || 0} />}
      <button onClick={editText} style={btn('#f1f5f9', { color: '#0f2440', marginTop: 12 })} data-testid="hc-f-text-toggle">{showText ? 'إخفاء نص العقد' : 'تعديل نص وبنود هذا العقد'}</button>
      {showText && text && <div style={{ marginTop: 8 }}><HcTextEditor value={text} onChange={setText} vars={meta.vars} /></div>}
      {!!err && <div style={{ color: '#b91c1c', fontWeight: 700, marginTop: 8 }} data-testid="hc-f-error">{err}</div>}
      <button onClick={save} disabled={busy || !eid} style={btn('#0f2440', { marginTop: 12, opacity: busy || !eid ? 0.6 : 1 })} data-testid="hc-f-save">{amend ? 'إرسال الملحق للموظف للتوقيع' : initial ? 'حفظ التعديلات' : 'إنشاء العقد (مسودة)'}</button>
    </div>
  );
};
