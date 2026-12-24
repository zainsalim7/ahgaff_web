import React, { useState } from 'react';
import { hrAPI } from '../../services/api';
import { inp, btn, alertErr } from './ui';
import { EmployeePicker } from './PresenceChecks';

/** 🛌 أيام الراحة الأسبوعية (OFF) لكل موظف: لا دوام فيها ولا غياب ولا بصمة */
export const OffDaysManager: React.FC<{ data: any; onSaved: (s: any) => void }> = ({ data, onSaved }) => {
  const [picked, setPicked] = useState<any[]>([]);
  const [days, setDays] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [q, setQ] = useState('');
  const rows: any[] = data.off_days || [];
  const save = async (ids: string[], d: string[]) => {
    setBusy(true);
    try { const r = await hrAPI.setOffDays(ids, d); window.alert(r.data.message); onSaved(r.data.settings); setPicked([]); setDays([]); } catch (e) { alertErr(e); } finally { setBusy(false); }
  };
  const shown = rows.filter((r) => !q.trim() || `${r.employee_name} ${r.employee_no}`.includes(q.trim()));
  return (
    <div style={{ background: '#fff', border: '1px solid #e2e8f0', borderRadius: 12, padding: 14, margin: '14px 0', direction: 'rtl' }} data-testid="off-days-manager">
      <div style={{ fontSize: 14, fontWeight: 800, color: '#0f2440' }}>أيام الراحة الأسبوعية (OFF) — {rows.length} موظفاً</div>
      <div style={{ fontSize: 12, color: '#64748b', margin: '4px 0 10px' }}>يوم الراحة ثابت كل أسبوع للموظف أو المدرس: لا يُحسب عليه غياب فيه، ولا يُطلب منه دوام، ولا يستطيع تسجيل الحضور فيه. حساب أيام الإجازات لا يتأثر.</div>
      {data.can_edit && (
        <div style={{ background: '#f8fafc', borderRadius: 10, padding: 10, marginBottom: 12 }}>
          <EmployeePicker value={picked} onChange={setPicked} testID="off-emp" />
          <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap', margin: '10px 0' }}>
            {(data.days || []).filter((d: string) => (data.work_days || []).includes(d)).map((d: string) => (
              <label key={d} style={{ fontSize: 13, color: '#0f2440', cursor: 'pointer' }}>
                <input type="checkbox" checked={days.includes(d)} onChange={(e) => setDays(e.target.checked ? [...days, d] : days.filter((x) => x !== d))} data-testid={`off-day-${d}`} /> {d}
              </label>
            ))}
          </div>
          <button disabled={busy || !picked.length || !days.length} onClick={() => save(picked.map((p) => p.employee_id), days)} style={{ ...btn('#1565c0'), opacity: busy || !picked.length || !days.length ? 0.5 : 1 }} data-testid="off-days-save">
            تحديد أيام الراحة للمختارين ({picked.length})
          </button>
        </div>
      )}
      {rows.length > 6 && <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="بحث في القائمة…" style={{ ...inp, marginBottom: 8 }} data-testid="off-days-filter" />}
      {!rows.length ? <div style={{ fontSize: 12.5, color: '#94a3b8' }} data-testid="off-days-empty">لا أحد له أيام راحة خاصة — الجميع على أيام العمل العامة.</div> : shown.map((r) => (
        <div key={r.employee_id} style={{ display: 'flex', gap: 10, alignItems: 'center', padding: '7px 0', borderTop: '1px solid #f1f5f9', flexWrap: 'wrap' }} data-testid={`off-row-${r.employee_id}`}>
          <b style={{ fontSize: 13, color: '#0f2440' }}>{r.employee_name}</b>
          <span style={{ fontSize: 12, color: '#94a3b8' }}>{r.employee_no}{r.org_unit_name ? ` · ${r.org_unit_name}` : ''}</span>
          <span style={{ marginRight: 'auto' }} />
          {r.off_days.map((d: string) => <span key={d} style={{ background: '#eef4ff', color: '#1565c0', borderRadius: 12, padding: '2px 9px', fontSize: 12, fontWeight: 700 }}>{d}</span>)}
          {data.can_edit && <>
            <button disabled={busy} onClick={() => { setPicked([{ employee_id: r.employee_id, employee_name: r.employee_name, employee_no: r.employee_no }]); setDays(r.off_days); }} style={btn('#f1f5f9', '#0f2440', { padding: '4px 10px', fontSize: 12 })} data-testid={`off-edit-${r.employee_id}`}>تعديل</button>
            <button disabled={busy} onClick={() => { if (window.confirm(`إلغاء أيام الراحة عن ${r.employee_name}؟`)) save([r.employee_id], []); }} style={btn('#ffebee', '#c62828', { padding: '4px 10px', fontSize: 12 })} data-testid={`off-clear-${r.employee_id}`}>إلغاء</button>
          </>}
        </div>
      ))}
    </div>
  );
};
