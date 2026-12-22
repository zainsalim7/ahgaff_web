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
        <View style={{ flex: 2 }}>{x.ok ? <Badge text="سيتم" color="#2e7d32" /> : <Badge text={x.reason} color={x.missing ? '#b45309' : '#c62828'} />}</View>
      </View>
    ))}
    <Btn icon="checkmark-done" label={busy ? 'جارٍ التنفيذ…' : `تنفيذ على ${p.ok} مقرر`} color="#2e7d32" onPress={() => onConfirm()} disabled={!p.ok || busy} testID="rc-wf-confirm-btn" />
    {p.action === 'approve' && p.items.some((x: any) => !x.ok && x.missing) && (
      <View style={{ marginTop: 8 }}>
        <Text style={{ fontSize: 12, color: '#b45309', textAlign: 'right', marginBottom: 6 }} testID="rc-wf-missing-note">
          يمكن اعتماد المقررات الناقصة الرصد أيضاً: الطالب الذي بلا درجة تُنشر نتيجته وأمام المقرر «لم تُرصد» وحالته «غير مكتمل». لاستكمال درجته لاحقاً افتح المرحلة ثم أعد النشر.
        </Text>
        <Btn icon="alert-circle-outline" label={`اعتماد مع النواقص (${p.items.filter((x: any) => x.ok || x.missing).length} مقرر)`} color="#b45309" outline disabled={busy}
          onPress={() => { if (window.confirm(`سيُعتمد ${p.label} مع ${p.items.reduce((a: number, x: any) => a + (x.ok ? 0 : x.missing || 0), 0)} درجة غير مرصودة. متابعة؟`)) onConfirm(true); }} testID="rc-wf-confirm-missing-btn" />
      </View>
    )}
  </ModalShell>
);

const useStage = (base: Base, done: () => void, setMsg: (m: M) => void) => {
  const [p, setP] = useState<any>(null); const [busy, setBusy] = useState(false);
  const open = async (stage: Stage, label: string, action: 'approve' | 'reopen', course_ids?: string[]) => {
    setMsg(null);
    try { const r = await api.post('/rc/workflow/stage', { ...base, stage, action, course_ids, preview: true }); setP({ ...r.data, stage, label, action, course_ids }); }
    catch (e: any) { setMsg({ ok: false, text: e?.response?.data?.detail || 'تعذر التنفيذ' }); }
  };
  const confirm = async (allowMissing?: any) => {
    setBusy(true);
    try { const r = await api.post('/rc/workflow/stage', { ...base, stage: p.stage, action: p.action, course_ids: p.course_ids, allow_missing: allowMissing === true }); setMsg({ ok: true, text: r.data.message }); setP(null); done(); }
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
const soft = (d: any, k: Stage) => d.courses.filter((c: any) => !c.stages[k].approved && c.stages[k].missing).length;
const firstReason = (d: any, k: Stage) => { const c = d.courses.find((x: any) => !x.stages[k].approved && x.stages[k].ready); return c ? `${c.name}: ${c.stages[k].ready}` : ''; };
export type Tab = 'elig' | 'entry' | 'first' | 'second' | 'exc' | 'publish' | 'final';
const TAB_STAGE: Record<string, Stage> = { entry: 'coursework', first: 'first', second: 'second', exc: 'exc' };
const stepsOf = (d: any) => [
  { k: 'elig', label: 'الحضور والأهلية', done: d.absence.frozen, sub: d.absence.frozen ? (d.absence.published ? 'معتمدة · منشورة' : 'معتمدة') : 'غير معتمدة', next: 'اعتماد كشف الأهلية' },
  ...([['entry', 'السعي والأدوار', 'coursework', 'رصد واعتماد السعي'], ['first', 'الدور الأول', 'first', 'اعتماد الدور الأول'], ['second', 'الدور الثاني', 'second', 'اعتماد الدور الثاني'],
    ['exc', 'التصفية', 'exc', 'اعتماد التصفية']] as const).map(([k, label, sk, next]) => ({ k, label, done: d.total > 0 && d.summary[sk] === d.total, sub: `${k === 'entry' ? 'السعي ' : ''}معتمد ${d.summary[sk]}/${d.total}`, next })),
  { k: 'publish', label: 'النشر', icon: 'megaphone', done: !!d.results_draft, sub: d.results_draft ? 'نُشرت النتائج' : 'لم تُنشر', next: 'نشر النتائج للطلاب' },
  { k: 'final', label: 'الإقفال', icon: 'lock-closed', done: d.final_locked, sub: d.final_locked ? 'مقفل نهائياً' : 'غير مقفل', next: 'الإقفال النهائي' },
];

const Step = ({ i, s, cur, next, onPress }: { i: number; s: any; cur: boolean; next?: boolean; onPress: () => void }) => {
  const color = s.done ? '#2e7d32' : next ? '#1565c0' : '#64748b';
  return (
    <TouchableOpacity onPress={onPress} style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 6, paddingVertical: 6, paddingHorizontal: 10, borderRadius: 10, backgroundColor: cur ? '#1a2540' : 'transparent' }} testID={`rc-step-${s.k}`}>
      <View style={{ width: 22, height: 22, borderRadius: 11, backgroundColor: s.done || next ? color : '#fff', borderWidth: 1.5, borderColor: cur && !s.done && !next ? '#fff' : color, alignItems: 'center', justifyContent: 'center' }}>
        {s.done ? <Ionicons name="checkmark" size={14} color="#fff" /> : s.icon ? <Ionicons name={s.icon} size={12} color={next ? '#fff' : cur ? '#1a2540' : color} /> : <Text style={{ color: next ? '#fff' : cur ? '#1a2540' : color, fontWeight: '800', fontSize: 11 }}>{i + 1}</Text>}
      </View>
      <View>
        <Text style={{ fontSize: 12.5, fontWeight: '800', color: cur ? '#fff' : '#1a2540', textAlign: 'right' }}>{s.label}</Text>
        <Text style={{ fontSize: 10.5, color: cur ? '#cbd5e1' : color, textAlign: 'right' }} testID={`rc-step-${s.k}-sub`}>{s.sub}</Text>
      </View>
    </TouchableOpacity>
  );
};

/** مركز النتائج: تبويبات المسار بالترتيب + «الخطوة التالية» */
export const RcStepper = ({ departmentId, level, semesterId, tab, onOpen, tick = 0 }: { departmentId: string; level: string; semesterId: string; tab: string; onOpen: (k: string) => void; tick?: number }) => {
  const { d, load } = useWorkflow(departmentId, level, semesterId, undefined, tick);
  useFocusEffect(useCallback(() => { load(); }, [load]));
  if (d === false) return null;
  if (!d) return <View style={[rc.card, { padding: 10 }]}><ActivityIndicator /></View>;
  const steps = stepsOf(d);
  const ni = steps.findIndex((s) => !s.done);
  const nx = ni >= 0 ? steps[ni] : null;
  return (
    <View style={[rc.card, { padding: 8, flexDirection: 'row-reverse', alignItems: 'center', gap: 2, flexWrap: 'wrap' }]} testID="rc-stepper">
      <TouchableOpacity onPress={() => onOpen('')} style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 5, paddingVertical: 8, paddingHorizontal: 10, borderRadius: 10, backgroundColor: !tab ? '#1a2540' : '#f1f5f9' }} testID="rc-step-courses">
        <Ionicons name="albums-outline" size={15} color={!tab ? '#fff' : '#1a2540'} /><Text style={{ fontSize: 12.5, fontWeight: '800', color: !tab ? '#fff' : '#1a2540' }}>المقررات</Text>
      </TouchableOpacity>
      <View style={{ width: 1, height: 26, backgroundColor: '#e2e8f0', marginHorizontal: 4 }} />
      {steps.map((s, i) => (
        <React.Fragment key={s.k}>
          <Step i={i} s={s} cur={tab === s.k} next={i === ni} onPress={() => onOpen(s.k)} />
          {i < steps.length - 1 && <Ionicons name="chevron-back" size={13} color="#cbd5e1" />}
        </React.Fragment>
      ))}
      <View style={{ width: 1, height: 26, backgroundColor: '#e2e8f0', marginHorizontal: 4 }} />
      <TouchableOpacity onPress={() => onOpen('sum')} style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 5, paddingVertical: 8, paddingHorizontal: 10, borderRadius: 10, backgroundColor: tab === 'sum' ? '#1a2540' : '#eef2ff' }} testID="rc-step-sum">
        <Ionicons name="stats-chart-outline" size={15} color={tab === 'sum' ? '#fff' : '#3730a3'} /><Text style={{ fontSize: 12.5, fontWeight: '800', color: tab === 'sum' ? '#fff' : '#3730a3' }}>الملخصات</Text>
      </TouchableOpacity>
      <TouchableOpacity onPress={() => onOpen('grace')} style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 5, paddingVertical: 8, paddingHorizontal: 10, borderRadius: 10, backgroundColor: tab === 'grace' ? '#1a2540' : '#f5f3ff' }} testID="rc-step-grace">
        <Ionicons name="sparkles-outline" size={15} color={tab === 'grace' ? '#fff' : '#6d28d9'} /><Text style={{ fontSize: 12.5, fontWeight: '800', color: tab === 'grace' ? '#fff' : '#6d28d9' }}>الرأفة</Text>
      </TouchableOpacity>
      <View style={{ flex: 1 }} />
      {nx ? (nx.k !== tab ? <Btn icon="arrow-back-circle" label={`الخطوة التالية: ${nx.next}`} color="#1565c0" onPress={() => onOpen(nx.k)} testID="rc-next-step-btn" />
        : <Badge text={`أنت في الخطوة التالية: ${nx.next}`} color="#1565c0" testID="rc-next-step-here" />)
        : <Badge text="اكتمل المسار" color="#2e7d32" testID="rc-next-step-done" />}
    </View>
  );
};

/** كشف الأهلية/المحصلة: اعتماد/فك · نشر/إيقاف */
export const RcAbsenceBar = ({ departmentId, level, semesterId, onBack, onChanged }: { departmentId: string; level: string; semesterId: string; onBack?: () => void; onChanged?: () => void }) => {
  const { hasPermission: can } = useAuth();
  const { d, msg, call } = useWorkflow(departmentId, level, semesterId, onChanged);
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

/** إيقاف/استئناف عرض نتائج القسم للطلاب */
const PauseBtn = ({ departmentId, facultyId }: { departmentId: string; facultyId?: string }) => {
  const { hasPermission: can } = useAuth();
  const [p, setP] = useState<any>(undefined);
  const load = useCallback(async () => {
    try {
      const items = (await api.get('/results/pauses')).data.items || [];
      setP(items.find((x: any) => x.scope === 'all' || (x.scope === 'department' && x.scope_id === departmentId) || (x.scope === 'faculty' && !!facultyId && x.scope_id === facultyId)) || null);
    } catch { setP(undefined); }
  }, [departmentId, facultyId]);
  useEffect(() => { load(); }, [load]);
  if (p === undefined || !can('manage_results')) return null;
  const toggle = async () => {
    const body = p ? { scope: p.scope, scope_id: p.scope_id, paused: false } : { scope: 'department', scope_id: departmentId, paused: true };
    if (!window.confirm(p ? `استئناف عرض النتائج للطلاب (${p.scope_name})؟` : 'إيقاف عرض نتائج هذا القسم للطلاب؟ لا يُحذف شيء')) return;
    try { await api.post('/results/pauses', body); load(); } catch (e: any) { window.alert(e?.response?.data?.detail || 'تعذر التنفيذ'); }
  };
  return (
    <>
      {!!p && <Badge text={`العرض موقوف: ${p.scope_name}`} color="#c62828" testID="rc-pause-state" />}
      {(!p || p.can_resume) && <Btn icon={p ? 'play-circle-outline' : 'pause-circle-outline'} label={p ? 'استئناف العرض' : 'إيقاف العرض'} color={p ? '#2e7d32' : '#c62828'} outline onPress={toggle} testID="rc-pause-btn" />}
    </>
  );
};

const STAGE_AR: Record<Stage, string> = { coursework: 'السعي', first: 'الدور الأول', second: 'الدور الثاني', exc: 'التصفية' };

/** شريط اعتماد تبويب واحد: السعي (في كشف الرصد) أو دور أو الإقفال والنقل */
export const RcApprovalBar = ({ tab, departmentId, level, semesterId, tick = 0, onChanged, onPublish, onExport, onAbsence, facultyId }: {
  tab: Tab; facultyId?: string; departmentId: string; level: string; semesterId: string; tick?: number; onChanged: () => void; onPublish?: () => void;
  onExport?: (round: Stage, fmt: 'xlsx' | 'pdf') => void; onAbsence?: () => void;
}) => {
  const { hasPermission: can } = useAuth();
  const { d, msg, call, open, modal } = useWorkflow(departmentId, level, semesterId, onChanged, tick);
  if (d === false) return null;
  if (!d) return <View style={[rc.card, { padding: 10 }]}><ActivityIndicator /></View>;
  const fl = d.final_locked;
  const sk = TAB_STAGE[tab];
  const label = sk && STAGE_AR[sk];
  const n = sk ? ready(d, sk) : 0;
  const canA = sk && (can('rc_approve_stages') || (sk === 'coursework' && can('rc_enter_coursework')));
  const canR = sk && (can('rc_reopen_stages') || (sk === 'coursework' && can('rc_unlock_coursework')));
  const all = sk && d.total > 0 && d.summary[sk] === d.total;
  return (
    <View style={[rc.card, { padding: 10, gap: 8 }]} testID={`rc-approval-bar-${tab}`}>
      {sk === 'coursework' && !d.absence.frozen && !!onAbsence && (
        <TouchableOpacity onPress={onAbsence} style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 6 }} testID="rc-ab-absence-warn">
          <Ionicons name="alert-circle" size={16} color="#ef6c00" />
          <Text style={{ fontSize: 12, color: '#9a3412', fontWeight: '700', textAlign: 'right' }}>كشف الأهلية غير معتمد — الأهلية تُحسب لحظياً. اعتمده من تبويب «الحضور والأهلية» ←</Text>
        </TouchableOpacity>
      )}
      <View style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
        <Ionicons name={sk ? (all ? 'shield-checkmark' : 'shield-half-outline') : tab === 'publish' ? 'megaphone-outline' : fl ? 'lock-closed' : 'lock-open-outline'} size={18} color={sk ? (all ? '#2e7d32' : '#ef6c00') : fl ? '#3730a3' : '#64748b'} />
        <Text style={{ fontWeight: '800', color: '#1a2540' }} testID="rc-ab-state">
          {sk ? `اعتماد ${label}: ${d.summary[sk]} من ${d.total} مقرر` : tab === 'publish' ? (d.results_draft ? 'النتائج منشورة للطلاب' : 'النتائج لم تُنشر بعد') : fl ? 'كشوف المستوى مقفلة نهائياً' : 'كشوف المستوى غير مقفلة'}
        </Text>
        <View style={{ flex: 1 }} />
        {sk && !fl && canA && <Btn icon="checkmark-done-outline" label={n ? `اعتماد ${label} (${n} مقرر جاهز)` : `اعتماد ${label}`} color="#2e7d32" disabled={!n && !soft(d, sk)} onPress={() => open(sk, label, 'approve')} testID="rc-ab-approve" />}
        {sk && !fl && canR && d.summary[sk] > 0 && <Btn icon="lock-open-outline" label="فتح" color="#ef6c00" outline onPress={() => open(sk, label, 'reopen')} testID="rc-ab-reopen" />}
        {sk && !!onExport && <Btn icon="grid-outline" label="Excel الدرجات" color="#15803d" outline onPress={() => onExport(sk, 'xlsx')} testID="rc-ab-export-xlsx" />}
        {sk && !!onExport && <Btn icon="document-outline" label="PDF الدرجات" color="#b91c1c" outline onPress={() => onExport(sk, 'pdf')} testID="rc-ab-export-pdf" />}
        {tab === 'final' && can('rc_final_lock') && <Btn icon={fl ? 'lock-open-outline' : 'lock-closed'} label={fl ? 'فك الإقفال' : 'إقفال نهائي'} color={fl ? '#ef6c00' : '#3730a3'} outline={fl}
          onPress={() => call('/rc/workflow/final-lock', { locked: !fl }, fl ? 'فك الإقفال النهائي؟' : 'إقفال كشوف المستوى نهائياً؟ لا رصد ولا تعديل ولا فتح مراحل بعده')} testID="rc-wf-final-btn" />}
        {tab === 'publish' && !!onPublish && <Btn icon="megaphone-outline" label="نشر للطلاب" color="#6d28d9" onPress={onPublish} testID="rc-ab-publish" />}
        {tab === 'publish' && <PauseBtn departmentId={departmentId} facultyId={facultyId} />}
      </View>
      {sk && !fl && !n && !all && <Text style={{ fontSize: 11.5, color: '#64748b', textAlign: 'right' }} testID="rc-ab-hint">{soft(d, sk) ? 'الرصد غير مكتمل — يمكن الاعتماد مع النواقص من زر الاعتماد' : 'يتفعّل الاعتماد عند اكتمال رصد مقرر'} · {firstReason(d, sk)}</Text>}
      {tab === 'final' && <Text style={{ fontSize: 11.5, color: '#64748b', textAlign: 'right' }}>الإقفال النهائي آخر خطوة بعد النشر: لا رصد ولا تعديل ولا فتح مراحل بعده (يشترط اعتماد السعي والدور الأول لكل المقررات). يمكن فكّه لصاحب الصلاحية.</Text>}
      {tab === 'publish' && <Text style={{ fontSize: 11.5, color: '#64748b', textAlign: 'right' }}>«نشر للطلاب» ينشر مباشرة ما اعتُمد (يشترط اعتماد الدور الأول) — أعد النشر بعد اعتماد كل دور ليظهر الجديد. «إيقاف العرض» يخفي نتائج القسم كله عن الطلاب حتى تستأنفه.</Text>}
      <Msg m={msg} testID="rc-wf-msg" />
      {modal}
    </View>
  );
};

export const RcStageButtons = ({ course, sheet, onDone, readOnly }: { course: any; sheet: any; onDone: () => void; readOnly?: boolean }) => {
  const { hasPermission: can } = useAuth();
  const base = { department_id: course.department_id, level: Number(course.level), semester_id: course.semester_id };
  const [msg, setMsg] = useState<M>(null);
  const { open, modal } = useStage(base, onDone, setMsg);
  const stages = sheet.stages || {};
  return (
    <>
      {STAGES.slice(1).map(([k, label]) => stages[k] && <Badge key={`b-${k}`} text={`🔒 ${label} معتمد`} color="#2e7d32" testID={`rc-stage-state-${k}`} />)}
      {sheet.final_locked && <Badge text="مقفل نهائياً" color="#3730a3" testID="rc-stage-final" />}
      {!readOnly && !sheet.final_locked && STAGES.slice(1).map(([k, label]) => stages[k]
        ? (can('rc_reopen_stages') ? <Btn key={k} icon="lock-open-outline" label={`فتح ${label}`} color="#ef6c00" outline onPress={() => open(k, label, 'reopen', [course.id])} testID={`rc-stage-reopen-${k}`} /> : null)
        : (can('rc_approve_stages') ? <Btn key={k} icon="checkmark-done-outline" label={`اعتماد ${label}`} color="#2e7d32" outline onPress={() => open(k, label, 'approve', [course.id])} testID={`rc-stage-approve-${k}`} /> : null))}
      {!!msg && <View style={{ width: '100%' }}><Msg m={msg} testID="rc-stage-msg" /></View>}
      {modal}
    </>
  );
};
