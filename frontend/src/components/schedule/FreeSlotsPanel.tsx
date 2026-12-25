import React, { useCallback, useEffect, useState } from 'react';
import api from '../../services/api';

const inp: React.CSSProperties = { padding: '6px 8px', borderRadius: 7, border: '1px solid #cbd5e1', fontSize: 12.5, fontFamily: 'inherit', background: '#fff' };
const ORDER = ['السبت', 'الأحد', 'الاثنين', 'الثلاثاء', 'الأربعاء', 'الخميس', 'الجمعة'];

/** 🕊 الخانات الحرة (نشاط، مكتبة…): تظهر بلون باهت وفي التصدير فقط — ليست مقرراً ولا مدرساً ولا تدخل أي فحص */
export const FreeSlotsPanel = ({ faculty, department, departments, days, timeSlots, canManage, onList }: { onList?: (l: any[]) => void; faculty: string; department: string; departments: any[]; days: string[]; timeSlots: any[]; canManage: boolean }) => {
  const [list, setList] = useState<any[]>([]);
  const [open, setOpen] = useState(false);
  const [err, setErr] = useState('');
  const [f, setF] = useState<any>({ department_id: '', level: '1', section: '', day: '', slot_number: '', title: '', note: '' });
  const load = useCallback(() => {
    if (!faculty) { setList([]); return; }
    api.get('/weekly-schedule/free-slots', { params: { faculty_id: faculty, department_id: department || '' } }).then((r) => setList(r.data)).catch(() => setList([]));
  }, [faculty, department]);
  useEffect(() => { load(); }, [load]);
  useEffect(() => { onList?.(list); }, [list]);
  if (!faculty || (!canManage && !list.length)) return null;
  const deps = departments.filter((d: any) => String(d.faculty_id) === String(faculty));
  const dn = (id: string) => deps.find((d: any) => d.id === id)?.name || '';
  const set = (k: string) => (e: any) => setF({ ...f, [k]: e.target.value });
  const dep = f.department_id || department;
  const ok = dep && f.day && f.slot_number && f.title.trim();
  const add = () => {
    setErr('');
    api.post('/weekly-schedule/free-slots', { faculty_id: faculty, department_id: dep, level: +f.level, section: f.section.trim(), day: f.day, slot_number: +f.slot_number, title: f.title, note: f.note })
      .then(() => { setF({ ...f, title: '', note: '' }); load(); }).catch((e) => setErr(e?.response?.data?.detail || 'تعذّرت الإضافة'));
  };
  const sorted = [...list].sort((a, b) => a.level - b.level || String(a.section).localeCompare(String(b.section)) || ORDER.indexOf(a.day) - ORDER.indexOf(b.day) || a.slot_number - b.slot_number);
  return (
    <div style={{ direction: 'rtl', border: '1px dashed #cbd5e1', borderRadius: 8, padding: 10, marginTop: 10, background: '#f8fafc' }} data-testid="free-slots-panel">
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', cursor: 'pointer' }} onClick={() => setOpen(!open)} data-testid="free-slots-toggle">
        <span style={{ fontSize: 13, fontWeight: 800, color: '#64748b' }}>الخانات الحرة ({list.length}) <span style={{ fontWeight: 500 }}>— نشاط، مكتبة… تظهر في التصدير فقط ولا تدخل أي فحص</span></span>
        <span style={{ color: '#64748b', fontSize: 12 }}>{open ? 'إخفاء' : 'عرض'}</span>
      </div>
      {open && (
        <div style={{ marginTop: 8 }}>
          <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
            {sorted.map((x) => (
              <span key={x.id} style={{ fontSize: 12, color: '#94a3b8', fontStyle: 'italic', border: '1px solid #e2e8f0', borderRadius: 999, padding: '4px 10px', background: '#fff' }} data-testid="free-slot-item">
                {x.title}{x.note ? ` (${x.note})` : ''} — {department ? '' : `${dn(x.department_id)} `}م{x.level}{x.section ? ` ${x.section}` : ''} — {x.day} الفترة {x.slot_number}
                {canManage && <b style={{ color: '#b91c1c', cursor: 'pointer', marginRight: 8, fontStyle: 'normal' }} onClick={() => api.delete(`/weekly-schedule/free-slots/${x.id}`).then(load).catch(() => {})} data-testid="free-slot-delete">×</b>}
              </span>
            ))}
            {!list.length && <span style={{ fontSize: 12, color: '#94a3b8' }}>لا توجد خانات حرة</span>}
          </div>
          {canManage && (
            <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginTop: 10, alignItems: 'center' }}>
              {!department && <select value={f.department_id} onChange={set('department_id')} style={inp} data-testid="free-slot-dept"><option value="">القسم</option>{deps.map((d: any) => <option key={d.id} value={d.id}>{d.name}</option>)}</select>}
              <select value={f.level} onChange={set('level')} style={inp} data-testid="free-slot-level">{[1, 2, 3, 4, 5, 6, 7, 8].map((n) => <option key={n} value={n}>م{n}</option>)}</select>
              <input value={f.section} onChange={set('section')} placeholder="الشعبة" style={{ ...inp, width: 64 }} data-testid="free-slot-section" />
              <select value={f.day} onChange={set('day')} style={inp} data-testid="free-slot-day"><option value="">اليوم</option>{ORDER.filter((d) => days.includes(d)).map((d) => <option key={d} value={d}>{d}</option>)}</select>
              <select value={f.slot_number} onChange={set('slot_number')} style={inp} data-testid="free-slot-period"><option value="">الفترة</option>{timeSlots.map((t: any) => <option key={t.slot_number} value={t.slot_number}>{t.slot_number} ({t.start_time}-{t.end_time})</option>)}</select>
              <input value={f.title} onChange={set('title')} placeholder="العنوان: نشاط، مكتبة…" style={{ ...inp, width: 160 }} data-testid="free-slot-title" />
              <input value={f.note} onChange={set('note')} placeholder="المشرف / المكان (اختياري)" style={{ ...inp, width: 170 }} data-testid="free-slot-note" />
              <button disabled={!ok} onClick={add} style={{ padding: '7px 14px', borderRadius: 999, border: 'none', background: '#64748b', color: '#fff', fontWeight: 800, fontSize: 12.5, cursor: 'pointer', opacity: ok ? 1 : 0.45 }} data-testid="free-slot-add-btn">إضافة</button>
              {!!err && <span style={{ color: '#b91c1c', fontSize: 12 }} data-testid="free-slot-error">{err}</span>}
            </div>
          )}
        </div>
      )}
    </div>
  );
};
