import React, { useEffect, useState } from 'react';
import api from '../src/services/api';
import { CorrPage, Badge, Empty, btn, card, td, th } from '../src/components/corr/CorrUI';
import { errOf, serverName, vp } from '../src/components/vp/vpUi';
import { downloadBlob } from '../src/utils/exportName';

const HC: Record<string, string> = { sent: '#d97706', received: '#0891b2', editing: '#4f46e5', done: '#16a34a', returned: '#b91c1c' };
const fmt = (s: number | null) => { if (s == null) return '—'; const v = Math.round(s); return `${Math.floor(v / 60)}:${String(v % 60).padStart(2, '0')}`; };

const Log = ({ sid }: { sid: string }) => {
  const [r, setR] = useState<any>(null);
  useEffect(() => { api.get(vp(`/sessions/${sid}/rec`)).then((x) => setR(x.data.rec)).catch(() => setR({ files: [] })); }, [sid]);
  if (!r) return <div style={{ color: '#94a3b8' }}>…</div>;
  const off = r.offset || 0; const rows = (r.files || []).flatMap((f: any) => (f.events || []).map((e: any) => ({ ...e, no: f.no })));
  if (!rows.length) return <div style={{ color: '#94a3b8', fontSize: 12 }}>لا توجد انقطاعات مسجلة</div>;
  return <div style={{ overflowX: 'auto' }}><table style={{ width: '100%', borderCollapse: 'collapse', minWidth: 560 }}><thead><tr>{['الملف', 'النوع', 'من → إلى', 'وقت الضغط', 'السبب', 'ملاحظة'].map((h) => <th key={h} style={th}>{h}</th>)}</tr></thead><tbody>{rows.map((e: any) => (
    <tr key={e.id}><td style={td}>ملف {e.no}</td><td style={td}>{e.type === 'cut' ? '⏸ انقطاع' : '📍 علامة'}</td>
      <td style={{ ...td, direction: 'ltr', fontWeight: 800 }}>{e.type === 'cut' ? `${fmt(e.at + off)} → ${fmt(e.end == null ? null : e.end + off)}` : fmt(e.at + off)}</td>
      <td style={{ ...td, fontSize: 11, color: '#94a3b8', direction: 'ltr' }}>ضُغط {fmt(e.press + off)}</td><td style={td}>{e.reason}</td><td style={td}>{e.note}</td></tr>))}</tbody></table></div>;
};

/** 🎞️ المونتاج — الوارد من الأستوديو مع الرابط والملاحظات وسجل الانقطاعات */
export default function VpEditing() {
  const [items, setItems] = useState<any[]>([]); const [st, setSt] = useState('sent'); const [open, setOpen] = useState(''); const [err, setErr] = useState(''); const [busy, setBusy] = useState(true);
  const load = () => api.get(vp('/editing/queue'), { params: { status: st } }).then((r) => setItems(r.data.items)).catch((e) => setErr(errOf(e))).finally(() => setBusy(false));
  useEffect(() => { load(); }, [st]); // eslint-disable-line
  const act = async (sid: string, action: string) => {
    const note = action === 'return' ? window.prompt('سبب الإرجاع للأستوديو:') : '';
    if (action === 'return' && !note?.trim()) return;
    try { await api.post(vp(`/sessions/${sid}/editing`), { action, note }); load(); } catch (e) { window.alert(errOf(e)); }
  };
  const dl = async (sid: string, f: string) => { const r = await api.get(vp(`/sessions/${sid}/markers`), { params: { fmt: f }, responseType: 'blob' }); downloadBlob(r.data, serverName(r, `markers.${f}`), f === 'csv' ? 'text/csv' : 'text/plain'); };
  return (
    <CorrPage title="🎞️ المونتاج" subtitle="المواعيد المسلّمة من الأستوديو — الرابط والملاحظات وسجل الانقطاعات (لا يراها المدرس)" testID="vp-editing-page" hideNav loading={busy}>
      <div style={{ display: 'flex', gap: 6, marginBottom: 10, direction: 'rtl', flexWrap: 'wrap' }}>
        {[['sent', '⏳ منتظر الاستلام'], ['received', 'مستلم'], ['editing', 'قيد المونتاج'], ['done', 'تم المونتاج'], ['returned', 'مُعاد للأستوديو'], ['', 'الكل']].map(([k, l]) => (
          <button key={k} onClick={() => setSt(k)} style={btn(st === k ? '#0f2440' : '#fff', { color: st === k ? '#fff' : '#0f2440', border: '1px solid #cbd5e1' })} data-testid={`vp-ed-f-${k || 'all'}`}>{l}</button>))}
      </div>
      {!!err && <div style={{ ...card, color: '#b91c1c' }}>{err}</div>}
      {!items.length ? <Empty text="لا توجد مواعيد" /> : <div style={{ direction: 'rtl' }}>{items.map((s) => { const h = s.handoff || {}; return (
        <div key={s.id} style={{ ...card, borderColor: s.late ? '#fca5a5' : '#e6eaf0' }} data-testid={`vp-ed-row-${s.id}`}>
          <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
            <b>{s.teacher_name}</b><span>· {s.course_name} · م{s.lecture_no} {s.lecture_title}</span><span style={{ fontSize: 12, color: '#64748b' }}>{s.date} · {s.ref_no}</span>
            <Badge text={h.status_ar} color={HC[h.status]} testID={`vp-ed-status-${s.id}`} />{s.late && <Badge text="متأخر" color="#b91c1c" />}<span style={{ flex: 1 }} />
            {h.status === 'sent' && <button onClick={() => act(s.id, 'receive')} style={btn('#0891b2')} data-testid={`vp-ed-receive-${s.id}`}>استلمت</button>}
            {['sent', 'received'].includes(h.status) && <button onClick={() => act(s.id, 'start')} style={btn('#4f46e5')} data-testid={`vp-ed-start-${s.id}`}>بدأت</button>}
            {['received', 'editing'].includes(h.status) && <button onClick={() => act(s.id, 'done')} style={btn('#16a34a')} data-testid={`vp-ed-done-${s.id}`}>أنجزت</button>}
            {['sent', 'received', 'editing'].includes(h.status) && <button onClick={() => act(s.id, 'return')} style={btn('#fee2e2', { color: '#b91c1c' })} data-testid={`vp-ed-return-${s.id}`}>إرجاع للأستوديو</button>}
          </div>
          <div style={{ fontSize: 12.5, marginTop: 6, display: 'flex', gap: 14, flexWrap: 'wrap' }}>
            <span>الملفات: {h.files_count}</span>{h.link ? <a href={h.link} target="_blank" rel="noreferrer" data-testid={`vp-ed-link-${s.id}`}>رابط الخام ↗</a> : <span style={{ color: '#94a3b8' }}>تسليم مباشر (بلا رابط)</span>}
            <span>سلّمه: {h.sent_by} · {String(h.sent_at || '').slice(0, 16).replace('T', ' ')}</span>{h.note && <span>📝 {h.note}</span>}
            {h.status === 'returned' && <span style={{ color: '#b91c1c' }}>سبب الإرجاع: {h.return_reason}</span>}
          </div>
          <div style={{ display: 'flex', gap: 6, marginTop: 6 }}>
            <button onClick={() => setOpen(open === s.id ? '' : s.id)} style={btn('#f1f5f9', { color: '#0f2440' })} data-testid={`vp-ed-log-${s.id}`}>سجل الانقطاعات ({s.rec_events})</button>
            {s.rec_events > 0 && <><button onClick={() => dl(s.id, 'csv')} style={btn('#475569')} data-testid={`vp-ed-csv-${s.id}`}>علامات CSV</button><button onClick={() => dl(s.id, 'edl')} style={btn('#475569')} data-testid={`vp-ed-edl-${s.id}`}>علامات EDL</button></>}
          </div>
          {open === s.id && <div style={{ marginTop: 6 }}><Log sid={s.id} /></div>}
        </div>); })}</div>}
    </CorrPage>
  );
}
