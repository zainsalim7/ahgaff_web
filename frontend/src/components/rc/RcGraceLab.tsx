import React, { useCallback, useEffect, useState } from 'react';
import { View, Text, TextInput, TouchableOpacity } from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import api from '../../services/api';
import { useAuth } from '../../contexts/AuthContext';
import { Badge, Btn, Msg, rc, confirmBox } from './rcUi';

const COLOR: Record<string, string> = { pass: '#2e7d32', second: '#ef6c00', exc: '#b45309', failed: '#c62828', incomplete: '#64748b', repeat: '#9f1239', dismiss: '#7f1d1d' };

const SimRow = ({ x, ov, setOv }: { x: any; ov: Record<string, string>; setOv: (k: string, v: string) => void }) => (
  <View style={[rc.tr, { alignItems: 'flex-start', backgroundColor: x.changed ? '#f0fdf4' : '#fff' }]} testID={`rc-sim-row-${x.student_db_id}`}>
    <Text style={[rc.td, { flex: 2, fontWeight: '700' }]} numberOfLines={1}>{x.name}</Text>
    <Text style={[rc.td, { width: 80, color: '#64748b' }]}>{x.reg_no}</Text>
    <View style={{ width: 190, flexDirection: 'row-reverse', alignItems: 'center', gap: 4 }}>
      <Badge text={x.before_ar} color={COLOR[x.before]} /><Ionicons name="arrow-back" size={13} color="#94a3b8" /><Badge text={x.after_ar} color={COLOR[x.after]} />
    </View>
    <View style={{ flex: 4, gap: 4 }}>
      {x.items.map((it: any) => {
        const k = `${x.student_db_id}|${it.course_id}`;
        return (
          <View key={k} style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 6 }}>
            <Text style={[rc.td, { fontSize: 12 }]}>{it.name} ({it.field_ar}) · مقترح {it.suggested} ←</Text>
            <TextInput value={ov[k] ?? String(it.amount)} onChangeText={(v) => setOv(k, v.replace(/[^0-9.]/g, ''))} style={[rc.input, { width: 56, height: 28 }]} testID={`rc-sim-amt-${k}`} />
            <Text style={{ fontSize: 11.5, color: it.passes ? '#2e7d32' : '#c62828' }}>{it.passes ? `ينجح (${it.final_after})` : 'لا ينجح'}</Text>
          </View>
        );
      })}
      {x.skipped.map((s: any, i: number) => <Text key={i} style={{ fontSize: 11, color: '#94a3b8', textAlign: 'right' }}>{s.name}: {s.reason}</Text>)}
    </View>
    <Text style={[rc.td, { width: 50, fontWeight: '800' }]}>{x.used || '—'}</Text>
  </View>
);

const Batches = ({ items, can, onUndo }: { items: any[]; can: boolean; onUndo: (id: string) => void }) => !items.length ? null : (
  <View style={[rc.card, { padding: 10 }]} testID="rc-grace-batches">
    <Text style={[rc.th, { fontSize: 14, marginBottom: 6 }]}>سجل درجات الرأفة المعتمدة</Text>
    {items.map((b) => (
      <View key={b.id} style={[rc.tr, { opacity: b.undone ? 0.5 : 1 }]} testID={`rc-grace-batch-${b.id}`}>
        <Text style={[rc.td, { flex: 3 }]}>{new Date(b.created_at).toLocaleString('ar-EG')} · {b.by_name} · {b.students} طالب · {b.items.length} مقرر · رأفة حتى {b.params?.grace}{b.note ? ` · ${b.note}` : ''}</Text>
        {b.undone ? <Badge text="مُتراجع عنها" color="#64748b" /> : can && <Btn icon="arrow-undo-outline" label="تراجع" color="#c62828" outline onPress={() => onUndo(b.id)} testID={`rc-grace-undo-${b.id}`} />}
      </View>
    ))}
  </View>
);

/** 🧪 مختبر الرأفة: محاكاة على النطاق ← تعديل المقترح ← اعتماد كدرجات رأفة مستقلة قابلة للتراجع */
export const RcGraceLab = ({ departmentId, level, semesterId, statuses, statusAr, onApplied }: {
  departmentId: string; level: string; semesterId: string; statuses: string[]; statusAr: Record<string, string>; onApplied: () => void;
}) => {
  const { hasPermission: can } = useAuth();
  const [p, setP] = useState({ grace: '3', max_courses: '2', only_changing: true });
  const [ov, setOvAll] = useState<Record<string, string>>({});
  const [sim, setSim] = useState<any>(null);
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [batches, setBatches] = useState<any[]>([]);
  const [dirty, setDirty] = useState(false);
  const base = { department_id: departmentId, level: Number(level), semester_id: semesterId };
  const body = () => ({ ...base, statuses, grace: Number(p.grace), max_courses: Number(p.max_courses), only_changing: p.only_changing,
    overrides: Object.fromEntries(Object.entries(ov).filter(([, v]) => v !== '').map(([k, v]) => [k, Number(v)])) });
  const loadB = useCallback(async () => { try { setBatches((await api.get('/rc/summaries/grace', { params: base })).data.items); } catch { setBatches([]); } }, [departmentId, level, semesterId]);
  useEffect(() => { loadB(); }, [loadB]);
  useEffect(() => { setSim(null); setOvAll({}); }, [statuses.join(',')]);
  const run = async () => {
    setBusy(true); setMsg(null);
    try { setSim((await api.post('/rc/summaries/simulate', body())).data); setDirty(false); } catch (e: any) { setMsg({ ok: false, text: e?.response?.data?.detail || 'تعذرت المحاكاة' }); } finally { setBusy(false); }
  };
  const apply = async () => {
    if (!(await confirmBox(`اعتماد درجات الرأفة لـ ${sim.beneficiaries} طالب (${sim.marks_used} درجة)؟ تُحفظ في خانة مستقلة ويمكن التراجع عنها`))) return;
    setBusy(true);
    try { const r = await api.post('/rc/summaries/grace', { ...body(), note }); setMsg({ ok: true, text: r.data.message }); setSim(null); setOvAll({}); setNote(''); loadB(); onApplied(); }
    catch (e: any) { setMsg({ ok: false, text: e?.response?.data?.detail || 'فشل الاعتماد' }); } finally { setBusy(false); }
  };
  const undo = async (id: string) => {
    if (!(await confirmBox('التراجع عن درجات الرأفة في هذه العملية؟'))) return;
    try { const r = await api.post(`/rc/summaries/grace/${id}/undo`); setMsg({ ok: true, text: r.data.message }); loadB(); onApplied(); } catch (e: any) { setMsg({ ok: false, text: e?.response?.data?.detail || 'فشل التراجع' }); }
  };
  const shown = sim ? [...sim.rows].sort((a: any, b: any) => Number(b.changed) - Number(a.changed)) : [];
  return (
    <View testID="rc-grace-lab">
      <View style={[rc.card, { padding: 12, gap: 10, borderColor: '#c7d2fe', backgroundColor: '#f8faff' }]}>
        <View style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 8 }}>
          <Ionicons name="flask-outline" size={20} color="#3730a3" />
          <Text style={{ fontSize: 16, fontWeight: '800', color: '#1a2540' }}>مختبر الرأفة</Text>
          <Text style={{ fontSize: 12, color: '#64748b' }}>— على نطاق: {statuses.length ? statuses.map((k) => statusAr[k]).join(' · ') : 'كل الطلاب'} (اختره من البطاقات أعلاه)</Text>
        </View>
        <View style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
          <Text style={rc.th}>الدرجة المقترحة حتى</Text>
          <TextInput value={p.grace} onChangeText={(v) => setP({ ...p, grace: v.replace(/[^0-9.]/g, '') })} style={rc.input} testID="rc-grace-amount" />
          <Text style={rc.th}>أقصى عدد مقررات للطالب</Text>
          <TextInput value={p.max_courses} onChangeText={(v) => setP({ ...p, max_courses: v.replace(/[^0-9]/g, '') })} style={rc.input} testID="rc-grace-max-courses" />
          <TouchableOpacity onPress={() => setP({ ...p, only_changing: !p.only_changing })} style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 4 }} testID="rc-grace-only-changing">
            <Ionicons name={p.only_changing ? 'checkbox' : 'square-outline'} size={18} color="#3730a3" />
            <Text style={rc.td}>فقط لمن تتغير حالته</Text>
          </TouchableOpacity>
          <View style={{ flex: 1 }} />
          <Btn icon="play-outline" label={busy ? 'جارٍ…' : sim ? 'إعادة المحاكاة بالتعديلات' : 'محاكاة'} color="#3730a3" onPress={run} disabled={busy} testID="rc-grace-simulate" />
        </View>
        <Text style={{ fontSize: 11.5, color: '#64748b', textAlign: 'right' }}>تُضاف لمقررات الرسوب فقط وبقدر ما يكفي للنجاح، ويمكنك تعديل المقترح لكل طالب ثم إعادة المحاكاة. المحاكاة لا تغيّر أي درجة.</Text>
      </View>
      <Msg m={msg} testID="rc-grace-msg" />
      {sim && (
        <View style={rc.card} testID="rc-grace-result">
          <View style={{ padding: 10, flexDirection: 'row-reverse', flexWrap: 'wrap', gap: 8, alignItems: 'center' }}>
            <Badge text={`المستفيدون: ${sim.beneficiaries}`} color="#2e7d32" testID="rc-grace-beneficiaries" />
            <Badge text={`الدرجات المستخدمة: ${sim.marks_used}`} color="#3730a3" testID="rc-grace-used" />
            {Object.keys(sim.before).filter((k) => sim.before[k] || sim.after[k]).map((k) => (
              <Text key={k} style={{ fontSize: 12, color: COLOR[k], fontWeight: '800' }} testID={`rc-grace-delta-${k}`}>{sim.status_ar[k]}: {sim.before[k]} ← {sim.after[k]}</Text>
            ))}
          </View>
          <View style={[rc.tr, { backgroundColor: '#f8fafc' }]}>
            <Text style={[rc.th, { flex: 2 }]}>الطالب</Text><Text style={[rc.th, { width: 80 }]}>رقم القيد</Text><Text style={[rc.th, { width: 190 }]}>قبل ← بعد</Text><Text style={[rc.th, { flex: 4 }]}>الرأفة المقترحة لكل مقرر</Text><Text style={[rc.th, { width: 50 }]}>المجموع</Text>
          </View>
          {shown.length ? shown.map((x: any) => <SimRow key={x.student_db_id} x={x} ov={ov} setOv={(k, v) => { setOvAll({ ...ov, [k]: v }); setDirty(true); }} />)
            : <Text style={{ textAlign: 'center', color: '#94a3b8', padding: 20 }}>لا يوجد طلاب في النطاق</Text>}
          {can('rc_grace') && sim.beneficiaries > 0 && (
            <View style={{ padding: 10, flexDirection: 'row-reverse', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
              <TextInput value={note} onChangeText={setNote} placeholder="سبب/رقم قرار المجلس (اختياري)" style={[rc.input, { width: 280, textAlign: 'right', paddingHorizontal: 8 }]} testID="rc-grace-note" />
              <Btn icon="checkmark-done-outline" label={dirty ? 'أعد المحاكاة أولاً بعد التعديل' : `اعتماد الرأفة لـ ${sim.beneficiaries} طالب`} color="#2e7d32" onPress={apply} disabled={busy || dirty} testID="rc-grace-apply" />
            </View>
          )}
        </View>
      )}
      <Batches items={batches} can={can('rc_grace')} onUndo={undo} />
    </View>
  );
};
