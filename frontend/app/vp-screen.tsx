import React, { useEffect, useRef, useState } from 'react';
// @ts-ignore
import { createPortal } from 'react-dom';
import api from '../src/services/api';

const fmt = (s: number) => { const v = Math.max(0, Math.round(s)); const h = Math.floor(v / 3600), m = Math.floor((v % 3600) / 60), x = v % 60; return `${h ? `${h}:` : ''}${String(m).padStart(2, '0')}:${String(x).padStart(2, '0')}`; };
const KEYS = ['PageDown', 'PageUp', 'ArrowRight', 'ArrowLeft', 'ArrowDown', 'ArrowUp', 'b', 'B', '.', ' ', 'Enter'];
const ST: Record<string, [string, string]> = { idle: ['جاهز للتصوير', '#64748b'], running: ['● يسجّل', '#16a34a'], paused: ['⏸ متوقف', '#dc2626'], ended: ['انتهى التصوير — بانتظار الجلسة التالية', '#0f2440'], offline: ['⚠ انقطع الاتصال بجهاز المصور', '#b45309'] };
const scr = (p: string) => `/video-production/screen${p}`;

/** اللوحة: المؤقت + زر توقف/استئناف (تُعرض في الصفحة وفي النافذة العائمة) */
const big = (bg: string, compact: boolean, busy: boolean): React.CSSProperties => ({ width: '100%', maxWidth: compact ? 9999 : 520, fontSize: compact ? 20 : 40, fontWeight: 900, padding: compact ? '10px 0' : '34px 0', border: 0, borderRadius: 18, color: '#fff', cursor: 'pointer', background: bg, opacity: busy ? 0.6 : 1 });

const Panel = ({ d, el, send, busy, compact }: any) => {
  const [t, c] = ST[d.state] || ST.idle; const live = d.state === 'running' || d.state === 'paused';
  const [arm, setArm] = useState(false);
  useEffect(() => { if (!arm) return; const x = setTimeout(() => setArm(false), 4000); return () => clearTimeout(x); }, [arm]);
  const end = () => { if (!arm) return setArm(true); setArm(false); send('end', 'teacher'); };
  return (
    <div style={{ direction: 'rtl', fontFamily: 'system-ui, sans-serif', textAlign: 'center', padding: compact ? 6 : 24, background: d.state === 'paused' ? '#fef2f2' : '#fff', height: compact ? '100vh' : 'auto', boxSizing: 'border-box' }}>
      {!compact && <div style={{ fontSize: 16, color: '#475569' }}>{d.teacher_name} · {d.course_name} · م{d.lecture_no} {d.lecture_title}</div>}
      <div style={{ color: c, fontWeight: 900, fontSize: compact ? 14 : 22 }} data-testid="vp-scr-state">{t}{live ? ` · ملف ${d.file_no}` : ''}</div>
      {d.state !== 'ended' && <div style={{ fontSize: compact ? 34 : 96, fontWeight: 900, fontFamily: 'monospace', direction: 'ltr', color: c }} data-testid="vp-scr-clock">{fmt(el)}</div>}
      {d.state === 'idle' && (d.connected ? <button disabled={busy} onClick={() => send('start', 'teacher')} data-testid="vp-scr-start" style={big('#16a34a', compact, busy)}>▶ بدء التصوير</button>
        : <div style={{ color: '#b45309', fontWeight: 800, fontSize: compact ? 12 : 16 }} data-testid="vp-scr-wait">بانتظار فتح صفحة التصوير على جهاز المصور</div>)}
      {live && <button disabled={busy} onClick={() => send(d.state === 'paused' ? 'resume' : 'pause', 'teacher')} data-testid="vp-scr-toggle"
        style={big(d.state === 'paused' ? '#16a34a' : '#dc2626', compact, busy)}>
        {d.state === 'paused' ? '▶ استئناف' : '⏸ توقف'}</button>}
      {live && <button disabled={busy} onClick={end} data-testid="vp-scr-end"
        style={{ marginTop: compact ? 4 : 12, width: '100%', maxWidth: compact ? 9999 : 520, fontSize: compact ? 13 : 20, fontWeight: 800, padding: compact ? '5px 0' : '12px 0', border: 0, borderRadius: 12, color: '#fff', cursor: 'pointer', background: arm ? '#b91c1c' : '#334155' }}>
        {arm ? 'اضغط مرة أخرى لتأكيد الإنهاء' : '⏹ إنهاء التصوير'}</button>}
    </div>
  );
};

/** 📺 شاشة المدرس: يُدخل رمز الربط (6 أرقام) من جهاز المصور — بلا تسجيل دخول */
export default function VpScreen() {
  const [code, setCode] = useState(() => (typeof localStorage !== 'undefined' && localStorage.getItem('vp_screen_code')) || '');
  const [inp, setInp] = useState(''); const [d, setD] = useState<any>(null); const [err, setErr] = useState(''); const [busy, setBusy] = useState(false);
  const [base, setBase] = useState({ el: 0, at: Date.now() }); const [now, setNow] = useState(Date.now()); const [pip, setPip] = useState<Window | null>(null);
  const ref = useRef<any>({}); ref.current = { d, busy };
  useEffect(() => {
    if (!code) return; let live = true;
    const load = () => api.get(scr(`/${code}`)).then((r) => { if (!live) return; setD(r.data); setErr(''); setBase({ el: r.data.elapsed, at: Date.now() }); })
      .catch((e) => { if (!live) return; if (e?.response?.status === 404) { setErr('الرمز غير صحيح أو انتهى التسجيل'); setCode(''); localStorage.removeItem('vp_screen_code'); } });
    load(); const t = setInterval(load, 1000); return () => { live = false; clearInterval(t); };
  }, [code]);
  useEffect(() => { const t = setInterval(() => setNow(Date.now()), 250); return () => clearInterval(t); }, []);
  const send = async (action: string, by: string) => {
    if (ref.current.busy) return; setBusy(true);
    const to: Record<string, string> = { pause: 'paused', resume: 'running', start: 'running', end: 'ended' };
    try { await api.post(scr(`/${code}/cmd`), { action, by }); setD((x: any) => x && { ...x, state: to[action] }); if (action === 'start') setBase({ el: 0, at: Date.now() }); }
    catch (e: any) { setErr(e?.response?.data?.detail || 'تعذّر إرسال الأمر'); setTimeout(() => setErr(''), 4000); } finally { setTimeout(() => setBusy(false), 700); }
  };
  useEffect(() => {
    const k = (e: KeyboardEvent) => { const x = ref.current.d; if (!KEYS.includes(e.key) || !x || !['running', 'paused'].includes(x.state) || (e.target as any)?.tagName === 'INPUT') return; e.preventDefault(); send(x.state === 'paused' ? 'resume' : 'pause', 'remote'); };
    window.addEventListener('keydown', k); pip?.addEventListener('keydown', k);
    return () => { window.removeEventListener('keydown', k); pip?.removeEventListener('keydown', k); };
  }, [pip, code]);
  const float = async () => {
    const dp = (window as any).documentPictureInPicture;
    if (!dp) return setErr('النافذة العائمة تحتاج متصفح Chrome أو Edge حديث');
    const w: Window = await dp.requestWindow({ width: 300, height: 190 });
    w.document.body.style.margin = '0'; w.addEventListener('pagehide', () => setPip(null)); setPip(w);
  };
  const el = d && ['running', 'paused'].includes(d.state) ? base.el + (now - base.at) / 1000 : d?.elapsed || 0;
  const join = () => { if (!/^\d{6}$/.test(inp)) return setErr('الرمز 6 أرقام'); localStorage.setItem('vp_screen_code', inp); setCode(inp); setErr(''); };
  if (!code) return (
    <div style={{ direction: 'rtl', fontFamily: 'system-ui, sans-serif', maxWidth: 480, margin: '10vh auto', textAlign: 'center', padding: 20 }} data-testid="vp-scr-join">
      <div style={{ fontSize: 26, fontWeight: 900 }}>📺 شاشة المدرس</div>
      <div style={{ color: '#64748b', margin: '8px 0 18px' }}>اكتب الرمز الظاهر على جهاز المصور</div>
      <input value={inp} onChange={(e) => setInp(e.target.value.replace(/\D/g, '').slice(0, 6))} onKeyDown={(e) => e.key === 'Enter' && join()} inputMode="numeric" placeholder="______" data-testid="vp-scr-code"
        style={{ fontSize: 40, letterSpacing: 10, textAlign: 'center', width: '100%', padding: 12, borderRadius: 14, border: '2px solid #c7d2fe', direction: 'ltr', boxSizing: 'border-box' }} />
      <button onClick={join} style={{ marginTop: 14, width: '100%', fontSize: 22, fontWeight: 800, padding: 14, borderRadius: 14, border: 0, background: '#4f46e5', color: '#fff', cursor: 'pointer' }} data-testid="vp-scr-join-btn">ربط</button>
      {!!err && <div style={{ color: '#b91c1c', marginTop: 10, fontWeight: 700 }} data-testid="vp-scr-error">{err}</div>}
    </div>);
  return (
    <div data-testid="vp-scr-page">
      {d ? <Panel d={d} el={el} send={send} busy={busy} /> : <div style={{ textAlign: 'center', padding: 40 }}>جارٍ الاتصال…</div>}
      <div style={{ direction: 'rtl', textAlign: 'center', fontFamily: 'system-ui, sans-serif', padding: 12, display: 'flex', gap: 10, justifyContent: 'center', flexWrap: 'wrap' }}>
        <button onClick={float} disabled={!!pip} style={{ fontSize: 16, padding: '10px 18px', borderRadius: 12, border: '1px solid #c7d2fe', background: '#eef2ff', color: '#3730a3', fontWeight: 800, cursor: 'pointer' }} data-testid="vp-scr-float">📌 نافذة عائمة فوق الملقّن</button>
        <button onClick={() => { localStorage.removeItem('vp_screen_code'); setCode(''); setD(null); pip?.close(); }} style={{ fontSize: 14, padding: '10px 16px', borderRadius: 12, border: 0, background: '#f1f5f9', cursor: 'pointer' }} data-testid="vp-scr-unpair">فك الربط</button>
        <div style={{ width: '100%', fontSize: 12.5, color: '#64748b' }}>الريموت اللاسلكي/الدوّاسة: أي ضغطة = توقف/استئناف (عندما تكون هذه الصفحة أو النافذة العائمة نشطة). {err}</div>
      </div>
      {pip && d && createPortal(<Panel d={d} el={el} send={send} busy={busy} compact />, pip.document.body)}
    </div>
  );
}
