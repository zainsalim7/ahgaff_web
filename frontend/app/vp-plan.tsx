import React, { useCallback, useEffect, useState } from 'react';
import api from '../src/services/api';
import { useAuth } from '../src/contexts/AuthContext';
import { CorrPage, Badge, btn, card, inp, lbl } from '../src/components/corr/CorrUI';
import { C_COLOR, errOf, vp } from '../src/components/vp/vpUi';
import { AddSlotModal, Conflicts, SessionInfo, TemplateBar, WeekGrid, addDays, iso, pyWd, satOf } from '../src/components/vp/VpWeek';

const uid = () => Math.random().toString(36).slice(2, 12);

const TeacherPicker = ({ items, all, q, setQ, sel, setSel }: any) => {
  const [open, setOpen] = useState(false);
  const cur = all.find((c: any) => c.id === sel) || items.find((c: any) => c.id === sel);
  return (
    <div style={{ position: 'relative', flex: 1, minWidth: 320, maxWidth: 560 }}>
      <input style={inp} placeholder="▾ اختر المدرس — اكتب للبحث بالاسم أو المقرر أو رقم العقد" value={open ? q : cur ? `${cur.teacher_name} — ${cur.course_name} (${cur.ref_no})` : q}
        onFocus={() => { setOpen(true); setQ(''); }} onBlur={() => setTimeout(() => setOpen(false), 150)} onChange={(e) => setQ(e.target.value)} data-testid="vp-plan-search" />
      {open && <div style={{ position: 'absolute', zIndex: 60, top: '100%', insetInline: 0, maxHeight: 340, overflowY: 'auto', background: '#fff', border: '1px solid #e3e7ee', borderRadius: 10, boxShadow: '0 8px 24px rgba(15,23,42,.14)' }} data-testid="vp-plan-dropdown">
        <div onMouseDown={() => setSel('')} style={{ padding: '8px 10px', cursor: 'pointer', color: '#64748b', fontSize: 12 }} data-testid="vp-plan-c-none">— كل المدرسين (الروزنامة فقط) —</div>
        {items.filter((c: any) => c.can_plan).map((c: any) => (
          <div key={c.id} onMouseDown={() => setSel(c.id)} style={{ padding: '8px 10px', cursor: 'pointer', borderTop: '1px solid #f1f5f9', background: sel === c.id ? '#eef2ff' : '#fff' }} data-testid={`vp-plan-c-${c.id}`}>
            <div style={{ display: 'flex', gap: 6 }}><b style={{ fontSize: 13 }}>{c.teacher_name}</b><span style={{ flex: 1 }} /><Badge text={c.status === 'issued' ? 'معتمد' : 'وافق المدرس'} color={C_COLOR[c.status]} /></div>
            <div style={{ fontSize: 12, color: '#475569' }}>{[c.course_name, c.department_name, c.ref_no].filter(Boolean).join(' · ')}</div>
          </div>))}
      </div>}
    </div>
  );
};

/** 🗓️ برنامج التصوير: روزنامة أسبوعية لكل المدرسين + حصص أسبوعية بضغطة + توليد واعتماد */
export default function VpPlanPage() {
  const { hasPermission, user } = useAuth();
  const allowed = user?.role === 'admin' || hasPermission('vp_manage_plan');
  const [settings, setSettings] = useState<any>(null); const [items, setItems] = useState<any[]>([]); const [all, setAll] = useState<any[]>([]); const [q, setQ] = useState('');
  const [sel, setSel] = useState(''); const [start, setStart] = useState(satOf(new Date())); const [studio, setStudio] = useState('');
  const [week, setWeek] = useState<any[]>([]); const [lec, setLec] = useState<any>({}); const [plan, setPlan] = useState<any>(null);
  const [add, setAdd] = useState<any>(null); const [ses, setSes] = useState<any>(null); const [conf, setConf] = useState<any[]>([]);
  const [gen, setGen] = useState({ from: '', to: '' }); const [msg, setMsg] = useState<{ ok: boolean; t: string } | null>(null); const [rk, setRk] = useState(0);
  const studios = settings?.studios || [];
  const selTid = plan?.contract?.teacher_id || all.find((c) => c.id === sel)?.teacher_id || '';

  useEffect(() => { if (allowed) api.get(vp('/plan/settings')).then((r) => setSettings(r.data)).catch((e) => { setMsg({ ok: false, t: errOf(e) }); setSettings({ studios: [] }); }); }, [allowed]);
  useEffect(() => { if (!allowed) return; const t = setTimeout(() => api.get(vp('/plan/contracts'), { params: { q } }).then((r) => { setItems(r.data.items); if (!q) setAll(r.data.items); }).catch(() => {}), 250); return () => clearTimeout(t); }, [q, allowed]);
  useEffect(() => { let live = true; if (allowed) api.get(vp('/plan/week'), { params: { start, studio_id: studio } }).then((r) => live && setWeek(r.data.items)).catch((e) => live && setMsg({ ok: false, t: errOf(e) })); return () => { live = false; }; }, [allowed, start, studio, rk]);
  useEffect(() => { let live = true; setLec({}); if (sel) api.get(vp(`/contracts/${sel}/plan/lectures`), { params: { start } }).then((r) => live && setLec(r.data.days)).catch(() => {}); return () => { live = false; }; }, [sel, start]);
  const loadPlan = useCallback(() => { if (sel) api.get(vp(`/contracts/${sel}/plan`)).then((r) => setPlan({ ...r.data, plan: { periods: [], template: [], ...r.data.plan } })).catch((e) => setMsg({ ok: false, t: errOf(e) })); else setPlan(null); }, [sel]);
  useEffect(() => { loadPlan(); setConf([]); }, [loadPlan]);

  const body = (p: any) => ({ periods: p.periods, template: p.template });
  const commit = async (p: any, check: boolean) => {
    setMsg(null); setConf([]);
    try {
      if (check) {
        const pv = (await api.post(vp(`/contracts/${sel}/plan/preview`), body(p))).data;
        const bad = pv.items.filter((o: any) => !o.skipped && !o.past && o.conflict);
        if (bad.length) { setConf(bad); return false; }
      }
      const r = (await api.put(vp(`/contracts/${sel}/plan`), body(p))).data;
      setMsg({ ok: true, t: r.message }); loadPlan(); setRk((x) => x + 1); return true;
    } catch (e) { setMsg({ ok: false, t: errOf(e) }); return false; }
  };
  const p0 = () => plan.plan;
  const saveSlot = async (f: any) => {
    const p = p0();
    if (f.kind === 'weekly') {
      const ok = await commit({ ...p, template: [...(p.template || []), { id: uid(), weekday: pyWd(add.date), start: f.start, minutes: f.minutes, studio_id: f.studio_id }] }, false);
      if (ok) { setAdd(null); setMsg({ ok: true, t: 'أُضيفت الحصة الأسبوعية — حدّد الفترة ثم «توليد واعتماد»' }); }
      return;
    }
    let per = p.periods.find((x: any) => x.name === 'مواعيد مفردة'); const others = p.periods.filter((x: any) => x !== per);
    per = per ? { ...per } : { id: uid(), name: 'مواعيد مفردة', date_from: add.date, date_to: add.date, slots: [], singles: [], skip: [] };
    per.date_from = add.date < per.date_from ? add.date : per.date_from; per.date_to = add.date > per.date_to ? add.date : per.date_to;
    per.singles = [...per.singles, { id: uid(), date: add.date, start: f.start, minutes: f.minutes, studio_id: f.studio_id }];
    await commit({ ...p, periods: [...others, per] }, true); setAdd(null);
  };
  const generate = async () => {
    const p = p0();
    if (!gen.from || !gen.to) return setMsg({ ok: false, t: 'حدّد «من» و«إلى»' });
    if (!(p.template || []).length) return setMsg({ ok: false, t: 'أضف حصة أسبوعية أولاً (اضغط خانة فارغة في الشبكة)' });
    await commit({ ...p, periods: [...p.periods, { id: uid(), name: `توليد ${gen.from} → ${gen.to}`, date_from: gen.from, date_to: gen.to, singles: [], skip: [], slots: p.template.map((t: any) => ({ ...t, id: uid() })) }] }, true);
  };
  const delTemplate = async (t: any) => {
    if (!window.confirm('حذف هذه الحصة الأسبوعية؟ تُلغى مواعيدها القادمة غير المصوَّرة، والمصوَّرة لا تُمس.')) return;
    const p = p0(); const same = (s: any) => s.weekday === t.weekday && s.start === t.start && s.studio_id === t.studio_id;
    const periods = p.periods.map((x: any) => ({ ...x, slots: x.slots.filter((s: any) => !same(s)) })).filter((x: any) => x.slots.length || x.singles.length);
    await commit({ ...p, template: (p.template || []).filter((s: any) => s.id !== t.id), periods }, false);
  };
  const delSession = async (s: any) => {
    if (!window.confirm('حذف هذا الموعد؟ يُلغى ويصل المدرس إشعار.')) return;
    const p = p0(); const k = `${s.date} ${s.start}`;
    await commit({ ...p, periods: p.periods.map((x: any) => ({ ...x, skip: x.skip.includes(k) ? x.skip : [...x.skip, k] })) }, false); setSes(null);
  };

  return (
    <CorrPage title="🗓️ برنامج التصوير" subtitle="روزنامة أسبوعية لكل مواعيد التصوير — اضغط خانة فارغة لإضافة حصة، ثم «توليد واعتماد». لا تمسّ المحاضرات أو الغياب أو النصاب" testID="vp-plan-page" hideNav loading={allowed && !settings}>
      {!allowed ? <div style={card}>ليس لديك صلاحية «إدارة برنامج التصوير»</div> : (<div style={{ direction: 'rtl' }}>
        <div style={{ ...card, display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap' }} data-testid="vp-plan-list">
          <b style={{ fontSize: 13 }}>المدرس</b>
          <TeacherPicker items={items} all={all} q={q} setQ={setQ} sel={sel} setSel={setSel} />
          <select style={{ ...inp, width: 160 }} value={studio} onChange={(e) => setStudio(e.target.value)} data-testid="vp-week-studio"><option value="">كل الأستوديوهات</option>{studios.map((z: any) => <option key={z.id} value={z.id}>{z.name}</option>)}</select>
          <span style={{ flex: 1 }} />
          <button onClick={() => setStart(addDays(start, -7))} style={btn('#f1f5f9', { color: '#0f2440' })} data-testid="vp-week-prev">→ السابق</button>
          <button onClick={() => setStart(satOf(new Date()))} style={btn('#0f2440')} data-testid="vp-week-today">هذا الأسبوع</button>
          <button onClick={() => setStart(addDays(start, 7))} style={btn('#f1f5f9', { color: '#0f2440' })} data-testid="vp-week-next">التالي ←</button>
          <b style={{ fontSize: 12.5 }} data-testid="vp-week-range">{start} — {addDays(start, 6)}</b>
        </div>
        {plan && <div style={{ ...card, display: 'flex', flexDirection: 'column', gap: 10, borderColor: '#c7d2fe' }} data-testid="vp-week-teacher">
          <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}><b>{plan.contract.teacher_name}</b><span style={{ color: '#475569', fontSize: 12.5 }}>· {plan.contract.course_name} · {plan.contract.ref_no}</span>
            <span style={{ fontSize: 11.5, color: '#64748b' }}>— الرمادي 📚 محاضراته من نظام الحضور (للاطلاع)، والمتقطع 🔁 حصصه الأسبوعية غير المولَّدة</span></div>
          <TemplateBar template={plan.plan.template || []} studios={studios} onDel={delTemplate} />
          <div style={{ display: 'flex', gap: 8, alignItems: 'flex-end', flexWrap: 'wrap' }} data-testid="vp-week-gen">
            <div><span style={lbl}>من</span><input type="date" style={{ ...inp, width: 160 }} value={gen.from} onChange={(e) => setGen({ ...gen, from: e.target.value })} data-testid="vp-week-gen-from" /></div>
            <div><span style={lbl}>إلى</span><input type="date" style={{ ...inp, width: 160 }} value={gen.to} onChange={(e) => setGen({ ...gen, to: e.target.value })} data-testid="vp-week-gen-to" /></div>
            <button onClick={generate} style={btn('#16a34a')} data-testid="vp-week-gen-btn">⚡ توليد واعتماد</button>
            <span style={{ fontSize: 11.5, color: '#64748b' }}>يُكشف الاعتراض أولاً (محاضرة للمدرس أو أستوديو محجوز) — لا يُولَّد شيء مع أي اعتراض. عند النجاح تُعتمد المواعيد ويصل المدرس إشعار.</span>
          </div>
        </div>}
        {msg && <div style={{ ...card, color: msg.ok ? '#166534' : '#b91c1c', fontWeight: 700 }} data-testid="vp-week-msg">{msg.t}</div>}
        {conf.length > 0 && <Conflicts list={conf} onClose={() => setConf([])} />}
        {!sel && <div style={{ fontSize: 12, color: '#64748b', margin: '0 4px 6px' }}>اختر مدرساً لإضافة حصص له بالضغط على خانة فارغة، ولعرض محاضراته في الأسبوع.</div>}
        <WeekGrid start={start} items={week} lectures={lec} template={plan?.plan?.template || []} selTid={sel ? selTid : ''} studios={studios}
          onEmpty={(date: string, time: string) => { if (!plan) return; if (!plan.can_plan) return setMsg({ ok: false, t: 'برنامج التصوير بعد موافقة المدرس على العقد فقط' }); setAdd({ date, time }); }}
          onSession={setSes} onTemplate={delTemplate} />
        {add && <AddSlotModal at={add} studios={studios} maxMin={settings?.max_part_minutes || 120} onClose={() => setAdd(null)} onSave={saveSlot} />}
        {ses && <SessionInfo s={ses} studios={studios} onClose={() => setSes(null)}
          onPick={ses.contract_id !== sel && all.some((c) => c.id === ses.contract_id && c.can_plan) ? () => { setSel(ses.contract_id); setSes(null); } : null}
          canDelete={ses.contract_id === sel && ses.source === 'plan' && ['requested', 'confirmed'].includes(ses.status) && ses.date >= iso(new Date())} onDelete={() => delSession(ses)} />}
      </div>)}
    </CorrPage>
  );
}
