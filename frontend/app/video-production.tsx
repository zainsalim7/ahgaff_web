import React, { useCallback, useEffect, useState } from 'react';
import api from '../src/services/api';
import { useAuth } from '../src/contexts/AuthContext';
import { CorrPage, Badge, Empty, Modal, btn, card, inp, td, th } from '../src/components/corr/CorrUI';
import { Bar, C_COLOR, errOf, flowOf, money, sColor, vp } from '../src/components/vp/vpUi';
import { ContractForm } from '../src/components/vp/ContractForm';
import { ContractDetail } from '../src/components/vp/ContractDetail';
import { SessionForm } from '../src/components/vp/SessionForm';
import { SessionDetail } from '../src/components/vp/SessionDetail';
import { VpSettings } from '../src/components/vp/VpSettings';
import { useRouter } from 'expo-router';
import { VpStatement } from '../src/components/vp/VpStatement';
import { BulkBar, BulkAction, SelBox, useSelection } from '../src/components/corr/BulkBar';

const Kpi = ({ l, v, c, on, active, testID }: any) => (
  <div onClick={on} style={{ ...card, flex: 1, minWidth: 130, marginBottom: 0, cursor: on ? 'pointer' : 'default', textAlign: 'center', borderWidth: 2, borderColor: active ? c : '#e6eaf0' }} data-testid={testID}>
    <div style={{ fontSize: 12, color: '#64748b' }}>{l}</div><div style={{ fontSize: 22, fontWeight: 900, color: c }}>{v}</div>
  </div>
);

const ContractsTab = ({ settings, canManage, openSession }: any) => {
  const [f, setF] = useState({ status: '', q: '' }); const [data, setData] = useState<any>({ items: [], kpis: {} });
  const [edit, setEdit] = useState<any>(null); const [open, setOpen] = useState(''); const [err, setErr] = useState(''); const [pg, setPg] = useState(0); const [grp, setGrp] = useState('pending');
  useEffect(() => setPg(0), [f, grp]);
  const G: Record<string, (c: any) => boolean> = { active: (c) => c.status === 'issued', late: (c) => c.status === 'issued' && c.progress.days_left < 0,
    pending: (c) => ['sent', 'returned', 'teacher_accepted'].includes(c.status), stalled: (c) => c.progress.stalled > 0 };
  const list = grp ? data.items.filter(G[grp]) : data.items;
  const PER = 10; const pages = Math.max(1, Math.ceil(list.length / PER)); const shown = list.slice(pg * PER, pg * PER + PER);
  const tg = (g: string) => setGrp(grp === g ? '' : g);
  const load = useCallback(() => api.get(vp('/contracts'), { params: f }).then((r) => { setData(r.data); setErr(''); }).catch((e) => setErr(errOf(e))), [f]);
  useEffect(() => { const t = setTimeout(load, 250); return () => clearTimeout(t); }, [load]);
  const k = data.kpis; const S = useSelection();
  useEffect(() => S.clear(), [f, grp]); // eslint-disable-line react-hooks/exhaustive-deps
  const st = (action: string) => (c: any) => api.post(vp(`/contracts/${c.id}/status`), { action, note: '' });
  const col = (v: boolean) => (c: any) => api.post(vp(`/contracts/${c.id}/app-collapse`), { collapsed: v });
  const BA: BulkAction[] = [
    { key: 'send', label: 'إرسال للمدرس للموافقة', color: '#d97706', ok: (c) => ['draft', 'returned'].includes(c.status), run: st('send') },
    { key: 'issue', label: 'تأكيد التعميد', color: '#16a34a', ok: (c) => c.status === 'teacher_accepted', run: st('issue'), confirm: 'تأكيد التعميد (ملزم)' },
    { key: 'complete', label: 'إنهاء (مكتمل)', color: '#2563eb', ok: (c) => c.status === 'issued', run: st('complete') },
    { key: 'collapse', label: '🙈 إخفاء من تطبيق المدرس', color: '#7c3aed', ok: (c) => c.status === 'completed' && !c.app_collapsed, run: col(true) },
    { key: 'uncollapse', label: '👁 إظهاره كاملاً', color: '#6d28d9', ok: (c) => c.status === 'completed' && !!c.app_collapsed, run: col(false) }];
  const selItems = list.filter((c: any) => S.sel.has(c.id)); const allShown = shown.length > 0 && shown.every((c: any) => S.sel.has(c.id));
  return (
    <div data-testid="vp-contracts-tab">
      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginBottom: 12 }}>
        <Kpi l="كل العقود" v={data.items.length} c="#0f2440" active={!grp} on={() => setGrp('')} testID="vp-kpi-all" />
        <Kpi l="بانتظار المدرس/التعميد" v={k.pending_teacher || 0} c="#d97706" active={grp === 'pending'} on={() => tg('pending')} testID="vp-kpi-pending" />
        <Kpi l="عقود سارية" v={k.active || 0} c="#16a34a" active={grp === 'active'} on={() => tg('active')} testID="vp-kpi-active" />
        <Kpi l="متأخرة عن المهلة" v={k.late || 0} c="#b91c1c" active={grp === 'late'} on={() => tg('late')} testID="vp-kpi-late" />
        <Kpi l="فيها تسجيلات متوقفة" v={data.items.filter(G.stalled).length} c="#b45309" active={grp === 'stalled'} on={() => tg('stalled')} testID="vp-kpi-stalled" />
      </div>
      <div style={card}>
        <div style={{ display: 'flex', gap: 8, marginBottom: 10, flexWrap: 'wrap' }}>
          <input style={{ ...inp, width: 260 }} placeholder="بحث بالمعلم / المقرر / رقم العقد" value={f.q} onChange={(e) => setF({ ...f, q: e.target.value })} data-testid="vp-c-search" />
          <select style={{ ...inp, width: 170 }} value={f.status} onChange={(e) => { setF({ ...f, status: e.target.value }); if (e.target.value) setGrp(''); }} data-testid="vp-c-status"><option value="">كل الحالات</option><option value="draft">مسودة</option><option value="sent">بانتظار موافقة المدرس</option><option value="returned">أعاده المدرس</option><option value="teacher_accepted">بانتظار التعميد</option><option value="issued">معمّد / ساري</option><option value="completed">منتهٍ</option><option value="terminated">ملغى</option></select>
          <span style={{ flex: 1 }} />
          {canManage && <button onClick={() => setEdit({})} style={btn('#16a34a')} data-testid="vp-c-new">+ عقد جديد</button>}
        </div>
        {!!err && <div style={{ color: '#b91c1c' }} data-testid="vp-c-error">{err}</div>}
        {canManage && <BulkBar items={selItems} actions={BA} onClear={S.clear} onDone={load} prefix="vp-c" />}
        {list.length === 0 ? <Empty text={grp ? 'لا توجد عقود في هذا الفلتر — اضغط «كل العقود»' : 'لا توجد عقود'} /> : (
          <div style={{ overflowX: 'auto' }}><table style={{ width: '100%', borderCollapse: 'collapse' }}>
            <thead><tr>{canManage && <th style={{ ...th, width: 30 }}><SelBox checked={allShown} onChange={(v) => S.setMany(shown.map((c: any) => c.id), v)} testID="vp-c-sel-all" /></th>}{['رقم العقد', 'المدرس', 'المقرر / القسم', 'المهلة', 'الإنجاز', 'الحالة'].map((h) => <th key={h} style={th}>{h}</th>)}</tr></thead>
            <tbody>{shown.map((c: any) => { const p = c.progress; const late = c.status === 'issued' && p.days_left < 0; return (
              <tr key={c.id} onClick={() => setOpen(c.id)} style={{ cursor: 'pointer', background: S.sel.has(c.id) ? '#f0f9ff' : undefined }} data-testid={`vp-c-row-${c.id}`}>
                {canManage && <td style={td}><SelBox checked={S.sel.has(c.id)} onChange={() => S.toggle(c.id)} testID={`vp-c-sel-${c.id}`} /></td>}
                <td style={{ ...td, fontWeight: 800 }}>{c.ref_no}</td><td style={td}>{c.teacher_name}</td>
                <td style={td}>{c.course_name}<div style={{ fontSize: 10.5, color: '#64748b' }}>{c.department_name}</div></td>
                <td style={td}>{c.end_date}<div style={{ fontSize: 10.5, color: late ? '#b91c1c' : '#64748b', fontWeight: late ? 800 : 400 }}>{p.days_left == null ? '' : late ? `متأخر ${-p.days_left} يوم` : `متبقٍ ${p.days_left} يوم`}</div></td>
                <td style={{ ...td, minWidth: 150 }}><Bar pct={p.percent} color={late ? '#b91c1c' : '#16a34a'} /><div style={{ marginTop: 3 }}><Bar pct={p.production_percent} color="#7c3aed" /></div><div style={{ fontSize: 10.5, color: '#64748b', marginTop: 3 }}>{p.recorded_hours}/{p.required_hours} ساعة · إنتاج {p.production_percent}% · {p.items_accepted} بند مقبول{p.stalled ? ` · ⛔ ${p.stalled}` : ''}</div></td>
                <td style={td}><Badge text={c.status_ar} color={C_COLOR[c.status]} />{c.app_collapsed && c.status === 'completed' && <div style={{ fontSize: 10.5, color: '#7c3aed', marginTop: 3 }} data-testid={`vp-c-collapsed-${c.id}`}>🙈 ملخص فقط في التطبيق</div>}</td>
              </tr>); })}</tbody>
          </table>
          {pages > 1 && <div style={{ display: 'flex', gap: 4, justifyContent: 'center', alignItems: 'center', marginTop: 10, flexWrap: 'wrap' }} data-testid="vp-c-pager">
            <button disabled={pg === 0} onClick={() => setPg(pg - 1)} style={btn('#f1f5f9', { color: '#0f2440', opacity: pg === 0 ? 0.4 : 1, padding: '4px 10px' })} data-testid="vp-c-prev">السابق</button>
            {Array.from({ length: pages }, (_, i) => <button key={i} onClick={() => setPg(i)} style={btn(i === pg ? '#0f2440' : '#f1f5f9', { color: i === pg ? '#fff' : '#0f2440', padding: '4px 10px', minWidth: 34 })} data-testid={`vp-c-page-${i + 1}`}>{i + 1}</button>)}
            <button disabled={pg >= pages - 1} onClick={() => setPg(pg + 1)} style={btn('#f1f5f9', { color: '#0f2440', opacity: pg >= pages - 1 ? 0.4 : 1, padding: '4px 10px' })} data-testid="vp-c-next">التالي</button>
            <span style={{ fontSize: 12, color: '#64748b', marginInlineStart: 8 }}>{list.length} عقد</span>
          </div>}</div>)}
      </div>
      {edit && <Modal title={edit.id ? `تعديل العقد ${edit.ref_no}` : 'عقد إنتاج مرئي جديد'} onClose={() => setEdit(null)} width={900} testID="vp-c-form-modal" closeOnOverlay={false}>
        <ContractForm initial={edit.id ? edit : undefined} settings={settings} onDone={() => { setEdit(null); load(); }} /></Modal>}
      {open && !edit && <Modal title="تفاصيل العقد ومتابعة التنفيذ" onClose={() => setOpen('')} width={980} testID="vp-c-detail-modal">
        <ContractDetail id={open} settings={settings} onEdit={(c) => setEdit(c)} onChanged={load} onOpenSession={openSession} /></Modal>}
    </div>
  );
};

const todayStr = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`; };
const REC_OK = (s: any, _settings?: any) => s.status === 'confirmed' && !s.rec_ended;
const recBtn = (s: any) => <a href={`/vp-recorder?id=${s.id}`} onClick={(e) => e.stopPropagation()} style={{ ...btn('#16a34a', { padding: '6px 10px', fontSize: 12 }), textDecoration: 'none', whiteSpace: 'nowrap' }} data-testid={`vp-s-rec-${s.id}`}>🎥 تصوير جارٍ</a>;

const TodayStrip = ({ settings, openSession, reloadKey }: any) => {
  const [items, setItems] = useState<any[]>([]);
  useEffect(() => { const d = todayStr(); api.get(vp('/sessions'), { params: { date_from: d, date_to: d } }).then((r) => setItems((r.data.items || []).filter((s: any) => !['rejected', 'cancelled'].includes(s.status)).sort((a: any, b: any) => a.start.localeCompare(b.start)))).catch(() => {}); }, [reloadKey]);
  const sName = (id: string) => (settings?.studios || []).find((s: any) => s.id === id)?.name || '—';
  return (
    <div style={{ ...card, borderRight: '4px solid #16a34a' }} data-testid="vp-today-strip">
      <strong>🎬 تصوير اليوم</strong>
      {items.length === 0 ? <div style={{ color: '#64748b', fontSize: 13, marginTop: 6 }} data-testid="vp-today-empty">لا توجد مواعيد تصوير اليوم</div> : (
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, marginTop: 8 }}>{items.map((s) => (
          <div key={s.id} onClick={() => openSession(s.id)} style={{ border: '1px solid #e2e8f0', borderRadius: 12, padding: '8px 12px', cursor: 'pointer', display: 'flex', gap: 10, alignItems: 'center' }} data-testid={`vp-today-${s.id}`}>
            <div><div style={{ fontWeight: 800 }} dir="ltr">{s.start} – {s.end}</div><div style={{ fontSize: 12 }}>{sName(s.studio_id)} · {s.teacher_name}</div><div style={{ fontSize: 11, color: '#64748b' }}>م{s.lecture_no} {s.lecture_title} · {s.status_ar}</div></div>
            {REC_OK(s, settings) && recBtn(s)}
          </div>))}</div>)}
    </div>
  );
};

const StudioTab = ({ settings, canStudio, openSession, reloadKey }: any) => {
  const [f, setF] = useState({ status: '', studio_id: '', date_from: '', date_to: '', q: '', details: '' }); const [data, setData] = useState<any>({ items: [], counts: {} });
  const [form, setForm] = useState(false); const [err, setErr] = useState('');
  const load = useCallback(() => api.get(vp('/sessions'), { params: f }).then((r) => { setData(r.data); setErr(''); }).catch((e) => setErr(errOf(e))), [f]);
  useEffect(() => { const t = setTimeout(load, 250); return () => clearTimeout(t); }, [load, reloadKey]);
  const sName = (id: string) => (settings?.studios || []).find((s: any) => s.id === id)?.name || '—';
  const c = data.counts;
  return (
    <div data-testid="vp-studio-tab">
      {canStudio && <TodayStrip settings={settings} openSession={openSession} reloadKey={reloadKey} />}
      <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginBottom: 12 }}>
        {[...flowOf(settings), ['stalled', 'متوقف']].map(([k, l]) => <Kpi key={k} l={l} v={c[k] || 0} c={sColor(settings, k)} active={f.status === k} on={() => setF({ ...f, status: f.status === k ? '' : k })} testID={`vp-s-kpi-${k}`} />)}
      </div>
      <div style={card}>
        <div style={{ display: 'flex', gap: 8, marginBottom: 10, flexWrap: 'wrap' }}>
          <input style={{ ...inp, width: 230 }} placeholder="بحث بالمعلم / المقرر / المحاضرة" value={f.q} onChange={(e) => setF({ ...f, q: e.target.value })} data-testid="vp-s-search" />
          <select style={{ ...inp, width: 150 }} value={f.studio_id} onChange={(e) => setF({ ...f, studio_id: e.target.value })} data-testid="vp-s-studio"><option value="">كل الأستوديوهات</option>{(settings?.studios || []).map((s: any) => <option key={s.id} value={s.id}>{s.name}</option>)}</select>
          <input type="date" style={{ ...inp, width: 150 }} value={f.date_from} onChange={(e) => setF({ ...f, date_from: e.target.value })} data-testid="vp-s-from" />
          <input type="date" style={{ ...inp, width: 150 }} value={f.date_to} onChange={(e) => setF({ ...f, date_to: e.target.value })} data-testid="vp-s-to" />
          <select style={{ ...inp, width: 140 }} value={f.details} onChange={(e) => setF({ ...f, details: e.target.value })} data-testid="vp-s-details-filter"><option value="">كل البيانات</option><option value="missing">بيانات ناقصة</option><option value="done">بيانات مكتملة</option></select>
          <span style={{ flex: 1 }} />
          {canStudio && <button onClick={() => setForm(true)} style={btn('#16a34a')} data-testid="vp-s-new">+ حجز تسجيل</button>}
        </div>
        {!!err && <div style={{ color: '#b91c1c' }} data-testid="vp-s-error">{err}</div>}
        {data.items.length === 0 ? <Empty text="لا توجد حجوزات بهذه الفلاتر" /> : (
          <div style={{ overflowX: 'auto' }}><table style={{ width: '100%', borderCollapse: 'collapse' }}>
            <thead><tr>{['الموعد', 'الأستوديو', 'المعلم', 'المقرر', 'المحاضرة / الجزء', 'الملحقات', 'البيانات', 'المرحلة', ...(canStudio ? [''] : [])].map((h) => <th key={h} style={th}>{h}</th>)}</tr></thead>
            <tbody>{data.items.map((s: any) => (
              <tr key={s.id} onClick={() => openSession(s.id)} style={{ cursor: 'pointer' }} data-testid={`vp-s-row-${s.id}`}>
                <td style={{ ...td, fontWeight: 800 }}>{s.date}<div style={{ fontSize: 10.5, color: '#64748b' }} dir="ltr">{s.start} – {s.end}</div></td><td style={td}>{sName(s.studio_id)}</td>
                <td style={td}>{s.teacher_name}</td><td style={td}>{s.course_name}</td><td style={td}>م{s.lecture_no}: {s.lecture_title}<div style={{ fontSize: 10.5, color: '#64748b' }}>الجزء {s.part_no}/{s.parts_count}</div></td>
                <td style={td}>{s.materials_delivered ? '📎 مستلمة' : (s.files || []).length ? <span style={{ color: '#0369a1', fontWeight: 700 }} data-testid={`vp-s-files-${s.id}`}>📎 {s.files.length} مرفق</span> : '—'}</td>
                <td style={td} data-testid={`vp-s-details-${s.id}`}>{s.details_done ? <span style={{ color: '#16a34a', fontWeight: 800 }}>مكتملة</span> : <span style={{ color: '#b45309' }}>ناقصة</span>}{s.source === 'plan' && <div style={{ fontSize: 10.5, color: '#4f46e5' }}>🗓️ من البرنامج{s.teacher_ready ? ' · ✋ جاهز' : ''}</div>}</td>
                <td style={{ ...td, minWidth: 140 }}><Badge text={s.status_ar} color={sColor(settings, s.status)} /><div style={{ marginTop: 4 }}><Bar pct={s.pct} color={sColor(settings, s.status)} /></div>{s.stalled && <div style={{ fontSize: 10.5, color: '#b91c1c', fontWeight: 800 }}>⛔ {s.stalled.reason}</div>}</td>
                {canStudio && <td style={td}>{REC_OK(s, settings) && recBtn(s)}</td>}
              </tr>))}</tbody>
          </table></div>)}
      </div>
      {form && <Modal title="نموذج تسجيل محاضرة في الأستوديو" onClose={() => setForm(false)} width={860} testID="vp-s-form-modal" closeOnOverlay={false}>
        <SessionForm settings={settings} onDone={() => { setForm(false); load(); }} /></Modal>}
    </div>
  );
};

export default function VideoProductionPage() {
  const { hasPermission, user } = useAuth();
  const canManage = hasPermission('vp_manage_contracts'); const canStudio = hasPermission('vp_studio');
  const router = useRouter(); const canPlan = hasPermission('vp_manage_plan');
  const canMgr = hasPermission('vp_studio_manager'); const canStmt = user?.role === 'admin' || hasPermission('vp_payments');
  const allowed = canManage || canStudio || canMgr || hasPermission('vp_view') || hasPermission('vp_payments');
  const studioOnly = canStudio && !canManage && !canMgr && !canPlan && !hasPermission('vp_view') && !hasPermission('vp_payments') && !hasPermission('vp_editor');
  const [tab, setTab] = useState<'contracts' | 'studio' | 'statement' | 'settings'>(studioOnly ? 'studio' : 'contracts');
  const [settings, setSettings] = useState<any>(null); const [sess, setSess] = useState(''); const [rk, setRk] = useState(0);
  useEffect(() => { if (allowed) api.get(vp('/settings')).then((r) => setSettings(r.data)).catch(() => {}); }, [allowed]);
  const tabs = (studioOnly ? [['studio', 'مواعيد الأستوديو']] : [['contracts', 'العقود والمتابعة'], ['studio', 'الأستوديو ومسيرة التسجيل'], ...(canStmt ? [['statement', '💰 كشف الحساب']] : []), ...(canManage || canMgr ? [['settings', 'الإعدادات']] : [])]) as [typeof tab, string][];
  return (
    <CorrPage title="🎬 الإنتاج المرئي" subtitle="عقود المعلمين للتسجيل المرئي — البنود والمستحقات، حجز الأستوديوهات، ومسيرة كل محاضرة من التصوير حتى النشر" testID="vp-page" hideNav loading={allowed && !settings}>
      {!allowed ? <Empty text="ليس لديك صلاحية للوصول إلى الإنتاج المرئي" /> : (<>
        <div style={{ display: 'flex', gap: 6, marginBottom: 12, direction: 'rtl' }}>
          {canPlan && <button onClick={() => router.push('/vp-plan' as any)} style={btn('#4f46e5')} data-testid="vp-open-plan">🗓️ برنامج التصوير</button>}
          {tabs.map(([k, l]) => <button key={k} onClick={() => setTab(k)} style={btn(tab === k ? '#0f2440' : '#e2e8f0', { color: tab === k ? '#fff' : '#0f2440' })} data-testid={`vp-tab-${k}`}>{l}</button>)}
        </div>
        {tab === 'contracts' && <ContractsTab settings={settings} canManage={canManage} openSession={setSess} />}
        {tab === 'studio' && <StudioTab settings={settings} canStudio={canStudio} openSession={setSess} reloadKey={rk} />}
        {tab === 'statement' && canStmt && <VpStatement />}
        {tab === 'settings' && settings && (canManage || canMgr) && <VpSettings settings={settings} onSaved={setSettings} />}
        {sess && <Modal title="مسيرة تسجيل الجزء" onClose={() => setSess('')} width={900} testID="vp-s-detail-modal"><SessionDetail id={sess} settings={settings} onChanged={() => setRk((x) => x + 1)} /></Modal>}
      </>)}
    </CorrPage>
  );
}
