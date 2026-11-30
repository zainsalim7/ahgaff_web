import React, { useCallback, useEffect, useState } from 'react';
import { View, Text, ActivityIndicator, TouchableOpacity } from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import { useFocusEffect } from 'expo-router';
import api from '../../services/api';
import { useAuth } from '../../contexts/AuthContext';
import { ModalShell } from '../results/resultsUi';
import { Btn, Msg, Badge, rc } from './rcUi';

type Stage = 'coursework' | 'first' | 'second' | 'exc';
const STAGES: [Stage, string][] = [['coursework', 'السعي'], ['first', 'الدور الأول'], ['second', 'الدور الثاني'], ['exc', 'التصفية']];
type Base = { department_id: string; level: number; semester_id: string };
type M = { ok: boolean; text: string } | null;

const Preview = ({ p, onClose, onConfirm, busy }: any) => (
  <ModalShell title={`${p.action === 'approve' ? 'اعتماد' : 'فتح'} ${p.label} — معاينة`} icon="checkmark-done-outline" onClose={onClose} testID="rc-wf-preview">
    <Text style={[rc.td, { fontWeight: '800', marginBottom: 6 }]} testID="rc-wf-preview-count">جاهز: {p.ok} من {p.items.length} مقرر</Text>
    {p.items.map((x: any) => (
      <View key={x.id} style={rc.tr}>
        <Text style={[rc.td, { flex: 2 }]} numberOfLines={1}>{x.name}</Text>
        <View style={{ flex: 2 }}>{x.ok ? <Badge text="سيتم" color="#2e7d32" /> : <Badge text={x.reason} color="#c62828" />}</View>
      </View>
    ))}
    <Btn icon="checkmark-done" label={busy ? 'جارٍ التنفيذ…' : `تنفيذ على ${p.ok} مقرر`} color="#2e7d32" onPress={onConfirm} disabled={!p.ok || busy} testID="rc-wf-confirm-btn" />
  </ModalShell>
);

const useStage = (base: Base, done: () => void, setMsg: (m: M) => void) => {
  const [p, setP] = useState<any>(null); const [busy, setBusy] = useState(false);
  const open = async (stage: Stage, label: string, action: 'approve' | 'reopen', course_ids?: string[]) => {
    setMsg(null);
    try { const r = await api.post('/rc/workflow/stage', { ...base, stage, action, course_ids, preview: true }); setP({ ...r.data, stage, label, action, course_ids }); }
    catch (e: any) { setMsg({ ok: false, text: e?.response?.data?.detail || 'تعذر التنفيذ' }); }
  };
  const confirm = async () => {
    setBusy(true);
    try { const r = await api.post('/rc/workflow/stage', { ...base, stage: p.stage, action: p.action, course_ids: p.course_ids }); setMsg({ ok: true, text: r.data.message }); setP(null); done(); }
    catch (e: any) { setMsg({ ok: false, text: e?.response?.data?.detail || 'تعذر التنفيذ' }); } finally { setBusy(false); }
  };
  return { open, modal: p ? <Preview p={p} busy={busy} onClose={() => setP(null)} onConfirm={confirm} /> : null };
};

const useWorkflow = (departmentId: string, level: string, semesterId: string, onChanged?: () => void, tick = 0) => {
  const base: Base = { department_id: departmentId, level: Number(level), semester_id: semesterId };
  const [d, setD] = useState<any>(null);
  const [msg, setMsg] = useState<M>(null);
  const load = useCallback(async () => { try { setD((await api.post('/rc/workflow/status', base)).data); } catch { setD(false); } }, [departmentId, level, semesterId]);
  useEffect(() => { load(); }, [load, tick]);
  const after = () => { load(); onChanged?.(); };
  const call = async (url: string, body: any, q?: string) => {
    if (q && !window.confirm(q)) return;
    try { const r = await api.post(url, { ...base, ...body }); setMsg({ ok: true, text: r.data.message }); after(); } catch (e: any) { setMsg({ ok: false, text: e?.response?.data?.detail || 'تعذر التنفيذ' }); }
  };
  const stage = useStage(base, after, setMsg);
  return { d, msg, call, load, ...stage };
};

const ready = (d: any, k: Stage) => d.courses.filter((c: any) => !c.stages[k].approved && !c.stages[k].ready).length;
const firstReason = (d: any, k: Stage) => { const c = d.courses.find((x: any) => !x.stages[k].approved && x.stages[k].ready); return c ? `${c.name}: ${c.stages[k].ready}` : ''; };
const stepsOf = (d: any) => [
  { k: 'absence', label: 'محصلة الغياب', done: d.absence.frozen, sub: d.absence.frozen ? (d.absence.published ? 'معتمدة · منشورة' : 'معتمدة') : 'غير معتمدة', next: 'اعتماد محصلة الغياب' },
  ...STAGES.map(([k, label]) => ({ k, label, done: d.total > 0 && d.summary[k] === d.total, sub: `معتمد ${d.summary[k]}/${d.total}`, next: `رصد واعتماد ${label}` })),
  { k: 'final', label: 'الإقفال والنقل', done: d.final_locked, sub: d.final_locked ? 'مقفل' : d.results_draft ? 'نُقلت النتائج' : 'غير مقفل', next: 'الإقفال النهائي ونقل النتائج' },
];

const Step = ({ i, s, cur, onPress }: { i: number; s: any; cur: boolean; onPress: () => void }) => {
  const color = s.done ? '#2e7d32' : cur ? '#1565c0' : '#64748b';
  return (
    <TouchableOpacity onPress={onPress} style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 6, paddingVertical: 4, paddingHorizontal: 6, borderRadius: 8, backgroundColor: cur ? '#eff6ff' : 'transparent' }} testID={`rc-step-${s.k}`}>
      <View style={{ width: 22, height: 22, borderRadius: 11, backgroundColor: s.done || cur ? color : '#fff', borderWidth: 1.5, borderColor: color, alignItems: 'center', justifyContent: 'center' }}>
        {s.done ? <Ionicons name="checkmark" size={14} color="#fff" /> : <Text style={{ color: cur ? '#fff' : color, fontWeight: '800', fontSize: 11 }}>{i + 1}</Text>}
      </View>
      <View>
        <Text style={{ fontSize: 12.5, fontWeight: '800', color: s.done || cur ? '#1a2540' : '#64748b', textAlign: 'right' }}>{s.label}</Text>
        <Text style={{ fontSize: 10.5, color, textAlign: 'right' }} testID={`rc-step-${s.k}-sub`}>{s.sub}</Text>
      </View>
    </TouchableOpacity>
  );
};

/** مركز النتائج: خط سير رفيع — كل خطوة تفتح صفحتها، وزر «الخطوة التالية» */
export const RcStepper = ({ departmentId, level, semesterId, onOpen }: { departmentId: string; level: string; semesterId: string; onOpen: (step: string) => void }) => {
  const { d, load } = useWorkflow(departmentId, level, semesterId);
  useFocusEffect(useCallback(() => { load(); }, [load]));
  if (d === false) return null;
  if (!d) return <View style={[rc.card, { padding: 10 }]}><ActivityIndicator /></View>;
  const steps = stepsOf(d);
  const ni = steps.findIndex((s) => !s.done);
  const nx = ni >= 0 ? steps[ni] : null;
  return (
    <View style={[rc.card, { padding: 10, flexDirection: 'row-reverse', alignItems: 'center', gap: 4, flexWrap: 'wrap' }]} testID="rc-stepper">
      {steps.map((s, i) => (
        <React.Fragment key={s.k}>
          <Step i={i} s={s} cur={i === ni} onPress={() => onOpen(s.k)} />
          {i < steps.length - 1 && <Ionicons name="chevron-back" size={13} color="#cbd5e1" />}
        </React.Fragment>
      ))}
      <View style={{ flex: 1 }} />
      {nx ? <Btn icon="arrow-back-circle" label={`الخطوة التالية: ${nx.next}`} color="#1565c0" onPress={() => onOpen(nx.k)} testID="rc-next-step-btn" />
        : <Badge text="اكتمل المسار" color="#2e7d32" testID="rc-next-step-done" />}
    </View>
  );
};

/** صفحة المحصلة: اعتماد/فك · نشر/إيقاف */
export const RcAbsenceBar = ({ departmentId, level, semesterId, onBack }: { departmentId: string; level: string; semesterId: string; onBack?: () => void }) => {
  const { hasPermission: can } = useAuth();
  const { d, msg, call } = useWorkflow(departmentId, level, semesterId);
  if (!d) return null;
  const a = d.absence, fl = d.final_locked;
  return (
    <View style={[rc.card, { padding: 10, gap: 6 }]} testID="rc-absence-bar">
      <View style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
        <Ionicons name={a.frozen ? 'shield-checkmark' : 'shield-outline'} size={18} color={a.frozen ? '#2e7d32' : '#ef6c00'} />
        <Text style={{ fontWeight: '800', color: '#1a2540' }} testID="rc-absence-state">
          {a.frozen ? `المحصلة معتمدة${a.by ? ` · ${a.by}` : ''}` : 'المحصلة لحظية — غير معتمدة'}{a.published ? ' · منشورة للطلاب' : a.frozen ? ' · غير منشورة' : ''}{fl ? ' · مقفل نهائياً' : ''}
        </Text>
        <View style={{ flex: 1 }} />
        {can('rc_approve_absence') && !a.frozen && !fl && <Btn icon="snow-outline" label="اعتماد المحصلة" color="#2e7d32" onPress={() => call('/rc/workflow/absence', { action: 'freeze' }, 'اعتماد محصلة الغياب وتجميدها؟ بعدها لا يغيّر تعديل التحضير أهلية الطلاب حتى يُفك الاعتماد')} testID="rc-wf-freeze" />}
        {can('rc_approve_absence') && a.frozen && !a.published && !fl && <Btn icon="refresh-outline" label="فك الاعتماد" color="#ef6c00" outline onPress={() => call('/rc/workflow/absence', { action: 'unfreeze' }, 'فك اعتماد المحصلة؟ يعود الغياب للحساب اللحظي')} testID="rc-wf-unfreeze" />}
        {can('rc_publish_absence') && a.frozen && <Btn icon={a.published ? 'eye-off-outline' : 'megaphone-outline'} label={a.published ? 'إيقاف النشر' : 'نشر للطلاب'} color={a.published ? '#c62828' : '#1565c0'} outline={a.published} onPress={() => call('/rc/workflow/absence', { action: a.published ? 'unpublish' : 'publish' })} testID="rc-wf-absence-publish" />}
        {!!onBack && <Btn icon="arrow-forward" label="مركز النتائج" color="#475569" outline onPress={onBack} testID="rc-absence-back-rc" />}
      </View>
      <Msg m={msg} testID="rc-wf-msg" />
    </View>
  );
};

/** كشف الرصد: شريط الاعتماد — زر الاعتماد يتفعّل عند وجود مقررات جاهزة غير معتمدة (بعد أي تحديث) */
export const RcApprovalBar = ({ departmentId, level, semesterId, tick, onChanged, onPublish, onExport, onAbsence }: {
  departmentId: string; level: string; semesterId: string; tick: number; onChanged: () => void; onPublish?: () => void;
  onExport: (round: Stage, fmt: 'xlsx' | 'pdf') => void; onAbsence: () => void;
}) => {
  const { hasPermission: can } = useAuth();
  const { d, msg, call, open, modal } = useWorkflow(departmentId, level, semesterId, onChanged, tick);
  const [sel, setSel] = useState<string>('');
  if (d === false) return null;
  if (!d) return <View style={[rc.card, { padding: 10 }]}><ActivityIndicator /></View>;
  const steps = stepsOf(d).slice(1);
  const cur = sel || steps.find((s) => !s.done)?.k || 'final';
  const fl = d.final_locked;
  const st = STAGES.find(([k]) => k === cur);
  const n = st ? ready(d, st[0]) : 0;
  const canA = st && (can('rc_approve_stages') || (st[0] === 'coursework' && can('rc_enter_coursework')));
  const canR = st && (can('rc_reopen_stages') || (st[0] === 'coursework' && can('rc_unlock_coursework')));
  return (
    <View style={[rc.card, { padding: 10, gap: 8 }]} testID="rc-approval-bar">
      {!d.absence.frozen && (
        <TouchableOpacity onPress={onAbsence} style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 6 }} testID="rc-ab-absence-warn">
          <Ionicons name="alert-circle" size={16} color="#ef6c00" />
          <Text style={{ fontSize: 12, color: '#9a3412', fontWeight: '700', textAlign: 'right' }}>محصلة الغياب غير معتمدة — الأهلية تُحسب لحظياً. اعتمدها من صفحة المحصلة ←</Text>
        </TouchableOpacity>
      )}
      <View style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 4, flexWrap: 'wrap' }}>
        {steps.map((s, i) => <Step key={s.k} i={i + 1} s={s} cur={s.k === cur} onPress={() => setSel(s.k)} />)}
        <View style={{ flex: 1 }} />
        {st && !fl && canA && <Btn icon="checkmark-done-outline" label={n ? `اعتماد ${st[1]} (${n} مقرر جاهز)` : `اعتماد ${st[1]}`} color="#2e7d32" disabled={!n} onPress={() => open(st[0], st[1], 'approve')} testID="rc-ab-approve" />}
        {st && !fl && canR && d.summary[st[0]] > 0 && <Btn icon="lock-open-outline" label="فتح" color="#ef6c00" outline onPress={() => open(st[0], st[1], 'reopen')} testID="rc-ab-reopen" />}
        {st && <Btn icon="grid-outline" label={`Excel ${st[1]}`} color="#15803d" outline onPress={() => onExport(st[0], 'xlsx')} testID="rc-ab-export-xlsx" />}
        {st && <Btn icon="document-outline" label={`PDF ${st[1]}`} color="#b91c1c" outline onPress={() => onExport(st[0], 'pdf')} testID="rc-ab-export-pdf" />}
        {!st && can('rc_final_lock') && <Btn icon={fl ? 'lock-open-outline' : 'lock-closed'} label={fl ? 'فك الإقفال' : 'إقفال نهائي'} color={fl ? '#ef6c00' : '#3730a3'} outline={fl}
          onPress={() => call('/rc/workflow/final-lock', { locked: !fl }, fl ? 'فك الإقفال النهائي؟' : 'إقفال كشوف المستوى نهائياً؟ لا رصد ولا تعديل ولا فتح مراحل بعده')} testID="rc-wf-final-btn" />}
        {!st && !!onPublish && <Btn icon="checkmark-done-outline" label="اعتماد ونقل إلى النتائج" color="#2e7d32" onPress={onPublish} testID="rc-ab-publish" />}
      </View>
      {st && !fl && !n && d.summary[st[0]] < d.total && <Text style={{ fontSize: 11.5, color: '#64748b', textAlign: 'right' }} testID="rc-ab-hint">يتفعّل الاعتماد عند اكتمال رصد مقرر · بانتظار — {firstReason(d, st[0])}</Text>}
      {!st && <Text style={{ fontSize: 11.5, color: '#64748b', textAlign: 'right' }}>النقل إلى «النتائج» يشترط اعتماد الدور الأول، ثم يُنشر للطلاب من سجل العمليات بعد كل دور</Text>}
      <Msg m={msg} testID="rc-wf-msg" />
      {modal}
    </View>
  );
};

export const RcStageButtons = ({ course, sheet, onDone }: { course: any; sheet: any; onDone: () => void }) => {
  const { hasPermission: can } = useAuth();
  const base = { department_id: course.department_id, level: Number(course.level), semester_id: course.semester_id };
  const [msg, setMsg] = useState<M>(null);
  const { open, modal } = useStage(base, onDone, setMsg);
  const stages = sheet.stages || {};
  return (
    <>
      {STAGES.slice(1).map(([k, label]) => stages[k] && <Badge key={`b-${k}`} text={`🔒 ${label} معتمد`} color="#2e7d32" testID={`rc-stage-state-${k}`} />)}
      {sheet.final_locked && <Badge text="مقفل نهائياً" color="#3730a3" testID="rc-stage-final" />}
      {!sheet.final_locked && STAGES.slice(1).map(([k, label]) => stages[k]
        ? (can('rc_reopen_stages') ? <Btn key={k} icon="lock-open-outline" label={`فتح ${label}`} color="#ef6c00" outline onPress={() => open(k, label, 'reopen', [course.id])} testID={`rc-stage-reopen-${k}`} /> : null)
        : (can('rc_approve_stages') ? <Btn key={k} icon="checkmark-done-outline" label={`اعتماد ${label}`} color="#2e7d32" outline onPress={() => open(k, label, 'approve', [course.id])} testID={`rc-stage-approve-${k}`} /> : null))}
      {!!msg && <View style={{ width: '100%' }}><Msg m={msg} testID="rc-stage-msg" /></View>}
      {modal}
    </>
  );
};
