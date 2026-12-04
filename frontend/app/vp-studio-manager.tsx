import React, { useEffect, useState } from 'react';
import { useRouter } from 'expo-router';
import api from '../src/services/api';
import { CorrPage, Badge, Empty, Modal, btn, card, inp, lbl, td, th } from '../src/components/corr/CorrUI';
import { errOf, vp } from '../src/components/vp/vpUi';

const KINDS: [string, string, string][] = [['alert', 'تنبيه', '#b91c1c'], ['tech', 'ملاحظة فنية', '#0891b2'], ['thanks', 'شكر', '#16a34a']];
const RAT: [string, string][] = [['excellent', 'ممتاز'], ['good', 'جيد'], ['redo', 'يحتاج إعادة تصوير']];
const ago = (s: string) => String(s || '').slice(0, 16).replace('T', ' ');

const NotesModal = ({ s, tpl, onClose }: { s: any; tpl: string[]; onClose: () => void }) => {
  const [items, setItems] = useState<any[]>([]); const [kind, setKind] = useState('tech'); const [text, setText] = useState(''); const [scope, setScope] = useState(s.id ? 'session' : 'contract'); const [err, setErr] = useState('');
  const load = () => api.get(vp('/studio/notes'), { params: { contract_id: s.contract_id } }).then((r) => setItems(r.data.items));
  useEffect(() => { load(); }, []); // eslint-disable-line
  const add = async () => { setErr(''); try { await api.post(vp('/studio/notes'), { contract_id: s.contract_id, session_id: scope === 'session' ? s.id : '', kind, text }); setText(''); load(); } catch (e) { setErr(errOf(e)); } };
  const del = async (id: string) => { if (window.confirm('حذف الملاحظة؟ تختفي من تطبيق المدرس')) { await api.delete(vp(`/studio/notes/${id}`)); load(); } };
  return (
    <Modal title={`ملاحظات للمدرس · ${s.teacher_name}`} onClose={onClose} width={620} testID="vp-sm-notes-modal">
      <div style={{ direction: 'rtl' }}>
        <div style={{ fontSize: 12, color: '#64748b', marginBottom: 6 }}>تظهر في تطبيق المدرس للاطلاع فقط (لا يرد عليها)، ويصله إشعار.</div>
        <div style={{ display: 'flex', gap: 6, marginBottom: 6 }}>
          {s.id && <button onClick={() => setScope('session')} style={btn(scope === 'session' ? '#0f2440' : '#f1f5f9', { color: scope === 'session' ? '#fff' : '#0f2440' })} data-testid="vp-sm-n-scope-session">على هذا الموعد</button>}
          <button onClick={() => setScope('contract')} style={btn(scope === 'contract' ? '#0f2440' : '#f1f5f9', { color: scope === 'contract' ? '#fff' : '#0f2440' })} data-testid="vp-sm-n-scope-contract">على العقد كله</button>
          <span style={{ flex: 1 }} />{KINDS.map(([k, l, c]) => <button key={k} onClick={() => setKind(k)} style={btn(kind === k ? c : '#fff', { color: kind === k ? '#fff' : c, border: `1px solid ${c}` })} data-testid={`vp-sm-n-kind-${k}`}>{l}</button>)}
        </div>
        <div style={{ display: 'flex', gap: 4, flexWrap: 'wrap', marginBottom: 6 }}>{tpl.map((t) => <button key={t} onClick={() => setText(t)} style={btn('#f8fafc', { color: '#334155', border: '1px solid #e2e8f0', fontSize: 11.5 })} data-testid={`vp-sm-n-tpl-${t}`}>{t}</button>)}</div>
        <textarea style={{ ...inp, height: 60 }} value={text} onChange={(e) => setText(e.target.value)} data-testid="vp-sm-n-text" />
        {!!err && <div style={{ color: '#b91c1c' }}>{err}</div>}
        <button onClick={add} disabled={!text.trim()} style={btn('#16a34a', { marginTop: 6 })} data-testid="vp-sm-n-add">إرسال للمدرس</button>
        <div style={{ marginTop: 10 }}>{items.map((n) => (
          <div key={n.id} style={{ display: 'flex', gap: 6, alignItems: 'center', borderTop: '1px solid #f1f5f9', padding: '5px 0', fontSize: 12.5 }} data-testid={`vp-sm-n-item-${n.id}`}>
            <Badge text={n.kind_ar} color={KINDS.find((k) => k[0] === n.kind)?.[2] || '#475569'} /><span style={{ flex: 1 }}>{n.text}{n.lecture ? <span style={{ color: '#94a3b8' }}> · {n.lecture}</span> : ''}</span>
            <span style={{ fontSize: 11, color: n.seen_at ? '#16a34a' : '#94a3b8' }}>{n.seen_at ? `اطّلع ${ago(n.seen_at)}` : 'لم يطّلع'}</span>
            <button onClick={() => del(n.id)} style={btn('#fee2e2', { color: '#b91c1c', padding: '2px 8px' })} data-testid={`vp-sm-n-del-${n.id}`}>حذف</button></div>))}</div>
      </div>
    </Modal>
  );
};

const ReviewModal = ({ s, onClose }: { s: any; onClose: () => void }) => {
  const [f, setF] = useState({ rating: s.review?.rating || '', reason: s.review?.reason || '', internal_note: s.internal_note || '' }); const [err, setErr] = useState('');
  const save = async () => { try { await api.put(vp(`/sessions/${s.id}/review`), f); onClose(); } catch (e) { setErr(errOf(e)); } };
  return (
    <Modal title="تقييم داخلي (لا يراه المدرس)" onClose={onClose} width={480} testID="vp-sm-review-modal">
      <div style={{ direction: 'rtl' }}>
        <div style={{ display: 'flex', gap: 6 }}>{RAT.map(([k, l]) => <button key={k} onClick={() => setF({ ...f, rating: f.rating === k ? '' : k })} style={btn(f.rating === k ? '#0f2440' : '#f1f5f9', { color: f.rating === k ? '#fff' : '#0f2440' })} data-testid={`vp-sm-r-${k}`}>{l}</button>)}</div>
        <span style={lbl}>السبب</span><input style={inp} value={f.reason} onChange={(e) => setF({ ...f, reason: e.target.value })} data-testid="vp-sm-r-reason" />
        <span style={lbl}>ملاحظة داخلية</span><textarea style={{ ...inp, height: 60 }} value={f.internal_note} onChange={(e) => setF({ ...f, internal_note: e.target.value })} data-testid="vp-sm-r-note" />
        {!!err && <div style={{ color: '#b91c1c' }}>{err}</div>}<button onClick={save} style={btn('#16a34a', { marginTop: 8 })} data-testid="vp-sm-r-save">حفظ</button>
      </div>
    </Modal>
  );
};

const Board = ({ ops, go }: { ops: any; go: (p: string) => void }) => {
  const [d, setD] = useState<any>(null); const [date, setDate] = useState(''); const [notes, setNotes] = useState<any>(null); const [rev, setRev] = useState<any>(null);
  const load = () => api.get(vp('/studio/board'), { params: date ? { date } : {} }).then((r) => setD(r.data));
  useEffect(() => { load(); }, [date]); // eslint-disable-line
  const act = async (s: any, action: string) => {
    const body: any = { action };
    if (action === 'advance') { const m = window.prompt('مدة التصوير الفعلية (دقيقة):', String(s.est_minutes || '')); if (m === null) return; body.actual_minutes = +m || undefined; }
    if (action === 'cancel') { if (!window.confirm('تسجيل «لم يحضر» وإلغاء الموعد؟')) return; body.note = 'لم يحضر المدرس'; }
    try { if (s.status === 'requested' && action === 'advance') await api.post(vp(`/sessions/${s.id}/action`), { action: 'confirm' }); await api.post(vp(`/sessions/${s.id}/action`), body); load(); } catch (e) { window.alert(errOf(e)); }
  };
  if (!d) return <Empty text="…" />;
  const nowHM = new Date().toTimeString().slice(0, 5); const today = new Date().toISOString().slice(0, 10);
  return (<div>
    <input type="date" style={{ ...inp, width: 170, marginBottom: 8 }} value={date || d.date} onChange={(e) => setDate(e.target.value)} data-testid="vp-sm-date" />
    {d.studios.map((st: any) => { const rows = d.items.filter((s: any) => s.studio_id === st.id); return (
      <div key={st.id} style={card} data-testid={`vp-sm-studio-${st.id}`}><b>{st.name}</b> <span style={{ fontSize: 12, color: '#64748b' }}>({rows.length})</span>
        {!rows.length ? <div style={{ color: '#94a3b8', fontSize: 12 }}>لا مواعيد</div> : <table style={{ width: '100%', borderCollapse: 'collapse', marginTop: 6 }}><tbody>{rows.map((s: any) => {
          const stale = d.date === today && ['requested', 'confirmed'].includes(s.status) && s.end < nowHM;
          return (<tr key={s.id} style={{ background: stale ? '#fef2f2' : undefined }} data-testid={`vp-sm-row-${s.id}`}>
            <td style={{ ...td, direction: 'ltr', fontWeight: 800 }}>{s.start}–{s.end}</td><td style={td}>{s.teacher_name}<div style={{ fontSize: 11, color: '#64748b' }}>{s.course_name} · م{s.lecture_no} {s.lecture_title || <span style={{ color: '#b45309' }}>بيانات ناقصة</span>}</div></td>
            <td style={td}>{s.teacher_ready ? '✋ جاهز' : ''}{s.materials_delivered ? ' 📎' : ''}</td><td style={td}><Badge text={s.status_ar} color="#475569" />{stale && <div style={{ fontSize: 10.5, color: '#b91c1c' }}>مضى وقته ولم يُحدَّث</div>}{s.handoff && <div style={{ fontSize: 10.5, color: '#0891b2' }}>{s.handoff.status_ar}</div>}</td>
            <td style={{ ...td, whiteSpace: 'nowrap' }}>
              {['requested', 'confirmed'].includes(s.status) && <><button onClick={() => go(`/vp-recorder?id=${s.id}`)} style={btn('#16a34a', { padding: '4px 8px' })} data-testid={`vp-sm-startrec-${s.id}`}>بدأ التصوير</button>
                <button onClick={() => act(s, 'advance')} style={btn('#0f2440', { padding: '4px 8px' })} data-testid={`vp-sm-filmed-${s.id}`}>تم التصوير</button>
                <button onClick={() => act(s, 'cancel')} style={btn('#fee2e2', { color: '#b91c1c', padding: '4px 8px' })} data-testid={`vp-sm-noshow-${s.id}`}>لم يحضر</button></>}
              {!['requested', 'confirmed'].includes(s.status) && <button onClick={() => go(`/vp-recorder?id=${s.id}`)} style={btn('#f1f5f9', { color: '#0f2440', padding: '4px 8px' })} data-testid={`vp-sm-rec-${s.id}`}>السجل ({s.rec_events})</button>}
              <button onClick={() => setNotes(s)} style={btn('#eef2ff', { color: '#3730a3', padding: '4px 8px' })} data-testid={`vp-sm-notes-${s.id}`}>ملاحظة للمدرس</button>
              <button onClick={() => setRev(s)} style={btn('#f8fafc', { color: '#334155', padding: '4px 8px', border: '1px solid #e2e8f0' })} data-testid={`vp-sm-review-${s.id}`}>{s.review?.rating_ar || 'تقييم'}</button></td></tr>); })}</tbody></table>}
      </div>); })}
    {notes && <NotesModal s={notes} tpl={ops?.note_templates || []} onClose={() => setNotes(null)} />}
    {rev && <ReviewModal s={rev} onClose={() => { setRev(null); load(); }} />}
  </div>);
};

const Progress = ({ ops }: { ops: any }) => {
  const [d, setD] = useState<any>(null); const [q, setQ] = useState(''); const [notes, setNotes] = useState<any>(null);
  useEffect(() => { api.get(vp('/studio/progress')).then((r) => setD(r.data)); }, []);
  if (!d) return <Empty text="…" />;
  const rows = d.items.filter((c: any) => !q || `${c.teacher_name} ${c.course_name} ${c.department_name}`.includes(q));
  return (<div style={card}>
    <input style={{ ...inp, width: 260, marginBottom: 8 }} placeholder="بحث بالمدرس / المقرر / القسم" value={q} onChange={(e) => setQ(e.target.value)} data-testid="vp-sm-p-search" />
    <table style={{ width: '100%', borderCollapse: 'collapse' }}><thead><tr>{['المدرس', 'المقرر', 'الساعات المطلوبة', 'المصوَّر (ساعة)', 'مجدول', 'مصوَّر', 'في المونتاج', 'أُنجز', '', ''].map((h, i) => <th key={i} style={th}>{h}</th>)}</tr></thead>
      <tbody>{rows.map((c: any) => { const pct = c.required_hours ? Math.min(100, Math.round((c.recorded_hours / c.required_hours) * 100)) : 0; return (
        <tr key={c.id} data-testid={`vp-sm-p-${c.id}`}><td style={td}>{c.teacher_name}</td><td style={td}>{c.course_name}<div style={{ fontSize: 11, color: '#94a3b8' }}>{c.department_name}</div></td>
          <td style={td}>{c.required_hours}</td><td style={td}>{c.recorded_hours}</td><td style={td}>{c.scheduled}</td><td style={td}>{c.filmed}</td><td style={td}>{c.editing}</td><td style={td}>{c.edited}</td>
          <td style={{ ...td, minWidth: 120 }}><div style={{ height: 8, background: '#eef2f7', borderRadius: 99 }}><div style={{ height: 8, width: `${pct}%`, background: '#4f46e5', borderRadius: 99 }} /></div><span style={{ fontSize: 11 }}>{pct}%</span></td>
          <td style={td}><button onClick={() => setNotes({ contract_id: c.id, teacher_name: c.teacher_name })} style={btn('#eef2ff', { color: '#3730a3', padding: '3px 8px' })} data-testid={`vp-sm-p-notes-${c.id}`}>ملاحظة</button></td></tr>); })}</tbody></table>
    {notes && <NotesModal s={notes} tpl={ops?.note_templates || []} onClose={() => setNotes(null)} />}
  </div>);
};

const Delays = () => {
  const [d, setD] = useState<any>(null);
  useEffect(() => { api.get(vp('/studio/delays')).then((r) => setD(r.data)); }, []);
  if (!d) return <Empty text="…" />;
  const T = ({ rows, testID }: any) => !rows.length ? <Empty text="لا يوجد" /> : <table style={{ width: '100%', borderCollapse: 'collapse' }} data-testid={testID}><tbody>{rows.map((s: any) => (
    <tr key={s.id}><td style={td}>{s.date}</td><td style={td}>{s.teacher_name}</td><td style={td}>{s.course_name} · م{s.lecture_no}</td><td style={td}>{s.handoff ? `${s.handoff.status_ar} منذ ${String(s.handoff.sent_at).slice(0, 10)}` : s.status_ar}</td></tr>))}</tbody></table>;
  return (<><div style={card}><b>في المونتاج أكثر من {d.delay_days} أيام</b><T rows={d.late_editing} testID="vp-sm-late" /></div>
    <div style={card}><b>مصوَّرة وبياناتها ناقصة</b><T rows={d.missing_details} testID="vp-sm-missing" /></div></>);
};

const Settings = ({ ops, onSaved }: { ops: any; onSaved: (x: any) => void }) => {
  const [f, setF] = useState({ ...ops, cut_reasons: ops.cut_reasons.join('\n'), note_templates: ops.note_templates.join('\n') }); const [m, setM] = useState('');
  const save = async () => { const r = await api.put(vp('/ops/settings'), { ...f, rewind_sec: +f.rewind_sec, delay_days: +f.delay_days, cut_reasons: f.cut_reasons.split('\n'), note_templates: f.note_templates.split('\n') }); onSaved(r.data); setM('تم الحفظ'); };
  return (<div style={card} data-testid="vp-sm-settings">
    <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap' }}>
      <div><span style={lbl}>الإرجاع التلقائي عند الضغط (ثانية)</span><input type="number" style={{ ...inp, width: 120 }} value={f.rewind_sec} onChange={(e) => setF({ ...f, rewind_sec: e.target.value })} data-testid="vp-sm-s-rewind" /></div>
      <div><span style={lbl}>التأخر في المونتاج (يوم)</span><input type="number" style={{ ...inp, width: 120 }} value={f.delay_days} onChange={(e) => setF({ ...f, delay_days: e.target.value })} data-testid="vp-sm-s-delay" /></div></div>
    <span style={lbl}>أسباب الانقطاع (سطر لكل سبب)</span><textarea style={{ ...inp, height: 100 }} value={f.cut_reasons} onChange={(e) => setF({ ...f, cut_reasons: e.target.value })} data-testid="vp-sm-s-reasons" />
    <span style={lbl}>ملاحظات جاهزة للمدرس (سطر لكل ملاحظة)</span><textarea style={{ ...inp, height: 100 }} value={f.note_templates} onChange={(e) => setF({ ...f, note_templates: e.target.value })} data-testid="vp-sm-s-templates" />
    <button onClick={save} style={btn('#16a34a', { marginTop: 8 })} data-testid="vp-sm-s-save">حفظ</button> <span style={{ color: '#16a34a' }}>{m}</span>
  </div>);
};

/** 🎬 مدير الأستوديو */
export default function VpStudioManager() {
  const router = useRouter(); const [tab, setTab] = useState('board'); const [ops, setOps] = useState<any>(null); const [err, setErr] = useState('');
  useEffect(() => { api.get(vp('/ops/settings')).then((r) => setOps(r.data)).catch((e) => setErr(errOf(e))); }, []);
  const tabs = [['board', 'لوحة اليوم'], ['progress', 'متابعة الإنجاز'], ['delays', 'المتأخرات'], ['settings', 'الإعدادات']];
  return (
    <CorrPage title="🎬 مدير الأستوديو" subtitle="لوحة اليوم، الإنجاز، الملاحظات للمدرس، التقييم الداخلي، والمتأخرات" testID="vp-sm-page" hideNav loading={!ops && !err}>
      {err ? <Empty text={err} /> : ops && <div style={{ direction: 'rtl' }}>
        <div style={{ display: 'flex', gap: 6, marginBottom: 10, flexWrap: 'wrap' }}>
          {tabs.map(([k, l]) => <button key={k} onClick={() => setTab(k)} style={btn(tab === k ? '#0f2440' : '#fff', { color: tab === k ? '#fff' : '#0f2440', border: '1px solid #cbd5e1' })} data-testid={`vp-sm-tab-${k}`}>{l}</button>)}
          <span style={{ flex: 1 }} /><button onClick={() => router.push('/vp-editing' as any)} style={btn('#4f46e5')} data-testid="vp-sm-open-editing">🎞️ المونتاج</button></div>
        {tab === 'board' && <Board ops={ops} go={(p) => router.push(p as any)} />}
        {tab === 'progress' && <Progress ops={ops} />}
        {tab === 'delays' && <Delays />}
        {tab === 'settings' && <Settings ops={ops} onSaved={setOps} />}
      </div>}
    </CorrPage>
  );
}
