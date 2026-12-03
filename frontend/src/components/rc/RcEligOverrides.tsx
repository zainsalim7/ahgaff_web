import React, { useCallback, useEffect, useState } from 'react';
import { View, Text, TextInput, TouchableOpacity } from 'react-native';
import api from '../../services/api';
import { useAuth } from '../../contexts/AuthContext';
import { ModalShell } from '../results/resultsUi';
import { SummaryData } from '../reports/AbsenceSummaryTable';
import { Btn, Msg, Badge, confirmBox, rc } from './rcUi';

const OUTS: [string, string, string][] = [['first', 'دور أول', '#2e7d32'], ['takmili', 'دور ثانٍ', '#ef6c00'], ['repeat', 'إعادة', '#c62828'], ['dismiss', 'فصل', '#7f1d1d']];
const SCOPES: [string, string][] = [['student', 'طالب في كل مقرراته'], ['course', 'مقرر كامل لكل طلابه'], ['level', 'المستوى كاملاً لهذا الفصل']];
type Base = { department_id: string; level: number; semester_id: string };

const Chip = ({ on, label, onPress, testID, color = '#2962ff' }: { on: boolean; label: string; onPress: () => void; testID: string; color?: string }) => (
  <TouchableOpacity onPress={onPress} testID={testID} style={{ paddingHorizontal: 12, paddingVertical: 7, borderRadius: 18, borderWidth: 1.5, borderColor: on ? color : '#d7dce5', backgroundColor: on ? `${color}14` : '#fff' }}>
    <Text style={{ fontSize: 12.5, fontWeight: on ? '800' : '600', color: on ? color : '#475569' }}>{label}</Text>
  </TouchableOpacity>
);

const AddModal = ({ base, d, frozen, onClose, onDone }: { base: Base; d: SummaryData; frozen: boolean; onClose: () => void; onDone: (m: string) => void }) => {
  const [scope, setScope] = useState('student'); const [target, setTarget] = useState(''); const [q, setQ] = useState('');
  const [outcome, setOutcome] = useState('first'); const [reason, setReason] = useState(''); const [err, setErr] = useState(''); const [busy, setBusy] = useState(false);
  const rows = d.rows.filter((r: any) => !q.trim() || r.name.includes(q.trim()) || String(r.reg_no).startsWith(q.trim())).slice(0, 40);
  const save = async () => {
    setErr(''); setBusy(true);
    try {
      const r = await api.post('/rc/eligibility-overrides', { ...base, scope, outcome, reason, student_id: scope === 'student' ? target : undefined, course_id: scope === 'course' ? target : undefined });
      onDone(r.data.message);
    } catch (e: any) { setErr(e?.response?.data?.detail || 'تعذر الحفظ'); } finally { setBusy(false); }
  };
  const ready = (scope === 'level' || !!target) && reason.trim().length >= 5;
  return (
    <ModalShell title="استثناء من الأهلية" icon="shield-checkmark-outline" onClose={onClose} testID="rc-ov-modal">
      <Text style={{ fontSize: 12, color: '#64748b', textAlign: 'right', marginBottom: 10 }}>الساعات والنسب تبقى كما هي؛ يتغيّر قرار الأهلية فقط. يرى الطالب قراره الجديد دون ذكر الاستثناء.</Text>
      {frozen && <Text style={{ color: '#c62828', fontWeight: '700', textAlign: 'right', marginBottom: 8 }} testID="rc-ov-frozen">المحصلة معتمدة — فك اعتمادها أولاً لإضافة استثناء.</Text>}
      <Text style={[rc.th, { marginBottom: 6 }]}>النطاق</Text>
      <View style={{ flexDirection: 'row-reverse', gap: 6, flexWrap: 'wrap', marginBottom: 10 }}>
        {SCOPES.map(([k, l]) => <Chip key={k} on={scope === k} label={l} onPress={() => { setScope(k); setTarget(''); }} testID={`rc-ov-scope-${k}`} />)}
      </View>
      {scope === 'student' && <View style={{ marginBottom: 10 }}>
        <TextInput value={q} onChangeText={setQ} placeholder="ابحث بالاسم أو رقم القيد" style={[rc.input, { width: '100%', textAlign: 'right', paddingHorizontal: 10 }]} testID="rc-ov-student-search" />
        <View style={{ maxHeight: 180, overflow: 'scroll' as any, borderWidth: 1, borderColor: '#eef1f6', borderRadius: 8, marginTop: 6 }}>
          {rows.map((r: any) => <TouchableOpacity key={r.student_db_id} onPress={() => setTarget(r.student_db_id)} testID={`rc-ov-student-${r.student_db_id}`}
            style={{ flexDirection: 'row-reverse', gap: 8, padding: 7, backgroundColor: target === r.student_db_id ? '#e8efff' : '#fff' }}>
            <Text style={[rc.td, { flex: 1, fontWeight: target === r.student_db_id ? '800' : '500' }]}>{r.name}</Text>
            <Text style={{ fontSize: 12, color: '#64748b' }}>{r.reg_no}</Text>
            <Text style={{ fontSize: 11.5, color: '#94a3b8' }}>{(r.outcomes || []).map((o: string) => OUTS.find((x) => x[0] === o)?.[1]).join('، ')}</Text>
          </TouchableOpacity>)}
        </View>
      </View>}
      {scope === 'course' && <View style={{ flexDirection: 'row-reverse', gap: 6, flexWrap: 'wrap', marginBottom: 10 }}>
        {d.courses.map((c: any) => <Chip key={c.id} on={target === c.id} label={c.name} onPress={() => setTarget(c.id)} testID={`rc-ov-course-${c.id}`} />)}
      </View>}
      <Text style={[rc.th, { marginBottom: 6 }]}>القرار الجديد</Text>
      <View style={{ flexDirection: 'row-reverse', gap: 6, flexWrap: 'wrap', marginBottom: 10 }}>
        {OUTS.map(([k, l, c]) => <Chip key={k} on={outcome === k} label={l} color={c} onPress={() => setOutcome(k)} testID={`rc-ov-out-${k}`} />)}
      </View>
      <Text style={[rc.th, { marginBottom: 6 }]}>السبب (إلزامي)</Text>
      <TextInput value={reason} onChangeText={setReason} multiline placeholder="رقم القرار أو المذكرة وسببه" testID="rc-ov-reason"
        style={[rc.input, { width: '100%', height: 70, textAlign: 'right', padding: 8, textAlignVertical: 'top' }]} />
      {!!err && <Text style={{ color: '#c62828', textAlign: 'right', marginTop: 8 }} testID="rc-ov-error">{err}</Text>}
      <View style={{ flexDirection: 'row-reverse', marginTop: 12 }}>
        <Btn icon="checkmark-circle-outline" label={busy ? 'جارٍ الحفظ…' : 'تسجيل الاستثناء'} color="#6d28d9" disabled={!ready || busy || frozen} onPress={save} testID="rc-ov-save" />
      </View>
    </ModalShell>
  );
};

/** قائمة استثناءات الأهلية النافذة للمستوى + إضافة/إلغاء بصلاحية «استثناءات الأهلية» */
export const RcEligOverrides = ({ base, d, onChanged, reloadKey }: { base: Base; d: SummaryData | null; onChanged: () => void; reloadKey: number }) => {
  const { hasPermission: can } = useAuth(); const allow = can('rc_override_eligibility');
  const [items, setItems] = useState<any[]>([]); const [frozen, setFrozen] = useState(false); const [add, setAdd] = useState(false); const [m, setM] = useState<{ ok: boolean; text: string } | null>(null);
  const load = useCallback(async () => { try { const r = (await api.get('/rc/eligibility-overrides', { params: base })).data; setItems(r.items); setFrozen(!!r.frozen); } catch { setItems([]); } }, [base.department_id, base.level, base.semester_id]);
  useEffect(() => { load(); }, [load, reloadKey]);
  const done = (text: string) => { setAdd(false); setM({ ok: true, text }); load(); onChanged(); };
  const cancel = async (o: any) => {
    if (!(await confirmBox(`إلغاء استثناء «${o.target}»؟ يعود القرار للحساب الحازم`))) return;
    try { done((await api.post(`/rc/eligibility-overrides/${o.id}/cancel`)).data.message); } catch (e: any) { setM({ ok: false, text: e?.response?.data?.detail || 'تعذر الإلغاء' }); }
  };
  if (!items.length && !allow) return null;
  return (
    <View style={[rc.card, { padding: 12 }]} testID="rc-ov-panel">
      <View style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 8 }}>
        <Text style={{ fontSize: 14.5, fontWeight: '800', color: '#4c1d95' }}>استثناءات الأهلية</Text>
        <Badge text={`${items.length} نافذ`} color="#6d28d9" testID="rc-ov-count" />
        <View style={{ flex: 1 }} />
        {allow && !!d && <Btn icon="add-circle-outline" label="إضافة استثناء" color="#6d28d9" outline disabled={frozen} onPress={() => setAdd(true)} testID="rc-ov-add" />}
      </View>
      {frozen && allow && <Text style={{ fontSize: 11.5, color: '#94a3b8', textAlign: 'right', marginTop: 4 }}>المحصلة معتمدة — الإضافة والإلغاء بعد فك الاعتماد.</Text>}
      <Msg m={m} testID="rc-ov-msg" />
      {items.map((o) => (
        <View key={o.id} style={[rc.tr, { paddingHorizontal: 0 }]} testID={`rc-ov-item-${o.id}`}>
          <Text style={[rc.td, { fontWeight: '800', minWidth: 140 }]}>{o.target}</Text>
          <Text style={{ fontSize: 11.5, color: '#64748b', minWidth: 110, textAlign: 'right' }}>{o.scope_ar}</Text>
          <Badge text={o.outcome_ar} color={OUTS.find((x) => x[0] === o.outcome)?.[2] || '#475569'} />
          <Text style={[rc.td, { flex: 1, fontSize: 12 }]}>{o.reason}</Text>
          <Text style={{ fontSize: 11, color: '#94a3b8' }}>{o.by} · {String(o.at || '').slice(0, 10)}</Text>
          {allow && !frozen && <TouchableOpacity onPress={() => cancel(o)} testID={`rc-ov-cancel-${o.id}`}><Text style={{ color: '#c62828', fontWeight: '700', fontSize: 12 }}>إلغاء</Text></TouchableOpacity>}
        </View>
      ))}
      {add && !!d && <AddModal base={base} d={d} frozen={frozen} onClose={() => setAdd(false)} onDone={done} />}
    </View>
  );
};
