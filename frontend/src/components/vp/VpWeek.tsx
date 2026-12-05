import React, { useMemo, useState } from 'react';
import { Badge, Modal, btn, card, inp, lbl } from '../corr/CorrUI';

export const WD = ['الإثنين', 'الثلاثاء', 'الأربعاء', 'الخميس', 'الجمعة', 'السبت', 'الأحد'];
export const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
export const addDays = (s: string, n: number) => { const d = new Date(`${s}T12:00:00`); d.setDate(d.getDate() + n); return iso(d); };
export const satOf = (d: Date) => { const x = new Date(d); x.setDate(x.getDate() - ((x.getDay() + 1) % 7)); return iso(x); };
export const pyWd = (s: string) => (new Date(`${s}T12:00:00`).getDay() + 6) % 7;
const m = (t: string) => { const [h, mm] = (t || '0:0').split(':').map(Number); return h * 60 + (mm || 0); };
export const hhmm = (x: number) => `${String(Math.floor(x / 60)).padStart(2, '0')}:${String(x % 60).padStart(2, '0')}`;
const PX = 0.9;
const COL: Record<string, string> = { requested: '#f59e0b', confirmed: '#4f46e5', cancelled: '#94a3b8' };

type Blk = { key: string; s: number; e: number; kind: 'lec' | 'tpl' | 'ses'; data: any };
const lanes = (bs: Blk[]) => {
  const sorted = [...bs].sort((a, b) => a.s - b.s); const end: number[] = []; const out: { b: Blk; lane: number }[] = [];
  sorted.forEach((b) => { let l = end.findIndex((x) => x <= b.s); if (l < 0) { l = end.length; end.push(0); } end[l] = b.e; out.push({ b, lane: l }); });
  return { out, n: Math.max(1, end.length) };
};

export const WeekGrid = ({ start, items, lectures, template, selTid, studios, onEmpty, onSession, onTemplate }: any) => {
  const days = Array.from({ length: 7 }, (_, i) => addDays(start, i));
  const sName = (id: string) => studios.find((z: any) => z.id === id)?.name || '';
  const lecAll = Object.values(lectures || {}).flat() as any[];
  const all = [...items.map((x: any) => m(x.start)), ...template.map((x: any) => m(x.start)), ...lecAll.map((x: any) => m(x.start))];
  const h0 = Math.min(7, ...all.map((x: number) => Math.floor(x / 60))); const h1 = Math.max(22, ...[...items, ...lecAll].map((x: any) => Math.ceil(m(x.end) / 60)));
  const H = (h1 - h0) * 60 * PX; const today = iso(new Date());
  return (
    <div style={{ ...card, padding: 0, overflowX: 'auto' }} data-testid="vp-week-grid">
      <div style={{ display: 'grid', gridTemplateColumns: `56px repeat(7, minmax(130px, 1fr))`, minWidth: 980 }}>
        <div />
        {days.map((d) => <div key={d} style={{ padding: '8px 4px', textAlign: 'center', fontWeight: 800, fontSize: 12.5, background: d === today ? '#eef2ff' : '#f8fafc', borderBottom: '1px solid #e3e7ee' }}>{WD[pyWd(d)]}<div style={{ fontWeight: 500, fontSize: 11, color: '#64748b' }}>{d.slice(5).replace('-', '/')}</div></div>)}
        <div style={{ position: 'relative', height: H }}>{Array.from({ length: h1 - h0 }, (_, i) => <div key={i} style={{ position: 'absolute', top: i * 60 * PX - 6, insetInlineStart: 6, fontSize: 10.5, color: '#94a3b8' }} dir="ltr">{hhmm((h0 + i) * 60)}</div>)}</div>
        {days.map((d) => {
          const wd = pyWd(d);
          const ses: Blk[] = items.filter((x: any) => x.date === d).map((x: any) => ({ key: x.id, s: m(x.start), e: m(x.end), kind: 'ses', data: x }));
          const lec: Blk[] = (lectures?.[d] || []).map((x: any, i: number) => ({ key: `l${i}`, s: m(x.start), e: m(x.end), kind: 'lec', data: x }));
          const tpl: Blk[] = d < today ? [] : template.filter((t: any) => t.weekday === wd && !items.some((x: any) => x.date === d && x.teacher_id === selTid && x.start === t.start && x.status !== 'cancelled'))
            .map((t: any) => ({ key: `t${t.id}`, s: m(t.start), e: m(t.start) + t.minutes, kind: 'tpl', data: t }));
          const { out, n } = lanes([...lec, ...tpl, ...ses]);
          return (
            <div key={d} data-testid={`vp-week-day-${d}`} onClick={(e) => { if (e.target !== e.currentTarget) return; const y = e.nativeEvent.offsetY; onEmpty(d, hhmm(Math.round((h0 * 60 + y / PX) / 15) * 15)); }}
              style={{ position: 'relative', height: H, borderInlineStart: '1px solid #eef0f3', cursor: selTid ? 'copy' : 'default', backgroundImage: `repeating-linear-gradient(to bottom, #f1f5f9 0, #f1f5f9 1px, transparent 1px, transparent ${60 * PX}px)` }}>
              {out.map(({ b, lane }) => {
                const st: React.CSSProperties = { position: 'absolute', top: (b.s - h0 * 60) * PX, height: Math.max(18, (b.e - b.s) * PX - 2), insetInlineStart: `${(lane / n) * 100}%`, width: `calc(${100 / n}% - 3px)`, borderRadius: 7, padding: '2px 5px', fontSize: 10.5, overflow: 'hidden', lineHeight: 1.3 };
                if (b.kind === 'lec') return <div key={b.key} style={{ ...st, background: '#e2e8f0', color: '#334155', pointerEvents: 'none' }} title={`${b.data.name} ${b.data.start}–${b.data.end}`} data-testid={`vp-week-lec-${d}-${b.key}`}>📚 {b.data.name}<div dir="ltr">{b.data.start}–{b.data.end}</div></div>;
                if (b.kind === 'tpl') return <div key={b.key} onClick={() => onTemplate(b.data)} style={{ ...st, border: '2px dashed #7c3aed', background: '#f5f3ff', color: '#5b21b6', cursor: 'pointer' }} data-testid={`vp-week-tpl-${d}-${b.data.id}`}>🔁 حصة أسبوعية<div>{sName(b.data.studio_id)}</div></div>;
                const x = b.data; const mine = !selTid || x.teacher_id === selTid; const c = COL[x.status] || '#16a34a';
                return <div key={b.key} onClick={() => onSession(x)} style={{ ...st, background: x.status === 'cancelled' ? '#f1f5f9' : c, color: x.status === 'cancelled' ? '#64748b' : '#fff', opacity: mine ? 1 : 0.35, cursor: 'pointer', textDecoration: x.status === 'cancelled' ? 'line-through' : 'none' }} title={`${x.teacher_name} — ${x.course_name}\n${x.start}–${x.end} · ${sName(x.studio_id)} · ${x.status_ar}`} data-testid={`vp-week-s-${x.id}`}>
                  <b>{x.teacher_name}</b><div>{x.course_name}</div><div dir="ltr">{x.start}–{x.end}</div><div>{sName(x.studio_id)}{x.by_teacher_cancel ? ' · اعتذر' : ''}{x.teacher_ready ? ' ✋' : ''}</div></div>;
              })}
            </div>);
        })}
      </div>
    </div>
  );
};

export const AddSlotModal = ({ at, studios, maxMin, onClose, onSave }: any) => {
  const [f, setF] = useState({ kind: 'weekly', start: at.time, minutes: 60, studio_id: studios[0]?.id || '' });
  const [busy, setBusy] = useState(false);
  return (
    <Modal title={`➕ حصة تصوير — ${WD[pyWd(at.date)]} ${at.date}`} onClose={onClose} testID="vp-week-add-modal">
      <div style={{ display: 'flex', gap: 8, marginBottom: 10 }}>
        {[['weekly', `🔁 أسبوعية (كل ${WD[pyWd(at.date)]})`], ['single', `📌 مرة واحدة (${at.date})`]].map(([k, t]) =>
          <button key={k} onClick={() => setF({ ...f, kind: k })} style={btn(f.kind === k ? '#4f46e5' : '#f1f5f9', { color: f.kind === k ? '#fff' : '#0f2440', flex: 1 })} data-testid={`vp-week-add-${k}`}>{t}</button>)}
      </div>
      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
        <div><span style={lbl}>الوقت</span><input type="time" style={{ ...inp, width: 120 }} value={f.start} onChange={(e) => setF({ ...f, start: e.target.value })} data-testid="vp-week-add-start" /></div>
        <div><span style={lbl}>المدة (دقيقة)</span><input type="number" min={5} max={maxMin} style={{ ...inp, width: 100 }} value={f.minutes} onChange={(e) => setF({ ...f, minutes: +e.target.value })} data-testid="vp-week-add-min" /></div>
        <div style={{ flex: 1, minWidth: 160 }}><span style={lbl}>الأستوديو</span><select style={inp} value={f.studio_id} onChange={(e) => setF({ ...f, studio_id: e.target.value })} data-testid="vp-week-add-studio">{studios.map((z: any) => <option key={z.id} value={z.id}>{z.name}</option>)}</select></div>
      </div>
      <div style={{ fontSize: 11.5, color: '#64748b', margin: '8px 0' }}>{f.kind === 'weekly' ? 'تُضاف إلى الحصص الأسبوعية، ثم اضغط «توليد واعتماد» لفترة تحددها.' : 'يُعتمد الموعد فوراً إن لم يكن عليه اعتراض، ويصل المدرس إشعار.'}</div>
      <button disabled={busy || !f.studio_id || !f.start} onClick={async () => { setBusy(true); try { await onSave(f); } finally { setBusy(false); } }} style={btn('#16a34a', { width: '100%' })} data-testid="vp-week-add-save">{f.kind === 'weekly' ? 'إضافة الحصة الأسبوعية' : 'اعتماد الموعد'}</button>
    </Modal>
  );
};

export const TemplateBar = ({ template, studios, onDel }: any) => {
  const sorted = useMemo(() => [...template].sort((a: any, b: any) => ((a.weekday + 2) % 7) - ((b.weekday + 2) % 7) || a.start.localeCompare(b.start)), [template]);
  return (
    <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center' }} data-testid="vp-week-template">
      <b style={{ fontSize: 12.5 }}>🔁 الحصص الأسبوعية:</b>
      {sorted.length === 0 ? <span style={{ fontSize: 12, color: '#64748b' }}>لا توجد — اضغط خانة فارغة في الشبكة لإضافة حصة</span> : sorted.map((t: any) => (
        <span key={t.id} style={{ display: 'inline-flex', gap: 6, alignItems: 'center', background: '#f5f3ff', border: '1px dashed #7c3aed', borderRadius: 999, padding: '3px 10px', fontSize: 12 }} data-testid={`vp-week-tpl-chip-${t.id}`}>
          {WD[t.weekday]} <span dir="ltr">{t.start}</span> · {t.minutes}د · {studios.find((z: any) => z.id === t.studio_id)?.name}
          <button onClick={() => onDel(t)} style={{ border: 0, background: 'transparent', color: '#b91c1c', cursor: 'pointer', fontWeight: 800 }} data-testid={`vp-week-tpl-del-${t.id}`}>✕</button></span>))}
    </div>
  );
};

export const Conflicts = ({ list, onClose }: any) => (
  <div style={{ ...card, borderColor: '#fecaca', background: '#fff7f7' }} data-testid="vp-week-conflicts">
    <div style={{ display: 'flex', alignItems: 'center' }}><b style={{ color: '#b91c1c' }}>⛔ لم يتم التوليد — {list.length} اعتراض. عدّل الحصة (الوقت أو الأستوديو) ثم أعد المحاولة:</b><span style={{ flex: 1 }} /><button onClick={onClose} style={btn('#f1f5f9', { color: '#0f2440', padding: '2px 10px' })} data-testid="vp-week-conflicts-close">إغلاق</button></div>
    {list.slice(0, 30).map((o: any, i: number) => <div key={i} style={{ fontSize: 12.5, marginTop: 4 }} data-testid={`vp-week-conflict-${i}`}>{o.weekday_ar} {o.date} <span dir="ltr">{o.start}–{o.end}</span> · {o.studio_name} — <b>{o.conflict}</b></div>)}
  </div>
);

export const SessionInfo = ({ s, studios, canDelete, onDelete, onPick, onClose }: any) => (
  <Modal title={`🎬 ${s.teacher_name}`} onClose={onClose} testID="vp-week-s-modal">
    <div style={{ fontSize: 13, lineHeight: 2 }}>
      <div>{s.course_name} · م{s.lecture_no} {s.lecture_title}</div>
      <div>{WD[pyWd(s.date)]} {s.date} · <span dir="ltr">{s.start}–{s.end}</span> · {studios.find((z: any) => z.id === s.studio_id)?.name || '—'}</div>
      <div><Badge text={s.status_ar} color={COL[s.status] || '#16a34a'} />{s.by_teacher_cancel && <Badge text="اعتذر المدرس" color="#b91c1c" />}{s.teacher_ready && <Badge text="✋ جاهز" color="#16a34a" />}</div>
    </div>
    <div style={{ display: 'flex', gap: 8, marginTop: 10 }}>
      {onPick && <button onClick={onPick} style={btn('#4f46e5')} data-testid="vp-week-s-pick">عرض برنامج هذا المدرس</button>}
      {canDelete && <button onClick={onDelete} style={btn('#fee2e2', { color: '#b91c1c' })} data-testid="vp-week-s-del">🗑 حذف هذا الموعد</button>}
    </div>
  </Modal>
);
