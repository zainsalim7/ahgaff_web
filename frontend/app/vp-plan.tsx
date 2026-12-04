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
  const [rem, setRem] = useState<boolean | null>(null); const [err, setErr] = useState(''); const [rk, setRk] = useState(0);
  useEffect(() => {
    if (!allowed) return;
    api.get(vp('/plan/settings')).then((r) => { setSettings(r.data); setRem(r.data.title_reminder); }).catch((e) => { setErr(errOf(e)); setSettings({ studios: [] }); });
  }, [allowed]);
  useEffect(() => { if (allowed) { const t = setTimeout(() => api.get(vp('/plan/contracts'), { params: { q } }).then((r) => setItems(r.data.items)).catch((e) => setErr(errOf(e))), 250); return () => clearTimeout(t); } }, [q, allowed]);
  const flipRem = async () => { const r = await api.put(vp('/plan/settings'), { title_reminder: !rem }); setRem(r.data.title_reminder); };
  return (
    <CorrPage title="🗓️ برنامج التصوير" subtitle="حصص تصوير أسبوعية أو مفردة ضمن فترات حرة — تظهر للمدرس في جدوله اليومي ومواعيده، ولا تمسّ المحاضرات أو الغياب أو النصاب" testID="vp-plan-page" hideNav loading={allowed && !settings}>
      {!allowed ? <Empty text="ليس لديك صلاحية «إدارة برنامج التصوير»" /> : (
        <div style={{ display: 'flex', gap: 12, alignItems: 'flex-start', direction: 'rtl', flexWrap: 'wrap' }}>
          <div style={{ ...card, width: 320, flexShrink: 0 }} data-testid="vp-plan-list">
            <input style={inp} placeholder="بحث بالمدرس / المقرر" value={q} onChange={(e) => setQ(e.target.value)} data-testid="vp-plan-search" />
            {!!err && <div style={{ color: '#b91c1c' }}>{err}</div>}
            {items.length === 0 ? <Empty text="لا توجد عقود وافق عليها المدرسون" /> : items.map((c) => (
              <div key={c.id} onClick={() => setSel(c.id)} style={{ padding: 8, borderRadius: 8, cursor: 'pointer', marginTop: 6, background: sel === c.id ? '#eef2ff' : '#fff', border: '1px solid #eef0f3' }} data-testid={`vp-plan-c-${c.id}`}>
                <div style={{ fontWeight: 800, fontSize: 13 }}>{c.teacher_name}</div>
                <div style={{ fontSize: 12, color: '#475569' }}>{[c.course_name, c.department_name].filter(Boolean).join(' · ')}</div>
                <div style={{ display: 'flex', gap: 6, marginTop: 4 }}><Badge text={c.status === 'issued' ? 'معتمد' : c.status === 'teacher_accepted' ? 'وافق المدرس' : 'مكتمل'} color={C_COLOR[c.status]} />{c.periods > 0 && <Badge text={`${c.periods} فترة`} color="#4f46e5" />}</div>
              </div>))}
            {rem !== null && <label style={{ display: 'flex', gap: 6, alignItems: 'flex-start', fontSize: 12, marginTop: 12, borderTop: '1px solid #eef0f3', paddingTop: 8 }}>
              <input type="checkbox" checked={rem} onChange={flipRem} data-testid="vp-plan-reminder" />إشعار واحد للمدرس بعد التصوير إن بقي عنوان المحاضرة فارغاً</label>}
          </div>
          <div style={{ flex: 1, minWidth: 420 }}>{sel ? <VpPlanEditor cid={sel} settings={settings} onSaved={() => setRk((x) => x + 1)} /> : <Empty text="اختر عقداً لعرض برنامج تصويره" />}</div>
        </div>)}
    </CorrPage>
  );
}
