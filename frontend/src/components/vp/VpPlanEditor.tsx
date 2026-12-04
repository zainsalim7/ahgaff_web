import React, { useEffect, useMemo, useState } from 'react';
import api from '../../services/api';
import { Badge, btn, card, inp, lbl, td, th } from '../corr/CorrUI';
import { errOf, sColor, vp } from './vpUi';

const DAYS = ['الإثنين', 'الثلاثاء', 'الأربعاء', 'الخميس', 'الجمعة', 'السبت', 'الأحد'];
const uid = () => Math.random().toString(36).slice(2, 12);
type Slot = { id: string; weekday?: number; date?: string; start: string; minutes: number; studio_id: string };
type Period = { id: string; name: string; date_from: string; date_to: string; slots: Slot[]; singles: Slot[]; skip: string[] };
const newPeriod = (): Period => ({ id: uid(), name: '', date_from: '', date_to: '', slots: [], singles: [], skip: [] });

const SlotRow = ({ s, single, studios, onChange, onDel, testID }: { s: Slot; single: boolean; studios: any[]; onChange: (x: Slot) => void; onDel: () => void; testID: string }) => (
  <div style={{ display: 'flex', gap: 6, alignItems: 'center', flexWrap: 'wrap', padding: '4px 0' }} data-testid={testID}>
    {single ? <input type="date" style={{ ...inp, width: 150 }} value={s.date || ''} onChange={(e) => onChange({ ...s, date: e.target.value })} data-testid={`${testID}-date`} />
      : <select style={{ ...inp, width: 120 }} value={s.weekday ?? 0} onChange={(e) => onChange({ ...s, weekday: +e.target.value })} data-testid={`${testID}-day`}>{DAYS.map((d, i) => <option key={i} value={i}>{d}</option>)}</select>}
    <input type="time" style={{ ...inp, width: 110 }} value={s.start} onChange={(e) => onChange({ ...s, start: e.target.value })} data-testid={`${testID}-start`} />
    <input type="number" style={{ ...inp, width: 90 }} value={s.minutes} onChange={(e) => onChange({ ...s, minutes: +e.target.value })} data-testid={`${testID}-min`} /><span style={{ fontSize: 12 }}>دقيقة</span>
    <select style={{ ...inp, width: 150 }} value={s.studio_id} onChange={(e) => onChange({ ...s, studio_id: e.target.value })} data-testid={`${testID}-studio`}>
      <option value="">— الأستوديو —</option>{studios.map((z) => <option key={z.id} value={z.id}>{z.name}</option>)}</select>
    <button onClick={onDel} style={btn('#fee2e2', { color: '#b91c1c', padding: '4px 10px' })} data-testid={`${testID}-del`}>حذف</button>
  </div>
);

const PeriodCard = ({ p, i, studios, onChange, onDel }: { p: Period; i: number; studios: any[]; onChange: (x: Period) => void; onDel: () => void }) => {
  const add = (k: 'slots' | 'singles') => onChange({ ...p, [k]: [...p[k], { id: uid(), weekday: 6, date: p.date_from, start: '10:00', minutes: 60, studio_id: studios[0]?.id || '' }] });
  const upd = (k: 'slots' | 'singles', j: number, x: Slot) => onChange({ ...p, [k]: p[k].map((y, n) => (n === j ? x : y)) });
  const del = (k: 'slots' | 'singles', j: number) => onChange({ ...p, [k]: p[k].filter((_, n) => n !== j) });
  return (
    <div style={{ ...card, borderColor: '#c7d2fe' }} data-testid={`vp-pl-period-${i}`}>
      <div style={{ display: 'flex', gap: 8, alignItems: 'flex-end', flexWrap: 'wrap' }}>
        <div><span style={lbl}>اسم الفترة (اختياري)</span><input style={{ ...inp, width: 180 }} value={p.name} onChange={(e) => onChange({ ...p, name: e.target.value })} data-testid={`vp-pl-period-${i}-name`} /></div>
        <div><span style={lbl}>من</span><input type="date" style={{ ...inp, width: 150 }} value={p.date_from} onChange={(e) => onChange({ ...p, date_from: e.target.value })} data-testid={`vp-pl-period-${i}-from`} /></div>
        <div><span style={lbl}>إلى</span><input type="date" style={{ ...inp, width: 150 }} value={p.date_to} onChange={(e) => onChange({ ...p, date_to: e.target.value })} data-testid={`vp-pl-period-${i}-to`} /></div>
        <span style={{ flex: 1 }} />
        <button onClick={onDel} style={btn('#fee2e2', { color: '#b91c1c' })} data-testid={`vp-pl-period-${i}-del`}>حذف الفترة</button>
      </div>
      <div style={{ marginTop: 8 }}><b style={{ fontSize: 12.5 }}>حصص أسبوعية</b>
        {p.slots.map((s, j) => <SlotRow key={s.id} s={s} single={false} studios={studios} onChange={(x) => upd('slots', j, x)} onDel={() => del('slots', j)} testID={`vp-pl-p${i}-slot-${j}`} />)}
        <button onClick={() => add('slots')} style={btn('#eef2ff', { color: '#3730a3', marginTop: 4 })} data-testid={`vp-pl-p${i}-add-slot`}>+ حصة أسبوعية</button></div>
      <div style={{ marginTop: 8 }}><b style={{ fontSize: 12.5 }}>مواعيد مفردة</b>
        {p.singles.map((s, j) => <SlotRow key={s.id} s={s} single studios={studios} onChange={(x) => upd('singles', j, x)} onDel={() => del('singles', j)} testID={`vp-pl-p${i}-single-${j}`} />)}
        <button onClick={() => add('singles')} style={btn('#eef2ff', { color: '#3730a3', marginTop: 4 })} data-testid={`vp-pl-p${i}-add-single`}>+ موعد مفرد</button></div>
    </div>
  );
};

/** محرر برنامج التصوير لعقد واحد: فترات حرة + معاينة التعارضات + حفظ */
export const VpPlanEditor = ({ cid, settings, onSaved }: { cid: string; settings: any; onSaved?: () => void }) => {
  const [d, setD] = useState<any>(null); const [periods, setPeriods] = useState<Period[]>([]);
  const [pv, setPv] = useState<any>(null); const [msg, setMsg] = useState<{ ok: boolean; t: string } | null>(null); const [busy, setBusy] = useState(false);
  const studios = (settings?.studios || []).filter((s: any) => s.is_active !== false);
  const load = () => api.get(vp(`/contracts/${cid}/plan`)).then((r) => {
    setD(r.data); setPv(null);
    setPeriods((r.data.plan?.periods || []).map((p: any) => ({ ...newPeriod(), ...p, singles: (p.singles || []).map((s: any) => ({ ...s })), slots: p.slots || [], skip: p.skip || [] })));
  }).catch((e) => setMsg({ ok: false, t: errOf(e) }));
  useEffect(() => { setMsg(null); load(); }, [cid]); // eslint-disable-line
  const body = useMemo(() => ({ periods }), [periods]);
  const preview = async () => { setMsg(null); setBusy(true); try { setPv((await api.post(vp(`/contracts/${cid}/plan/preview`), body)).data); } catch (e) { setMsg({ ok: false, t: errOf(e) }); } finally { setBusy(false); } };
  const save = async () => { setMsg(null); setBusy(true); try { const r = await api.put(vp(`/contracts/${cid}/plan`), body); setMsg({ ok: true, t: r.data.message }); await load(); onSaved?.(); } catch (e) { setMsg({ ok: false, t: errOf(e) }); } finally { setBusy(false); } };
  const toggleSkip = (o: any) => { setPeriods(periods.map((p) => (p.id !== o.period_id ? p : { ...p, skip: p.skip.includes(o.key) ? p.skip.filter((k) => k !== o.key) : [...p.skip, o.key] }))); setPv(null); };
  const setP = (i: number, x: Period) => { setPeriods(periods.map((p, n) => (n === i ? x : p))); setPv(null); };
  if (!d) return <div style={{ color: '#94a3b8' }}>{msg?.t || 'جاري التحميل…'}</div>;
  const c = d.contract; const upcoming = d.sessions.filter((s: any) => ['requested', 'confirmed'].includes(s.status));
  return (
    <div data-testid="vp-plan-editor">
      <div style={{ ...card, display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap' }}>
        <b>{c.teacher_name}</b><span>· {c.course_name}</span><span style={{ fontSize: 12, color: '#64748b' }}>{c.ref_no}</span>
        <span style={{ flex: 1 }} /><Badge text={`${upcoming.length} موعد قادم`} color="#4f46e5" testID="vp-pl-upcoming" />
      </div>
      {!d.can_plan && <div style={{ ...card, color: '#b45309', fontWeight: 700 }} data-testid="vp-pl-locked">برنامج التصوير بعد موافقة المدرس على العقد فقط.</div>}
      {msg && <div style={{ ...card, color: msg.ok ? '#166534' : '#b91c1c', fontWeight: 700 }} data-testid="vp-pl-msg">{msg.t}</div>}
      {periods.map((p, i) => <PeriodCard key={p.id} p={p} i={i} studios={studios} onChange={(x) => setP(i, x)} onDel={() => { setPeriods(periods.filter((_, n) => n !== i)); setPv(null); }} />)}
      {d.can_plan && <div style={{ display: 'flex', gap: 8, marginBottom: 12 }}>
        <button onClick={() => { setPeriods([...periods, newPeriod()]); setPv(null); }} style={btn('#eef2ff', { color: '#3730a3' })} data-testid="vp-pl-add-period">+ فترة</button>
        <span style={{ flex: 1 }} />
        <button onClick={preview} disabled={busy} style={btn('#0891b2')} data-testid="vp-pl-preview">معاينة المواعيد</button>
        <button onClick={save} disabled={busy || !pv || pv.summary.conflicts > 0} style={btn('#16a34a', { opacity: !pv || pv.summary.conflicts > 0 ? 0.5 : 1 })} data-testid="vp-pl-save">حفظ البرنامج</button>
      </div>}
      {pv && <div style={card} data-testid="vp-pl-preview-box">
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginBottom: 8, fontSize: 12.5 }}>
          <Badge text={`${pv.summary.total} موعد`} color="#4f46e5" /><Badge text={`${pv.summary.conflicts} متعارض`} color={pv.summary.conflicts ? '#b91c1c' : '#16a34a'} testID="vp-pl-conflicts" />
          <Badge text={`${pv.summary.keep} باقٍ كما هو`} color="#0891b2" /><Badge text={`${pv.summary.remove} سيُلغى`} color="#94a3b8" /><Badge text={`${pv.summary.skipped} مستبعد`} color="#64748b" />{!!pv.summary.done && <Badge text={`${pv.summary.done} منفَّذ`} color="#7c3aed" testID="vp-pl-done" />}
        </div>
        {pv.summary.conflicts > 0 && <div style={{ fontSize: 12, color: '#b91c1c', marginBottom: 6 }}>عدّل الوقت أو الأستوديو، أو استبعد المواعيد المتعارضة ثم أعد المعاينة.</div>}
        <div style={{ overflowX: 'auto', maxHeight: 380 }}><table style={{ width: '100%', borderCollapse: 'collapse' }}>
          <thead><tr>{['التاريخ', 'اليوم', 'الوقت', 'الأستوديو', 'الحالة', ''].map((h) => <th key={h} style={th}>{h}</th>)}</tr></thead>
          <tbody>{pv.items.map((o: any, k: number) => (
            <tr key={k} style={{ background: o.conflict ? '#fef2f2' : o.skipped || o.past ? '#f8fafc' : undefined }} data-testid={`vp-pl-occ-${k}`}>
              <td style={td}>{o.date}</td><td style={td}>{o.weekday_ar}</td><td style={td} dir="ltr">{o.start}–{o.end}</td><td style={td}>{o.studio_name}</td>
              <td style={{ ...td, color: o.conflict ? '#b91c1c' : '#475569', fontWeight: o.conflict ? 800 : 500 }}>{o.done ? '✓ منفَّذ (بدأت مراحله)' : o.past ? 'مضى (لا يُنشأ)' : o.skipped ? 'مستبعد' : o.conflict || '✓'}</td>
              <td style={td}>{!o.past && <button onClick={() => toggleSkip(o)} style={btn('#f1f5f9', { color: '#0f2440', padding: '3px 10px' })} data-testid={`vp-pl-skip-${k}`}>{o.skipped ? 'إرجاع' : 'استبعاد'}</button>}</td>
            </tr>))}</tbody>
        </table></div>
      </div>}
      {d.sessions.length > 0 && <details style={card} data-testid="vp-pl-sessions"><summary style={{ cursor: 'pointer', fontWeight: 800 }}>مواعيد البرنامج ({d.sessions.length})</summary>
        <table style={{ width: '100%', borderCollapse: 'collapse', marginTop: 6 }}><tbody>{d.sessions.map((s: any) => (
          <tr key={s.id}><td style={td}>{s.date}</td><td style={td} dir="ltr">{s.start}–{s.end}</td><td style={td}>م{s.lecture_no}: {s.lecture_title || <span style={{ color: '#b45309' }}>بلا عنوان</span>}</td>
            <td style={td}>{s.teacher_ready ? '✋ جاهز' : ''}</td><td style={td}><Badge text={s.status_ar} color={sColor(settings, s.status)} /></td></tr>))}</tbody></table>
      </details>}
    </div>
  );
};
