import React, { useCallback, useEffect, useState } from 'react';
import { View, Text, ActivityIndicator } from 'react-native';
import { useRouter } from 'expo-router';
import api from '../../services/api';
import { useAuth } from '../../contexts/AuthContext';
import { ModalShell } from '../results/resultsUi';
import { Btn, Msg, Badge, rc } from './rcUi';

type Stage = 'coursework' | 'first' | 'second' | 'exc';
const STAGES: [Stage, string][] = [['coursework', 'السعي'], ['first', 'الدور الأول'], ['second', 'الدور الثاني'], ['exc', 'التصفية']];
const box = (bg: string, border: string): any => ({ flex: 1, minWidth: 150, padding: 10, borderRadius: 10, backgroundColor: bg, borderWidth: 1.5, borderColor: border, gap: 6 });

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

const useStage = (base: any, done: () => void) => {
  const [p, setP] = useState<any>(null); const [busy, setBusy] = useState(false); const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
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
  const modal = p ? <Preview p={p} busy={busy} onClose={() => setP(null)} onConfirm={confirm} /> : null;
  return { open, modal, msg, setMsg };
};

export const RcWorkflowBar = ({ departmentId, level, semesterId, onChanged, testID = 'rc-workflow' }: { departmentId: string; level: string; semesterId: string; onChanged?: () => void; testID?: string }) => {
  const { hasPermission: can } = useAuth();
  const router = useRouter();
  const base = { department_id: departmentId, level: Number(level), semester_id: semesterId };
  const [d, setD] = useState<any>(null);
  const load = useCallback(async () => { try { setD((await api.post('/rc/workflow/status', base)).data); } catch { setD(null); } }, [departmentId, level, semesterId]);
  useEffect(() => { load(); }, [load]);
  const after = () => { load(); onChanged?.(); };
  const { open, modal, msg, setMsg } = useStage(base, after);
  const call = async (url: string, body: any, q?: string) => {
    if (q && !window.confirm(q)) return;
    try { const r = await api.post(url, { ...base, ...body }); setMsg({ ok: true, text: r.data.message }); after(); } catch (e: any) { setMsg({ ok: false, text: e?.response?.data?.detail || 'تعذر التنفيذ' }); }
  };
  if (!d) return <View style={[rc.card, { padding: 12 }]}><ActivityIndicator /></View>;
  const a = d.absence, fl = d.final_locked;
  const canStage = can('rc_approve_stages'), canReopen = can('rc_reopen_stages');
  return (
    <View style={[rc.card, { padding: 12, gap: 8 }]} testID={testID}>
      <View style={{ flexDirection: 'row-reverse', gap: 8, flexWrap: 'wrap' }}>
        <View style={box(a.frozen ? '#f0fdf4' : '#fff7ed', a.frozen ? '#86efac' : '#fdba74')} testID="rc-wf-absence">
          <Text style={{ fontWeight: '800', color: '#1a2540', textAlign: 'right' }}>١ · الغياب والمحصلة</Text>
          <Text style={{ fontSize: 11.5, color: '#475569', textAlign: 'right' }} testID="rc-wf-absence-state">{a.frozen ? `معتمدة (مجمّدة)${a.by ? ` · ${a.by}` : ''}` : 'لحظية — غير معتمدة'}{a.published ? ' · منشورة للطلاب' : ''}</Text>
          <View style={{ flexDirection: 'row-reverse', gap: 4, flexWrap: 'wrap' }}>
            <Btn icon="grid-outline" label="المحصلة" color="#475569" outline onPress={() => router.push('/report-absence-summary' as any)} testID="rc-wf-absence-open" />
            {can('rc_approve_absence') && !a.frozen && <Btn icon="snow-outline" label="اعتماد المحصلة" color="#2e7d32" onPress={() => call('/rc/workflow/absence', { action: 'freeze' }, 'اعتماد محصلة الغياب وتجميدها؟ بعدها لا يغيّر تعديل التحضير أهلية الطلاب حتى يُفك الاعتماد')} testID="rc-wf-freeze" />}
            {can('rc_approve_absence') && a.frozen && !a.published && <Btn icon="refresh-outline" label="فك الاعتماد" color="#ef6c00" outline onPress={() => call('/rc/workflow/absence', { action: 'unfreeze' }, 'فك اعتماد المحصلة؟ يعود الغياب للحساب اللحظي')} testID="rc-wf-unfreeze" />}
            {can('rc_publish_absence') && a.frozen && <Btn icon={a.published ? 'eye-off-outline' : 'megaphone-outline'} label={a.published ? 'إيقاف النشر' : 'نشر للطلاب'} color={a.published ? '#c62828' : '#1565c0'} outline={a.published} onPress={() => call('/rc/workflow/absence', { action: a.published ? 'unpublish' : 'publish' })} testID="rc-wf-absence-publish" />}
          </View>
        </View>
        {STAGES.map(([k, label], i) => {
          const n = d.summary[k], all = n === d.total && d.total > 0;
          return (
            <View key={k} style={box(all ? '#f0fdf4' : n ? '#fffbeb' : '#f8fafc', all ? '#86efac' : n ? '#fcd34d' : '#e2e8f0')} testID={`rc-wf-${k}`}>
              <Text style={{ fontWeight: '800', color: '#1a2540', textAlign: 'right' }}>{['٢', '٣', '٤', '٥'][i]} · {label}</Text>
              <Text style={{ fontSize: 11.5, color: '#475569', textAlign: 'right' }} testID={`rc-wf-${k}-count`}>معتمد {n} من {d.total} مقرر</Text>
              {!fl && <View style={{ flexDirection: 'row-reverse', gap: 4, flexWrap: 'wrap' }}>
                {(canStage || (k === 'coursework' && can('rc_enter_coursework'))) && !all && <Btn icon="checkmark-done-outline" label="اعتماد جماعي" color="#2e7d32" onPress={() => open(k, label, 'approve')} testID={`rc-wf-${k}-approve`} />}
                {(canReopen || (k === 'coursework' && can('rc_unlock_coursework'))) && n > 0 && <Btn icon="lock-open-outline" label="فتح" color="#ef6c00" outline onPress={() => open(k, label, 'reopen')} testID={`rc-wf-${k}-reopen`} />}
              </View>}
            </View>
          );
        })}
        <View style={box(fl ? '#eef2ff' : '#f8fafc', fl ? '#a5b4fc' : '#e2e8f0')} testID="rc-wf-final">
          <Text style={{ fontWeight: '800', color: '#1a2540', textAlign: 'right' }}>٦ · الإقفال النهائي والنشر</Text>
          <Text style={{ fontSize: 11.5, color: '#475569', textAlign: 'right' }} testID="rc-wf-final-state">{fl ? `مقفل نهائياً${d.final_by ? ` · ${d.final_by}` : ''}` : 'غير مقفل'}{d.results_draft ? ' · صدرت النتائج إلى «النتائج»' : ''}</Text>
          {can('rc_final_lock') && <Btn icon={fl ? 'lock-open-outline' : 'lock-closed'} label={fl ? 'فك الإقفال' : 'إقفال نهائي'} color={fl ? '#ef6c00' : '#3730a3'} outline={fl} onPress={() => call('/rc/workflow/final-lock', { locked: !fl }, fl ? 'فك الإقفال النهائي؟' : 'إقفال كشوف المستوى نهائياً؟ لا رصد ولا تعديل ولا فتح مراحل بعده')} testID="rc-wf-final-btn" />}
          <Text style={{ fontSize: 10.5, color: '#64748b', textAlign: 'right' }}>النشر بعد كل دور: زر «اعتماد ← النتائج» ثم النشر من سجل العمليات</Text>
        </View>
      </View>
      <Msg m={msg} testID="rc-wf-msg" />
      {modal}
    </View>
  );
};

export const RcStageButtons = ({ course, sheet, onDone }: { course: any; sheet: any; onDone: () => void }) => {
  const { hasPermission: can } = useAuth();
  const base = { department_id: course.department_id, level: Number(course.level), semester_id: course.semester_id };
  const { open, modal, msg } = useStage(base, onDone);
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
