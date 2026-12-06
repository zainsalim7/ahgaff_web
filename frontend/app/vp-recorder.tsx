import React, { useCallback, useEffect, useRef, useState } from 'react';
import { useLocalSearchParams } from 'expo-router';
import api from '../src/services/api';
import { CorrPage, Badge, btn, card, inp, lbl, td, th } from '../src/components/corr/CorrUI';
import { errOf, vp } from '../src/components/vp/vpUi';

type Ev = { id: string; type: 'cut' | 'mark'; press: number; at: number; end: number | null; reason: string; note: string; by?: string };
const BY: Record<string, string> = { teacher: '👨‍🏫 المدرس', remote: '🎛️ الريموت' };
const KEYS = ['PageDown', 'PageUp', 'ArrowRight', 'ArrowLeft', 'ArrowDown', 'ArrowUp', 'b', 'B', '.'];
const beep = () => { try { const a = new (window as any).AudioContext(); const o = a.createOscillator(); o.frequency.value = 880; o.connect(a.destination); o.start(); setTimeout(() => { o.stop(); a.close(); }, 250); } catch { /* */ } };
type File = { no: number; events: Ev[]; dur?: number | null };
const uid = () => Math.random().toString(36).slice(2, 10);
const fmt = (s: number | null | undefined) => { if (s == null) return '—'; const v = Math.max(0, Math.round(s)); const h = Math.floor(v / 3600), m = Math.floor((v % 3600) / 60), x = v % 60; return `${h ? `${h}:` : ''}${String(m).padStart(2, '0')}:${String(x).padStart(2, '0')}`; };
const parse = (t: string) => { const p = t.trim().split(':').map(Number); if (p.some(isNaN)) return null; return p.reduce((a, b) => a * 60 + b, 0); };
const big = (bg: string) => btn(bg, { fontSize: 18, padding: '18px 22px', minWidth: 150, borderRadius: 14 });

const TimeInput = ({ v, onSet, testID }: { v: number | null; onSet: (x: number | null) => void; testID: string }) => {
  const [t, setT] = useState(fmt(v)); useEffect(() => setT(fmt(v)), [v]);
  return <input style={{ ...inp, width: 90, direction: 'ltr' }} value={t} onChange={(e) => setT(e.target.value)} onBlur={() => { const x = t.trim() === '—' || !t.trim() ? null : parse(t); onSet(x); }} data-testid={testID} />;
};

const secs = (x: number) => `${Math.floor(x / 60)} د ${x % 60} ث`;
const H_AR: Record<string, string> = { sent: '⏳ بانتظار استلام المونتاج', received: '🎞️ قيد المونتاج (استلمه المونتاج)', editing: '🎞️ قيد المونتاج', done: '✓ تم المونتاج' };

/** مهام المصور بعد الإنهاء: ✓ تم التصوير (بالمدة الفعلية) ← رفع للسحابة أو تسليم مباشر ← بانتظار المونتاج */
const Tasks = ({ d, files, id, reload, setMsg }: any) => {
  const st = d.session.status; const h = d.handoff; const n = d.net;
  const [min, setMin] = useState<any>(n?.net_minutes || ''); const [ho, setHo] = useState({ mode: '', link: '', files_count: 0, note: '' });
  const go = async (fn: () => Promise<any>, ok: string) => { try { await fn(); setMsg({ ok: true, t: ok }); reload(); } catch (e) { setMsg({ ok: false, t: errOf(e) }); } };
  const box = { ...card, borderColor: '#bbf7d0', background: '#f0fdf4' };
  if (st === 'confirmed') return (
    <div style={box} data-testid="vp-rec-task-filmed">
      <b>١) تم التصوير</b>
      {n ? <div style={{ fontSize: 13, margin: '6px 0' }} data-testid="vp-rec-net">مدة التسجيل {secs(n.total_sec)} − الانقطاعات {secs(n.cuts_sec)} = <b>المدة الفعلية {secs(n.net_sec)}</b></div>
        : <div style={{ fontSize: 12, color: '#64748b', margin: '6px 0' }}>اكتب المدة الفعلية يدوياً</div>}
      <div style={{ display: 'flex', gap: 8, alignItems: 'flex-end', flexWrap: 'wrap' }}>
        <div><span style={lbl}>المدة الفعلية (دقيقة) — تُحتسب من ساعات العقد</span><input type="number" min={1} style={{ ...inp, width: 160 }} value={min} onChange={(e) => setMin(e.target.value)} data-testid="vp-rec-actual" /></div>
        <button disabled={!min} onClick={() => go(() => api.post(vp(`/sessions/${id}/filmed`), { actual_minutes: +min }), 'تم التصوير ✓ — الآن: رفع للسحابة أو تسليم مباشر')} style={btn('#16a34a', { fontSize: 16, padding: '12px 22px' })} data-testid="vp-rec-filmed-btn">✓ تم التصوير</button>
      </div>
    </div>);
  if (!h || h.status === 'returned') return (
    <div style={box} data-testid="vp-rec-task-handoff">
      <b>٢) تسليم للمونتاج</b>{h?.status === 'returned' && <div style={{ color: '#b91c1c', fontSize: 13, marginTop: 4 }} data-testid="vp-rec-returned">أعاده المونتاج: {h.return_reason}</div>}
      <div style={{ display: 'flex', gap: 10, margin: '8px 0' }}>
        {[['cloud', '☁️ تم الرفع للسحابة'], ['direct', '🤝 تسليم مباشر']].map(([k, t]) => <button key={k} onClick={() => setHo({ ...ho, mode: k })} style={btn(ho.mode === k ? '#0891b2' : '#fff', { color: ho.mode === k ? '#fff' : '#0f2440', border: '1px solid #67e8f9', fontSize: 15, padding: '12px 18px', flex: 1 })} data-testid={`vp-rec-mode-${k}`}>{t}</button>)}
      </div>
      {!!ho.mode && <div style={{ display: 'flex', gap: 8, alignItems: 'flex-end', flexWrap: 'wrap' }}>
        {ho.mode === 'cloud' && <div style={{ flex: 2, minWidth: 220 }}><span style={lbl}>رابط السحابة (اختياري)</span><input style={inp} value={ho.link} onChange={(e) => setHo({ ...ho, link: e.target.value })} data-testid="vp-rec-ho-link" /></div>}
        <div><span style={lbl}>عدد الملفات</span><input type="number" style={{ ...inp, width: 90 }} value={ho.files_count || files.length} onChange={(e) => setHo({ ...ho, files_count: +e.target.value })} data-testid="vp-rec-ho-files" /></div>
        <div style={{ flex: 2, minWidth: 220 }}><span style={lbl}>ملاحظات للمونتاج</span><input style={inp} value={ho.note} onChange={(e) => setHo({ ...ho, note: e.target.value })} data-testid="vp-rec-ho-note" /></div>
        <button onClick={() => go(() => api.post(vp(`/sessions/${id}/handoff`), { ...ho, files_count: ho.files_count || files.length }), 'سُلِّم للمونتاج مع سجل الانقطاعات — بانتظار الاستلام')} style={btn('#0891b2')} data-testid="vp-rec-ho-send">تسليم للمونتاج</button>
      </div>}
    </div>);
  return <div style={{ ...box, fontWeight: 800, fontSize: 15 }} data-testid="vp-rec-task-wait">{H_AR[h.status] || h.status_ar}<div style={{ fontSize: 12, fontWeight: 500, color: '#64748b' }}>{h.mode === 'direct' ? '🤝 تسليم مباشر' : '☁️ سحابة'}{h.link ? ` · ${h.link}` : ''} · {h.files_count} ملف — مرحلة المونتاج يحدّثها قسم المونتاج</div></div>;
};

/** 🎥 تصوير جارٍ — موظف الأستوديو يسجّل الانقطاعات والعلامات بالضغط (مع إرجاع تلقائي) ثم يسلّم للمونتاج */
export default function VpRecorder() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const [d, setD] = useState<any>(null); const [files, setFiles] = useState<File[]>([{ no: 1, events: [] }]); const [offset, setOffset] = useState(0);
  const [cur, setCur] = useState(0); const [run, setRun] = useState(false); const [t0, setT0] = useState(0); const [now, setNow] = useState(Date.now());
  const [openCut, setOpenCut] = useState(''); const [last, setLast] = useState(''); const [msg, setMsg] = useState<{ ok: boolean; t: string } | null>(null);
  const saveT = useRef<any>(null);
  const reload = () => api.get(vp(`/sessions/${id}/rec`)).then((r) => setD(r.data)).catch(() => {});
  useEffect(() => { api.get(vp(`/sessions/${id}/rec`)).then((r) => { setD(r.data); setFiles(r.data.rec.files?.length ? r.data.rec.files : [{ no: 1, events: [] }]); setOffset(r.data.rec.offset || 0); setCur(Math.max(0, (r.data.rec.files?.length || 1) - 1)); if (!r.data.lock?.recording) { if (r.data.screen_code) { setCode(r.data.screen_code); localStorage.setItem('vp_rec_screen', r.data.screen_code); } else { const prev = localStorage.getItem('vp_rec_screen'); if (prev) pair(prev, true); } } }).catch((e) => setMsg({ ok: false, t: errOf(e) })); }, [id]);
  useEffect(() => { if (!run) return; const t = setInterval(() => setNow(Date.now()), 250); return () => clearInterval(t); }, [run]);
  const el = run ? (now - t0) / 1000 : 0; const rw = d?.settings?.rewind_sec ?? 10;
  const persist = useCallback((fs: File[], off = offset) => { clearTimeout(saveT.current); saveT.current = setTimeout(() => api.put(vp(`/sessions/${id}/rec`), { files: fs, offset: off }).catch((e) => setMsg({ ok: false, t: errOf(e) })), 400); }, [id, offset]);
  const setF = (fs: File[]) => { setFiles(fs); persist(fs); };
  const mutate = (fi: number, fn: (evs: Ev[]) => Ev[]) => setF(files.map((f, i) => (i === fi ? { ...f, events: fn(f.events) } : f)));
  const e0 = () => (Date.now() - t0) / 1000;
  const start = (lag = 0) => {
    if (files[cur]?.events.length) { const fs = [...files, { no: files.length + 1, events: [] }]; setF(fs); setCur(fs.length - 1); setLast(''); }
    setT0(Date.now() - lag * 1000); setNow(Date.now()); setRun(true); setMsg(null);
  };
  const cut = (p = e0(), by = '') => { const ev: Ev = { id: uid(), type: 'cut', press: p, at: Math.max(0, p - rw), end: null, reason: '', note: '', by }; mutate(cur, (x) => [...x, ev]); setOpenCut(ev.id); setLast(ev.id); };
  const resume = (p = e0()) => { mutate(cur, (x) => x.map((e) => (e.id === openCut ? { ...e, end: Math.max(e.at, p) } : e))); setOpenCut(''); };
  const [code, setCode] = useState(''); const [alert, setAlert0] = useState(''); const alertT = useRef<any>(null);
  const setAlert = (t: string) => { clearTimeout(alertT.current); setAlert0(t); if (t) alertT.current = setTimeout(() => setAlert0(''), 4000); };
  const act = useRef<any>({}); act.current = { run, openCut, cut, resume, e0, file: files[cur]?.no || 1, ended: !!d?.lock?.recording, start };
  const apply = (action: string, p: number, by: string, lag = 0) => {
    const a = act.current;
    if (action === 'start') { if (a.run || a.ended) return; a.start(lag); setAlert(`${BY[by] || ''} ▶ بدأ التصوير`); beep(); return; }
    if (action === 'end') { if (!a.run) return; a.stop(true, BY[by] || ''); beep(); return; }
    if (!a.run) return;
    if (action === 'pause' && !a.openCut) a.cut(p, by); else if (action === 'resume' && a.openCut) a.resume(p); else return;
    setAlert(`${BY[by] || ''} ${action === 'pause' ? '⏸ أوقف التسجيل' : '▶ استأنف'}`); beep();
  };
  useEffect(() => {
    if (!code) return;
    const t = setInterval(async () => {
      const a = act.current;
      try {
        const r = await api.put(vp(`/sessions/${id}/live`), { state: a.run ? (a.openCut ? 'paused' : 'running') : a.ended ? 'ended' : 'idle', elapsed: a.run ? a.e0() : 0, file_no: a.file });
        const c = r.data.cmd; if (c) apply(c.action, Math.max(0, act.current.e0() - c.age_ms / 1000), c.by, c.age_ms / 1000);
      } catch { /* */ }
    }, 1000);
    return () => clearInterval(t);
  }, [code, id]);
  useEffect(() => {
    const k = (e: KeyboardEvent) => { if (!KEYS.includes(e.key) || ['INPUT', 'TEXTAREA', 'SELECT'].includes((e.target as any)?.tagName)) return; e.preventDefault(); const a = act.current; apply(a.openCut ? 'resume' : 'pause', a.e0(), 'remote'); };
    window.addEventListener('keydown', k); return () => window.removeEventListener('keydown', k);
  }, []);
  const pair = async (reuse = '', quiet = false) => {
    try { const c = (await api.post(vp(`/sessions/${id}/screen`), { reuse })).data.code; setCode(c); localStorage.setItem('vp_rec_screen', c); } catch (e) { if (!quiet) setMsg({ ok: false, t: errOf(e) }); }
  };
  const mark = () => { const p = e0(); const ev: Ev = { id: uid(), type: 'mark', press: p, at: Math.max(0, p - rw), end: null, reason: '', note: '' }; mutate(cur, (x) => [...x, ev]); setLast(ev.id); };
  const closeOpen = (fs: File[]) => fs.map((f, i) => (i !== cur ? f : { ...f, dur: e0(), events: f.events.map((e) => (e.id === openCut ? { ...e, end: Math.max(e.at, e0()) } : e)) }));
  const newFile = () => { const fs = [...closeOpen(files), { no: files.length + 1, events: [] }]; setF(fs); setCur(fs.length - 1); setOpenCut(''); setLast(''); setT0(Date.now()); };
  const stop = async (skip = false, who = '') => {
    if (!skip && !window.confirm('إنهاء التصوير نهائياً؟ بعد الإنهاء يُقفل التسجيل لهذا الموعد، ويبقى تصحيح السجل متاحاً حتى التسليم للمونتاج.')) return;
    const fs = closeOpen(files); setFiles(fs); setOpenCut(''); setRun(false); clearTimeout(saveT.current);
    try { await api.put(vp(`/sessions/${id}/rec`), { files: fs, offset }); await api.post(vp(`/sessions/${id}/rec/end`)); setMsg({ ok: true, t: `${who ? `${who} أنهى التصوير — ` : 'انتهى التصوير — '}راجع السجل ثم اضغط «تم التصوير». شاشة المدرس تبقى مربوطة للجلسة التالية` }); reload(); } catch (e) { setMsg({ ok: false, t: errOf(e) }); }
  };
  act.current.stop = stop;
  const adjust = (delta: number) => mutate(cur, (x) => x.map((e) => (e.id === last ? { ...e, at: Math.max(0, e.at + delta) } : e)));
  const setReason = (r: string) => mutate(cur, (x) => x.map((e) => (e.id === last ? { ...e, reason: e.reason === r ? '' : r } : e)));
  const lastEv = files[cur]?.events.find((e) => e.id === last);
  const dl = async (f: string) => { const r = await api.get(vp(`/sessions/${id}/markers`), { params: { fmt: f }, responseType: 'blob' }); const { downloadBlob } = await import('../src/utils/exportName'); const { serverName } = await import('../src/components/vp/vpUi'); downloadBlob(r.data, serverName(r, `markers.${f}`), f === 'csv' ? 'text/csv' : 'text/plain'); };
  const s = d?.session; const lk = d?.lock || {}; const ro = !!lk.editing;
  return (
    <CorrPage title={d?.lock?.recording ? '📋 مهام المصور' : '🎥 تصوير جارٍ'} subtitle={s ? `${s.teacher_name} · ${s.course_name} · م${s.lecture_no} ${s.lecture_title || ''} · ${s.date} ${s.start}` : ''} testID="vp-rec-page" hideNav loading={!d && !msg}>
      {msg && <div style={{ ...card, color: msg.ok ? '#166534' : '#b91c1c', fontWeight: 700 }} data-testid="vp-rec-msg">{msg.t}</div>}
      {d && <div style={{ direction: 'rtl' }}>
        <div style={{ ...card, textAlign: 'center' }}>
          <div style={{ fontSize: 13, color: '#64748b' }}>الملف {files[cur]?.no} {openCut && <Badge text="انقطاع مفتوح" color="#b91c1c" />}</div>
          <div style={{ fontSize: 56, fontWeight: 900, fontFamily: 'monospace', direction: 'ltr', color: openCut ? '#b91c1c' : '#0f2440' }} data-testid="vp-rec-clock">{fmt(el)}</div>
          {lk.recording && !run && <div style={{ background: ro ? '#f1f5f9' : '#fef3c7', color: ro ? '#334155' : '#92400e', borderRadius: 10, padding: 8, fontWeight: 800, fontSize: 13, margin: '6px 0' }} data-testid="vp-rec-locked">🔒 {lk.reason}</div>}
          {!!s?.reshoot_of_ref && <div style={{ fontSize: 12, color: '#7c3aed', fontWeight: 800 }} data-testid="vp-rec-reshoot">🔁 إعادة تصوير لـ {s.reshoot_of_ref}</div>}
          {!!alert && <div style={{ background: '#dc2626', color: '#fff', borderRadius: 12, padding: 10, fontWeight: 900, fontSize: 18, margin: '6px 0' }} data-testid="vp-rec-alert">{alert}</div>}
          {!lk.recording && <div style={{ margin: '6px 0' }}>{code ? <span style={{ background: '#eef2ff', color: '#3730a3', borderRadius: 10, padding: '6px 14px', fontWeight: 800 }} data-testid="vp-rec-code">📺 رمز شاشة المدرس: <span dir="ltr" style={{ fontSize: 22, letterSpacing: 4 }}>{code}</span> — يفتح المدرس <b dir="ltr">/vp-screen</b></span>
            : <button onClick={() => pair()} style={btn('#eef2ff', { color: '#3730a3' })} data-testid="vp-rec-pair">📺 ربط شاشة المدرس</button>}
            {!!code && !run && <button onClick={() => { localStorage.removeItem('vp_rec_screen'); pair(); }} style={btn('#f1f5f9', { color: '#475569', marginInlineStart: 8, padding: '4px 10px' })} data-testid="vp-rec-newcode">رمز جديد</button>}</div>}
          <div style={{ fontSize: 11.5, color: '#94a3b8' }}>الريموت اللاسلكي/الدوّاسة الموصول بهذا الجهاز: أي ضغطة = توقف/استئناف · كل ضغطة تُسجَّل قبل لحظة الضغط بـ {rw} ثوانٍ (قابل للتعديل من صفحة مدير الأستوديو)</div>
          <div style={{ display: 'flex', gap: 10, justifyContent: 'center', flexWrap: 'wrap', marginTop: 14 }}>
            {!run ? !lk.recording && <button onClick={() => start()} style={big('#16a34a')} data-testid="vp-rec-start">▶ بدء التسجيل</button> : <>
              {!openCut ? <button onClick={() => cut()} style={big('#dc2626')} data-testid="vp-rec-cut">⏸ انقطاع</button> : <button onClick={() => resume()} style={big('#16a34a')} data-testid="vp-rec-resume">▶ استئناف</button>}
              <button onClick={mark} style={big('#d97706')} data-testid="vp-rec-mark">📍 علامة</button>
              <button onClick={newFile} style={big('#4f46e5')} data-testid="vp-rec-newfile">🎞️ ملف جديد</button>
              <button onClick={() => stop()} style={big('#334155')} data-testid="vp-rec-stop">⏹ إنهاء</button></>}
          </div>
          {lastEv && !ro && <div style={{ marginTop: 12 }} data-testid="vp-rec-last">
            <div style={{ fontSize: 13 }}>آخر {lastEv.type === 'cut' ? 'انقطاع' : 'علامة'}: <b dir="ltr">{fmt(lastEv.at)}</b> (ضُغط {fmt(lastEv.press)})</div>
            <div style={{ display: 'flex', gap: 6, justifyContent: 'center', marginTop: 6 }}>
              {[-30, -10, -5, 5].map((x) => <button key={x} onClick={() => adjust(x)} style={btn('#f1f5f9', { color: '#0f2440' })} data-testid={`vp-rec-adj-${x}`}>{x > 0 ? `+${x}` : x} ث</button>)}</div>
            <div style={{ display: 'flex', gap: 6, justifyContent: 'center', flexWrap: 'wrap', marginTop: 6 }}>
              {(d.settings.cut_reasons || []).map((r: string) => <button key={r} onClick={() => setReason(r)} style={btn(lastEv.reason === r ? '#0f2440' : '#fff', { color: lastEv.reason === r ? '#fff' : '#0f2440', border: '1px solid #cbd5e1' })} data-testid={`vp-rec-reason-${r}`}>{r}</button>)}</div>
          </div>}
        </div>
        {lk.recording && !run && <Tasks d={d} files={files} id={id} reload={reload} setMsg={setMsg} />}
        {lk.recording && !run && <div style={card} data-testid="vp-rec-log">
          <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap', marginBottom: 6 }}><b>السجل</b><span style={{ flex: 1 }} />
            <span style={lbl}>فرق البداية (ث)</span><input type="number" disabled={ro} style={{ ...inp, width: 80 }} value={offset} onChange={(e) => { const o = +e.target.value || 0; setOffset(o); persist(files, o); }} data-testid="vp-rec-offset" />
            {!ro && <button onClick={() => mutate(cur, (x) => [...x, { id: uid(), type: 'cut', press: 0, at: 0, end: 0, reason: '', note: '' }])} style={btn('#eef2ff', { color: '#3730a3' })} data-testid="vp-rec-manual">+ يدوي</button>}
            <button onClick={() => dl('csv')} style={btn('#475569')} data-testid="vp-rec-csv">CSV</button><button onClick={() => dl('edl')} style={btn('#475569')} data-testid="vp-rec-edl">EDL</button></div>
          <div style={{ overflowX: 'auto' }}><table style={{ width: '100%', borderCollapse: 'collapse', minWidth: 640 }}><thead><tr>{['الملف', 'النوع', 'من', 'إلى', 'السبب', 'ملاحظة', ''].map((h) => <th key={h} style={th}>{h}</th>)}</tr></thead>
            <tbody>{files.flatMap((f, fi) => f.events.map((e) => (
              <tr key={e.id} data-testid={`vp-rec-ev-${e.id}`}><td style={td}>{f.no}</td><td style={td}>{e.type === 'cut' ? '⏸ انقطاع' : '📍 علامة'}{e.by && <div style={{ fontSize: 10.5, color: '#7c3aed' }}>{BY[e.by]}</div>}</td>
                <td style={td}>{ro ? fmt(e.at) : <TimeInput v={e.at} onSet={(x) => x != null && mutate(fi, (l) => l.map((y) => (y.id === e.id ? { ...y, at: x } : y)))} testID={`vp-rec-at-${e.id}`} />}</td>
                <td style={td}>{e.type === 'cut' ? ro ? fmt(e.end) : <TimeInput v={e.end} onSet={(x) => mutate(fi, (l) => l.map((y) => (y.id === e.id ? { ...y, end: x } : y)))} testID={`vp-rec-end-${e.id}`} /> : '—'}</td>
                <td style={td}>{e.reason || '—'}</td>
                <td style={td}><input disabled={ro} style={{ ...inp, width: 160 }} defaultValue={e.note} onBlur={(ev) => mutate(fi, (l) => l.map((y) => (y.id === e.id ? { ...y, note: ev.target.value } : y)))} data-testid={`vp-rec-note-${e.id}`} /></td>
                <td style={td}>{!ro && <button onClick={() => mutate(fi, (l) => l.filter((y) => y.id !== e.id))} style={btn('#fee2e2', { color: '#b91c1c', padding: '3px 8px' })} data-testid={`vp-rec-del-${e.id}`}>حذف</button>}</td></tr>)))}</tbody></table></div>
        </div>}
      </div>}
    </CorrPage>
  );
}
