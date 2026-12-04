import React, { useEffect, useState } from 'react';
import api from '../src/services/api';
import { useAuth } from '../src/contexts/AuthContext';
import { CorrPage, Badge, Empty, btn, card, inp } from '../src/components/corr/CorrUI';
import { C_COLOR, errOf, vp } from '../src/components/vp/vpUi';
import { VpPlanEditor } from '../src/components/vp/VpPlanEditor';

/** 🗓️ برنامج التصوير — لمسؤول الجدول ومسؤول الإنتاج المرئي (بلا مبالغ) */
export default function VpPlanPage() {
  const { hasPermission, user } = useAuth();
  const allowed = user?.role === 'admin' || hasPermission('vp_manage_plan');
  const [items, setItems] = useState<any[]>([]); const [q, setQ] = useState(''); const [sel, setSel] = useState(''); const [settings, setSettings] = useState<any>(null);
  const [rem, setRem] = useState<boolean | null>(null); const [err, setErr] = useState(''); const [rk, setRk] = useState(0); const [open, setOpen] = useState(false); const [all, setAll] = useState<any[]>([]);
  const cur = all.find((c) => c.id === sel) || items.find((c) => c.id === sel);
  useEffect(() => {
    if (!allowed) return;
    api.get(vp('/plan/settings')).then((r) => { setSettings(r.data); setRem(r.data.title_reminder); }).catch((e) => { setErr(errOf(e)); setSettings({ studios: [] }); });
  }, [allowed]);
  useEffect(() => { if (allowed) { const t = setTimeout(() => api.get(vp('/plan/contracts'), { params: { q } }).then((r) => { setItems(r.data.items); if (!q) setAll(r.data.items); }).catch((e) => setErr(errOf(e))), 250); return () => clearTimeout(t); } }, [q, allowed, rk]);
  const flipRem = async () => { const r = await api.put(vp('/plan/settings'), { title_reminder: !rem }); setRem(r.data.title_reminder); };
  return (
    <CorrPage title="🗓️ برنامج التصوير" subtitle="حصص تصوير أسبوعية أو مفردة ضمن فترات حرة — تظهر للمدرس في جدوله اليومي ومواعيده، ولا تمسّ المحاضرات أو الغياب أو النصاب" testID="vp-plan-page" hideNav loading={allowed && !settings}>
      {!allowed ? <Empty text="ليس لديك صلاحية «إدارة برنامج التصوير»" /> : (
        <div style={{ direction: 'rtl' }}>
          <div style={{ ...card, display: 'flex', gap: 12, alignItems: 'center', flexWrap: 'wrap' }} data-testid="vp-plan-list">
            <b style={{ fontSize: 13 }}>المدرس / العقد</b>
            <div style={{ position: 'relative', flex: 1, minWidth: 320, maxWidth: 560 }}>
              <input style={inp} placeholder="▾ اختر المدرس — اكتب للبحث بالاسم أو المقرر أو رقم العقد" value={open ? q : cur ? `${cur.teacher_name} — ${cur.course_name} (${cur.ref_no})` : q}
                onFocus={() => { setOpen(true); setQ(''); }} onBlur={() => setTimeout(() => setOpen(false), 150)} onChange={(e) => setQ(e.target.value)} data-testid="vp-plan-search" />
              {open && <div style={{ position: 'absolute', zIndex: 60, top: '100%', insetInline: 0, maxHeight: 340, overflowY: 'auto', background: '#fff', border: '1px solid #e3e7ee', borderRadius: 10, boxShadow: '0 8px 24px rgba(15,23,42,.14)' }} data-testid="vp-plan-dropdown">
                {items.length === 0 ? <div style={{ padding: 10, fontSize: 12, color: '#64748b' }}>لا توجد نتائج</div> : items.map((c) => (
                  <div key={c.id} onMouseDown={() => { setSel(c.id); setOpen(false); }} style={{ padding: '8px 10px', cursor: 'pointer', borderBottom: '1px solid #f1f5f9', background: sel === c.id ? '#eef2ff' : '#fff' }} data-testid={`vp-plan-c-${c.id}`}>
                    <div style={{ display: 'flex', gap: 6, alignItems: 'center' }}><b style={{ fontSize: 13 }}>{c.teacher_name}</b><span style={{ flex: 1 }} /><Badge text={c.status === 'issued' ? 'معتمد' : c.status === 'teacher_accepted' ? 'وافق المدرس' : 'مكتمل'} color={C_COLOR[c.status]} />{c.periods > 0 && <Badge text={`${c.periods} فترة`} color="#4f46e5" />}</div>
                    <div style={{ fontSize: 12, color: '#475569' }}>{[c.course_name, c.department_name, c.ref_no].filter(Boolean).join(' · ')}</div>
                  </div>))}
              </div>}
            </div>
            {!!err && <div style={{ color: '#b91c1c' }}>{err}</div>}
            {rem !== null && <label style={{ display: 'flex', gap: 6, alignItems: 'center', fontSize: 12 }}>
              <input type="checkbox" checked={rem} onChange={flipRem} data-testid="vp-plan-reminder" />إشعار واحد للمدرس بعد التصوير إن بقي عنوان المحاضرة فارغاً</label>}
          </div>
          <div>{sel ? <VpPlanEditor key={sel} cid={sel} settings={settings} onSaved={() => setRk((x) => x + 1)} /> : <Empty text="اختر مدرساً من القائمة لعرض برنامج تصويره" />}</div>
        </div>)}
    </CorrPage>
  );
}
