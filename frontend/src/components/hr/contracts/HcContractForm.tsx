import React, { useEffect, useState } from 'react';
import api from '../../../services/api';
import { btn, inp, lbl } from '../../corr/CorrUI';
import { EmployeeSelect } from '../HrSelect';
import { HcTextEditor } from './HcTextEditor';
import { errOf, hc, today } from './hcUi';

const F: [string, string, string?][] = [['job_title', 'المسمى الوظيفي'], ['unit_name', 'الإدارة / القسم / الوحدة'], ['manager_name', 'المسؤول المباشر'], ['work_place', 'مكان العمل'],
  ['start_date', 'تاريخ المباشرة', 'date'], ['probation', 'فترة التجربة (مثال: 3 أشهر)'], ['work_days', 'أيام العمل'], ['work_start', 'بدء الدوام', 'time'], ['work_end', 'انتهاء الدوام', 'time'],
  ['salary', 'الراتب الأساسي الشهري', 'number'], ['pay_day', 'يوم صرف الراتب من كل شهر'], ['pay_method', 'طريقة الصرف'], ['first_party_name', 'ممثل جهة العمل'], ['first_party_title', 'صفته']];

export const HcContractForm = ({ initial, meta, onDone }: { initial?: any; meta: any; onDone: () => void }) => {
  const [emps, setEmps] = useState<any[]>([]); const [tpls, setTpls] = useState<any[]>([]);
  const [eid, setEid] = useState(initial?.employee_id || ''); const [tid, setTid] = useState('');
  const [date, setDate] = useState(initial?.contract_date || today()); const [f, setF] = useState<any>(initial?.fields || {});
  const [text, setText] = useState<any>(initial?.text || null); const [showText, setShowText] = useState(false); const [err, setErr] = useState(''); const [busy, setBusy] = useState(false);
  useEffect(() => { api.get(hc('/employees')).then((r) => setEmps(r.data)).catch(() => {}); api.get(hc('/templates')).then((r) => { setTpls(r.data); if (!initial) setTid(r.data[0]?.id || ''); }).catch(() => {}); }, [initial]);
  const pickEmp = async (v: string) => { setEid(v); if (!v || initial) return; try { const r = await api.get(hc(`/prefill/${v}`)); setF((p: any) => ({ ...p, ...r.data.fields })); } catch (e) { setErr(errOf(e)); } };
  const pickTpl = (v: string) => { setTid(v); setText(null); };
  const editText = () => { if (!text) { const t = tpls.find((x) => x.id === tid); if (t) setText({ title: t.title, intro: t.intro, clauses: t.clauses, closing: t.closing, signatures: t.signatures }); } setShowText(!showText); };
  const save = async () => {
    setErr(''); setBusy(true);
    const body = { employee_id: eid, template_id: tid, contract_date: date, fields: f, text: text || undefined };
    try { if (initial) await api.put(hc(`/${initial.id}`), body); else await api.post(hc(''), body); onDone(); } catch (e) { setErr(errOf(e)); } finally { setBusy(false); }
  };
  const fld = ([k, l, type]: [string, string, string?]) => <div key={k} style={{ flex: 1, minWidth: 200 }}><span style={lbl}>{l}</span><input type={type || 'text'} style={inp} value={f[k] ?? ''} onChange={(e) => setF({ ...f, [k]: e.target.value })} data-testid={`hc-f-${k}`} /></div>;
  return (
    <div style={{ direction: 'rtl' }} data-testid="hc-form">
      <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
        <div style={{ flex: 2, minWidth: 260 }}><span style={lbl}>الموظف</span><EmployeeSelect value={eid} onChange={pickEmp} emps={emps} testID="hc-f-employee" disabled={!!initial} /></div>
        {!initial && <div style={{ flex: 1, minWidth: 200 }}><span style={lbl}>نموذج العقد</span><select style={inp} value={tid} onChange={(e) => pickTpl(e.target.value)} data-testid="hc-f-template">{tpls.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}</select></div>}
        <div style={{ flex: 1, minWidth: 160 }}><span style={lbl}>تاريخ العقد</span><input type="date" style={inp} value={date} onChange={(e) => setDate(e.target.value)} data-testid="hc-f-date" /></div>
      </div>
      <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', marginTop: 10 }}>
        <div style={{ flex: 1, minWidth: 200 }}><span style={lbl}>مدة العقد</span><select style={inp} value={f.duration_type || 'open'} onChange={(e) => setF({ ...f, duration_type: e.target.value })} data-testid="hc-f-duration_type"><option value="open">غير محددة المدة</option><option value="fixed">محددة المدة</option></select></div>
        {f.duration_type === 'fixed' && fld(['end_date', 'تاريخ انتهاء العقد', 'date'])}
        {F.map(fld)}
      </div>
      <button onClick={editText} style={btn('#f1f5f9', { color: '#0f2440', marginTop: 12 })} data-testid="hc-f-text-toggle">{showText ? 'إخفاء نص العقد' : 'تعديل نص وبنود هذا العقد'}</button>
      {showText && text && <div style={{ marginTop: 8 }}><HcTextEditor value={text} onChange={setText} vars={meta.vars} /></div>}
      {!!err && <div style={{ color: '#b91c1c', fontWeight: 700, marginTop: 8 }} data-testid="hc-f-error">{err}</div>}
      <button onClick={save} disabled={busy || !eid} style={btn('#0f2440', { marginTop: 12, opacity: busy || !eid ? 0.6 : 1 })} data-testid="hc-f-save">{initial ? 'حفظ التعديلات' : 'إنشاء العقد (مسودة)'}</button>
    </div>
  );
};
