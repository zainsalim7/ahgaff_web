import React, { useCallback, useEffect, useState } from 'react';
import api from '../../services/api';

const box: React.CSSProperties = { border: '1px solid #e2e8f0', borderRadius: 10, padding: 10, marginTop: 8, background: '#fff' };
const sel: React.CSSProperties = { padding: '6px 8px', border: '1px solid #cbd5e1', borderRadius: 8, fontSize: 13, maxWidth: 340, direction: 'rtl' };
const b = (bg: string, fg = '#fff'): React.CSSProperties => ({ background: bg, color: fg, border: 'none', borderRadius: 999, padding: '7px 14px', fontWeight: 800, fontSize: 12.5, cursor: 'pointer' });
const msg = (e: any, d: string) => { const x = e?.response?.data?.detail; return typeof x === 'string' ? x : d; };

/** قرار واحد يحتاج المستخدم — كل نوع بأبسط إجراء ممكن */
const Decision = ({ d, v, id, run }: { d: any; v: any; id: string; run: (p: Promise<any>) => void }) => {
  const [val, setVal] = useState<string>(d.suggest || '');
  const [dep, setDep] = useState<string>(d.department_id || '');
  const [lvl, setLvl] = useState<string>(d.level ? String(d.level) : '');
  const [hrs, setHrs] = useState<string>(d.hours ? String(d.hours) : '');
  const [pick, setPick] = useState<string>('');
  const course = (action: string) => run(api.post(`/schedule-upload/smart/${id}/course`, { raw: d.raw, ctx: d.ctx, action, hours: +hrs || 0 }));
  const row = (body: any) => run(api.put(`/schedule-upload/batches/${id}/rows/${d.i}`, body));
  return (
    <div style={box} data-testid={`smart-decision-${d.type}`}>
      <div style={{ fontSize: 13, color: '#1a2540', fontWeight: 700 }}>{d.text}</div>
      {!!d.note && <div style={{ fontSize: 12, color: '#6d28d9', marginTop: 2 }}>رأي الأداة: {d.note}</div>}
      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center', marginTop: 8 }}>
        {d.type === 'name' && <>
          <select value={val} onChange={(e) => setVal(e.target.value)} style={sel} data-testid="smart-name-select">
            <option value="">— اختر من النظام —</option>
            {d.candidates.map((c: any) => <option key={c.id} value={c.id}>{c.name}{c.id === d.suggest ? ' (مقترح)' : ''}</option>)}
          </select>
          <button disabled={!val} style={{ ...b('#1565c0'), opacity: val ? 1 : 0.5 }} onClick={() => run(api.post(`/schedule-upload/batches/${id}/names`, { items: [{ kind: d.kind, raw: d.raw, ctx: d.ctx, target: val }] }))} data-testid="smart-name-confirm">{d.kind === 'course' ? 'هو هذا المقرر' : 'تأكيد'}</button>
          {d.kind === 'course' && <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center', width: '100%', borderTop: '1px dashed #e2e8f0', paddingTop: 8 }}>
            <span style={{ fontSize: 12.5, color: '#475569' }}>ليس في الخطة؟ الساعات المعتمدة:</span>
            <input value={hrs} onChange={(e) => setHrs(e.target.value)} style={{ ...sel, width: 64, textAlign: 'center' }} data-testid="smart-new-course-hours" />
            <button disabled={!(+hrs > 0)} style={{ ...b('#e65100'), opacity: +hrs > 0 ? 1 : 0.5 }} onClick={() => course('new')} data-testid="smart-new-course-btn">أضفه كمقرر جديد (من الاستيراد)</button>
            <button style={b('#f1f5f9', '#b91c1c')} onClick={() => course('skip')} data-testid="smart-course-skip-btn">اتركه بلا بناء</button>
          </div>}
        </>}
        {d.type === 'noteacher' && <>
          <select value={val} onChange={(e) => setVal(e.target.value)} style={sel} data-testid="smart-noteacher-select"><option value="">— اختر المدرس —</option>{d.candidates.map((c: any) => <option key={c.id} value={c.id}>{c.name}</option>)}</select>
          <button disabled={!val} style={{ ...b('#1565c0'), opacity: val ? 1 : 0.5 }} onClick={() => run(api.post(`/schedule-upload/smart/${id}/rows`, { rows: d.rows, teacher_id: val }))} data-testid="smart-noteacher-confirm">إسناد</button>
          <button style={b('#f1f5f9', '#b91c1c')} onClick={() => run(api.post(`/schedule-upload/smart/${id}/rows`, { rows: d.rows, skip: true }))} data-testid="smart-noteacher-skip">اتركها بلا بناء</button>
        </>}
        {d.type === 'sheet' && <>
          <select value={dep} onChange={(e) => setDep(e.target.value)} style={sel} data-testid="smart-sheet-dep"><option value="">— القسم —</option>{v.options.departments.map((o: any) => <option key={o.id} value={o.id}>{o.name}</option>)}</select>
          <input value={lvl} onChange={(e) => setLvl(e.target.value)} placeholder="المستوى (رقم)" style={{ ...sel, width: 110 }} data-testid="smart-sheet-level" />
          <button disabled={!dep || !+lvl} style={{ ...b('#1565c0'), opacity: dep && +lvl ? 1 : 0.5 }} onClick={() => run(api.put(`/schedule-upload/batches/${id}/sheets/${d.index}`, { department_id: dep, level: +lvl }))} data-testid="smart-sheet-save">حفظ</button>
        </>}
        {d.type === 'share' && <>
          {d.existing ? <span style={{ fontSize: 12.5, color: '#475569' }} data-testid="smart-share-existing">المقرر المشترك: «{d.existing.course}» القائم في الجدول</span> : <>
            <span style={{ fontSize: 12.5, color: '#475569' }}>المقرر المشترك (الأساس):</span>
            <select value={pick || String(d.primary)} onChange={(e) => setPick(e.target.value)} style={sel} data-testid="smart-share-primary">
              {d.members.map((m: any) => <option key={m.i} value={m.i}>{m.course} — {m.where}</option>)}
            </select>
          </>}
          <button style={b('#00695c')} onClick={() => run(api.post(`/schedule-upload/smart/${id}/share`, { key: d.key, yes: true, primary: +(pick || d.primary) }))} data-testid="smart-share-yes">نعم، محاضرة مشتركة</button>
          <button style={b('#f1f5f9', '#b91c1c')} onClick={() => run(api.post(`/schedule-upload/smart/${id}/share`, { key: d.key, yes: false }))} data-testid="smart-share-no">لا، تعارض</button>
        </>}
        {d.type === 'case' && <button style={b('#b45309')} onClick={() => run(api.post(`/schedule-upload/batches/${id}/ack`, { key: d.key, on: true }))} data-testid="smart-case-ack">موافق، اكتبها ({d.count})</button>}
        {d.type === 'conflict' && <>
          {!!d.cells.length && <select defaultValue="" onChange={(e) => { const [day, n] = e.target.value.split('|'); if (day) row({ day, slot_number: +n }); }} style={sel} data-testid="smart-conflict-cell"><option value="">انقلها إلى وقت خالٍ…</option>{d.cells.map((c: any) => <option key={c.label} value={`${c.day}|${c.slot_number}`}>{c.label}</option>)}</select>}
          {!!d.rooms.length && <select defaultValue="" onChange={(e) => e.target.value && row({ room_id: e.target.value })} style={sel} data-testid="smart-conflict-room"><option value="">غيّر القاعة…</option>{d.rooms.map((c: any) => <option key={c.id} value={c.id}>{c.name}</option>)}</select>}
        </>}
        {(d.type === 'conflict' || d.type === 'row') && <button style={b('#f1f5f9', '#b91c1c')} onClick={() => row({ skip: true })} data-testid="smart-row-skip">اتركها بلا بناء</button>}
      </div>
    </div>
  );
};

/** 🧠 البناء الذكي: ارفع PDF ← تقرأه الأداة وتطابقه ← تسألك فيما يحتاج قراراً فقط ← زر واحد يولّد المقررات ويبني الجدول */
export const SmartBuild = ({ fac, dep, pdfKey, onDetails, resume }: { fac: string; dep: string; pdfKey: any; onDetails: (id: string) => void; resume?: string }) => {
  const [job, setJob] = useState<any>(null);
  const [id, setId] = useState('');
  const [v, setV] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');
  const [showAuto, setShowAuto] = useState(false);
  const load = useCallback((bid: string) => api.get(`/schedule-upload/smart/${bid}`).then((r) => setV(r.data)).catch((e) => setErr(msg(e, 'تعذر التحميل'))), []);
  useEffect(() => { if (resume) { setJob(null); setErr(''); setId(resume); load(resume); } }, [resume, load]);
  const run = (p: Promise<any>) => { setBusy(true); setErr(''); p.then(() => load(id)).catch((e) => setErr(msg(e, 'تعذر التنفيذ'))).finally(() => setBusy(false)); };
  const pick = () => {
    const i = document.createElement('input'); i.type = 'file'; i.accept = '.pdf,.docx,.xlsx';
    i.onchange = (ev: any) => {
      const f = ev.target.files?.[0]; if (!f) return;
      const fd = new FormData(); fd.append('file', f); fd.append('faculty_id', fac); fd.append('department_id', dep || '');
      setErr(''); setV(null); setId('');
      api.post('/schedule-upload/smart', fd, { headers: { 'Content-Type': 'multipart/form-data' } }).then((r) => setJob({ id: r.data.job_id, status: 'running', unit: r.data.unit, progress: { done: 0, total: r.data.pages } })).catch((e) => setErr(msg(e, 'تعذر رفع الملف')));
    };
    i.click();
  };
  useEffect(() => {
    if (job?.status !== 'running') return;
    const t = setInterval(() => api.get(`/schedule-upload/pdf/${job.id}`).then((r) => { setJob((p: any) => ({ ...r.data, unit: p?.unit })); if (r.data.status === 'done' && r.data.batch_id) { setId(r.data.batch_id); load(r.data.batch_id); } }).catch(() => {}), 3000);
    return () => clearInterval(t);
  }, [job?.status, job?.id, load]);
  useEffect(() => {
    if (!id || !['committing', 'rolling_back'].includes(v?.status)) return;
    const t = setInterval(() => load(id), 2500);
    return () => clearInterval(t);
  }, [id, v?.status, load]);
  const build = (skip: boolean) => {
    if (!window.confirm(skip ? `سيُبنى الجاهز (${v.counts.ready} خانة) وتُترك ${v.counts.pending} خانة بلا بناء. متابعة؟` : `سيُولَّد ${v.counts.to_generate} مقرراً من الخطة${v.counts.to_create ? ` ويُضاف ${v.counts.to_create} مقرراً جديداً من الاستيراد` : ''} وتُكتب ${v.counts.ready} خانة في جدول ${v.semester_name}. متابعة؟`)) return;
    run(api.post(`/schedule-upload/smart/${id}/build`, { skip_pending: skip }));
  };
  const c = v?.counts;
  return (
    <div style={{ direction: 'rtl' }} data-testid="smart-build">
      <div style={{ fontWeight: 800, color: '#1a2540', fontSize: 16 }}>البناء الذكي للجدول من ملف PDF أو Word أو Excel</div>
      <div style={{ color: '#64748b', fontSize: 12.5, lineHeight: '20px', margin: '4px 0 10px' }}>
        ارفع ملف الجدول كما هو (PDF أو Word ‎.docx أو Excel ‎.xlsx). تقرؤه الأداة وتطابق المقررات بالخطة والمدرسين والقاعات بما في النظام، ولا تسألك إلا فيما لم تتأكد منه. ثم زر واحد يولّد المقررات من الخطة ويبني الجدول. لا يُكتب شيء قبل ضغطك، ولا تُولَّد محاضرات.
      </div>
      {pdfKey && !pdfKey.ok && <div style={{ color: '#b45309', fontSize: 12.5, fontWeight: 700, marginBottom: 8 }} data-testid="smart-key-missing">ملفات PDF: {pdfKey.message}. ملفات Word و Excel تُقرأ بمفتاح المرشد الحالي ولا تحتاج ذلك.</div>}
      <button onClick={pick} disabled={!fac || job?.status === 'running'} style={{ ...b('#1a2540'), padding: '10px 18px', fontSize: 14, opacity: fac && job?.status !== 'running' ? 1 : 0.45 }} data-testid="smart-pick-btn">{fac ? 'اختر ملف الجدول' : 'اختر الكلية أولاً'}</button>
      {job?.status === 'running' && <span style={{ color: '#475569', fontSize: 12.5, marginRight: 10 }} data-testid="smart-progress">{job.stage || `جارٍ القراءة: ${job.unit || 'صفحة'} ${Math.min((job.progress?.done || 0) + 1, job.progress?.total || 1)} من ${job.progress?.total || '…'}`}…</span>}
      {job?.status === 'failed' && (job.errors || []).map((x: string, i: number) => <div key={i} style={{ color: '#b91c1c', fontSize: 12.5, marginTop: 6 }} data-testid="smart-job-error">• {x}</div>)}
      {!!err && <div style={{ color: '#b91c1c', fontSize: 13, marginTop: 8 }} data-testid="smart-error">{err}</div>}
      {v && c && (
        <div style={{ marginTop: 14 }} data-testid="smart-view">
          <div style={{ background: '#f0f9ff', border: '1px solid #bae6fd', borderRadius: 10, padding: 12, fontSize: 13.5, color: '#0f2440', lineHeight: '24px' }} data-testid="smart-summary">
            <b>{v.filename}</b> — {v.semester_name}<br />
            قُرئت <b>{c.total}</b> خانة: <b style={{ color: '#0f766e' }}>{c.ready} جاهزة للبناء</b>{c.exists ? ` · ${c.exists} موجودة في الجدول من قبل` : ''}{c.pending ? <> · <b style={{ color: '#b45309' }}>{c.pending} تحتاج قرارك</b></> : null}{c.skipped ? ` · ${c.skipped} متروكة` : ''}.
            {c.to_generate > 0 && <><br />سيُولَّد <b>{c.to_generate}</b> مقرراً من الخطة عند البناء.</>}
          </div>
          {v.new?.length > 0 && (
            <div style={{ ...box, borderColor: '#fed7aa', background: '#fff7ed' }} data-testid="smart-new-courses">
              <div style={{ fontWeight: 800, color: '#e65100', fontSize: 13 }}>مقررات جديدة ستُضاف عند البناء وتوسم «من الاستيراد» ({v.new.length}) — لا تُضاف للخطة، ورمزها مؤقت يمكن تعديله من صفحة المقررات</div>
              {v.new.map((n: any) => (
                <div key={`${n.key}-${n.ctx}-${n.section}`} style={{ fontSize: 12.5, color: '#1a2540', marginTop: 5, display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }} data-testid="smart-new-course-item">
                  • {n.name} — {n.where} — {n.hours} ساعة
                  {v.status === 'draft' && <span style={{ color: '#b91c1c', fontWeight: 700, cursor: 'pointer' }} onClick={() => run(api.post(`/schedule-upload/smart/${id}/course`, { raw: n.name, ctx: n.ctx, action: 'undo' }))} data-testid="smart-new-course-undo">تراجع</span>}
                </div>
              ))}
            </div>
          )}
          {v.shared?.length > 0 && (
            <div style={{ ...box, borderColor: '#b2dfdb', background: '#e0f2f1' }} data-testid="smart-shared-list">
              <div style={{ fontWeight: 800, color: '#00695c', fontSize: 13 }}>محاضرات ستُبنى مشتركة ({v.shared.length}) — خانة واحدة ومقرر واحد وكشف حضور واحد للشعب</div>
              {v.shared.map((s: any) => (
                <div key={s.key} style={{ fontSize: 12.5, color: '#1a2540', marginTop: 5, display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }} data-testid="smart-shared-item">
                  • {s.teacher} — {s.when}: {s.members.map((m: any) => `${m.where}${m.i === s.primary ? ` (الأساس: ${m.course})` : ''}`).join(' + ')}{s.existing ? ` ← تنضم إلى «${s.existing.course}» (${s.existing.where}) القائمة` : ''}
                  {v.status === 'draft' && <span style={{ color: '#b91c1c', fontWeight: 700, cursor: 'pointer' }} onClick={() => run(api.post(`/schedule-upload/smart/${id}/share`, { key: s.key }))} data-testid="smart-shared-undo">تراجع</span>}
                </div>
              ))}
            </div>
          )}
          {!!v.ai_error && <div style={{ color: '#b45309', fontSize: 12.5, marginTop: 6 }} data-testid="smart-ai-error">• {v.ai_error}</div>}
          {v.auto.length > 0 && (
            <div style={{ marginTop: 8 }}>
              <span style={{ color: '#1565c0', fontSize: 12.5, fontWeight: 700, cursor: 'pointer' }} onClick={() => setShowAuto(!showAuto)} data-testid="smart-auto-toggle">{showAuto ? 'إخفاء' : 'عرض'} ما طابقته الأداة تلقائياً ({v.auto.length})</span>
              {showAuto && v.auto.map((a: any, i: number) => <div key={i} style={{ fontSize: 12.5, color: '#475569', marginTop: 3 }} data-testid="smart-auto-item">• {a.text}{a.ai ? ' — بالذكاء الاصطناعي' : ''}</div>)}
            </div>
          )}
          {v.status === 'draft' && <>
            {v.decisions.length > 0 && <div style={{ fontWeight: 800, color: '#b45309', fontSize: 14, marginTop: 14 }}>يحتاج قرارك ({v.decisions.length})</div>}
            {v.decisions.map((d: any, i: number) => <Decision key={`${d.type}-${d.raw || d.key || d.i || d.index || d.course}-${d.ctx || d.where || ''}-${i}`} d={d} v={v} id={id} run={run} />)}
            <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', marginTop: 16 }}>
              <button disabled={busy || c.pending > 0 || !c.ready} onClick={() => build(false)} style={{ ...b('#0f766e'), padding: '11px 20px', fontSize: 14, opacity: busy || c.pending > 0 || !c.ready ? 0.45 : 1 }} data-testid="smart-build-btn">ولّد المقررات وابنِ الجدول</button>
              {c.pending > 0 && c.ready > 0 && <button disabled={busy} onClick={() => build(true)} style={b('#fff7ed', '#b45309')} data-testid="smart-build-partial-btn">ابنِ الجاهز واترك الباقي ({c.pending})</button>}
              <button onClick={() => onDetails(id)} style={b('#f1f5f9', '#1a2540')} data-testid="smart-details-btn">عرض كل الخانات</button>
            </div>
          </>}
          {v.status === 'committing' && <div style={{ marginTop: 12, color: '#1565c0', fontWeight: 700 }} data-testid="smart-committing">جارٍ البناء: {v.progress?.done || 0} من {v.progress?.total || '…'}</div>}
          {v.status === 'committed' && (
            <div style={{ ...box, borderColor: '#99f6e4', background: '#f0fdfa' }} data-testid="smart-result">
              <div style={{ fontWeight: 800, color: '#0f766e' }}>بُني الجدول: {v.results?.created || 0} خانة.</div>
              {(v.results?.failed || []).length > 0 && <div style={{ color: '#b91c1c', fontSize: 12.5, marginTop: 4 }}>لم تُكتب {v.results.failed.length} خانة: {v.results.failed.slice(0, 5).map((f: any) => f.error).join(' · ')}</div>}
              <div style={{ display: 'flex', gap: 10, marginTop: 10, flexWrap: 'wrap' }}>
                <button onClick={() => onDetails(id)} style={b('#f1f5f9', '#1a2540')} data-testid="smart-result-details">التفاصيل</button>
                <button disabled={busy} onClick={() => window.confirm('سيُحذف من الجدول كل ما بناه هذا الملف. متابعة؟') && run(api.post(`/schedule-upload/batches/${id}/rollback`))} style={b('#ffebee', '#b91c1c')} data-testid="smart-rollback-btn">تراجع عن هذا البناء</button>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
};
