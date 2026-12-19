import React, { useCallback, useEffect, useState } from 'react';
import { View, Text, TouchableOpacity, ActivityIndicator } from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import api from '../../services/api';
import { ModalShell, PickerField, downloadBlob } from '../results/resultsUi';
import { Btn, Msg, Badge, rc } from '../rc/rcUi';
import { Field, Chips, errText, mt } from './mtUi';

type M = { ok: boolean; text: string } | null;
const EX_COLOR: Record<string, string> = { pending: '#64748b', in_progress: '#1565c0', done: '#2e7d32', blocked: '#c62828' };
const EX: [string, string, string][] = [['pending', 'لم يبدأ', '#64748b'], ['in_progress', 'جارٍ التنفيذ', '#1565c0'], ['done', 'نُفّذ', '#2e7d32'], ['blocked', 'تعذّر', '#c62828']];

const ExecModal = ({ d, onClose, onDone }: { d: any; onClose: () => void; onDone: () => void }) => {
  const [st, setSt] = useState(d.exec_status); const [note, setNote] = useState(d.exec_note); const [msg, setMsg] = useState<M>(null);
  const save = async () => { try { await api.put(`/meetings/sessions/${d.session_id}/items/${d.item_id}/execution`, { status: st, note }); onDone(); } catch (e) { setMsg({ ok: false, text: errText(e) }); } };
  return (
    <ModalShell title={`متابعة تنفيذ القرار (${d.decision_no})`} icon="checkmark-done-outline" onClose={onClose} testID="exec-modal">
      <Msg m={msg} testID="exec-msg" />
      <Text style={[mt.sub, { marginBottom: 10 }]}>{d.decision}</Text>
      <Chips options={EX} value={st} onChange={setSt} testPrefix="exec-status" />
      <View style={{ marginVertical: 10 }}><Field label="ما تم في التنفيذ" value={note} onChange={setNote} multiline testID="exec-note" /></View>
      <Text style={[mt.sub, { marginBottom: 10 }]}>المتابعة لا تغيّر نص المحضر المعتمد.</Text>
      <Btn icon="save-outline" label="حفظ" color="#2e7d32" onPress={save} testID="exec-save" />
    </ModalShell>);
};

const ReferModal = ({ d, councilId, onClose, onDone }: { d: any; councilId: string; onClose: () => void; onDone: (m: string) => void }) => {
  const [targets, setTargets] = useState<any[] | null>(null); const [to, setTo] = useState(''); const [note, setNote] = useState(''); const [msg, setMsg] = useState<M>(null);
  useEffect(() => { api.get(`/meetings/councils/${councilId}/referral-targets`).then((r) => setTargets(r.data.items)).catch((e) => setMsg({ ok: false, text: errText(e) })); }, [councilId]);
  const send = async () => { try { onDone((await api.post(`/meetings/sessions/${d.session_id}/items/${d.item_id}/refer`, { council_id: to, note })).data.message); } catch (e) { setMsg({ ok: false, text: errText(e) }); } };
  return (
    <ModalShell title="إحالة إلى مجلس أعلى" icon="arrow-up-circle-outline" onClose={onClose} testID="refer-modal">
      <Msg m={msg} testID="refer-msg" />
      <Text style={[mt.sub, { marginBottom: 10 }]}>يصل المجلس الأعلى عنوان البند ونص القرار ومرفقات البند فقط — لا المداولات ولا بقية المحضر. ويدرجه أمين سرّه بنداً مقترحاً في إحدى جلساته.</Text>
      {targets && !targets.length ? <Text style={{ color: '#c62828', textAlign: 'right' }} testID="refer-none">لا يوجد مجلس أعلى معرَّف في النظام لهذه الجهة.</Text>
        : <PickerField label="المجلس المُحال إليه" options={(targets || []).map((t) => ({ id: t.id, name: `${t.name} (${t.type_ar})` }))} value={to} onChange={setTo} testID="refer-target" />}
      <View style={{ marginVertical: 10 }}><Field label="ملاحظة للمجلس الأعلى (اختياري)" value={note} onChange={setNote} multiline testID="refer-note" minHeight={60} /></View>
      <Btn icon="send-outline" label="إحالة" color="#1a3a6b" disabled={!to} onPress={send} testID="refer-send" />
    </ModalShell>);
};

/** سجل قرارات المجلس: بحث · حالة التنفيذ · المتأخر · مستخرج القرار · الإحالة */
export const DecisionsRegister = ({ councilId, councilName, onOpenSession }: { councilId: string; councilName: string; onOpenSession: (id: string) => void }) => {
  const [d, setD] = useState<any>(null); const [q, setQ] = useState(''); const [status, setStatus] = useState(''); const [year, setYear] = useState('');
  const [msg, setMsg] = useState<M>(null); const [ex, setEx] = useState<any>(null); const [ref, setRef] = useState<any>(null);
  const load = useCallback(async () => {
    try { setD((await api.get(`/meetings/councils/${councilId}/decisions`, { params: { q, status, year } })).data); } catch (e) { setMsg({ ok: false, text: errText(e, 'تعذر جلب السجل') }); }
  }, [councilId, q, status, year]);
  useEffect(() => { const t = setTimeout(load, 250); return () => clearTimeout(t); }, [load]);
  const extract = async (x: any) => { try { downloadBlob((await api.get(`/meetings/sessions/${x.session_id}/items/${x.item_id}/extract`, { responseType: 'blob' })).data, `مستخرج قرار ${x.decision_no} - ${councilName}.pdf`); } catch (e) { setMsg({ ok: false, text: errText(e, 'تعذر إنشاء المستخرج') }); } };
  if (!d) return msg ? <Msg m={msg} testID="decisions-msg" /> : <ActivityIndicator style={{ marginTop: 20 }} />;
  const s = d.stats;
  const cards: [string, string, number, string][] = [['', 'كل القرارات', s.total, '#1a2540'], ['overdue', 'متأخر عن موعده', s.overdue, '#c62828'], ['pending', 'لم يبدأ', s.pending, '#64748b'], ['in_progress', 'جارٍ التنفيذ', s.in_progress, '#1565c0'], ['done', 'نُفّذ', s.done, '#2e7d32'], ['blocked', 'تعذّر', s.blocked, '#9f1239']];
  return (
    <View testID="decisions-register">
      <Msg m={msg} testID="decisions-msg" />
      <View style={{ flexDirection: 'row-reverse', flexWrap: 'wrap', gap: 8, marginBottom: 10 }}>
        {cards.map(([k, label, n, col]) => (
          <TouchableOpacity key={k || 'all'} onPress={() => setStatus(k)} testID={`decisions-card-${k || 'all'}`} style={{ minWidth: 120, flexGrow: 1, paddingVertical: 8, paddingHorizontal: 12, borderRadius: 12, borderWidth: 2, borderColor: status === k ? col : '#eef1f6', backgroundColor: status === k ? `${col}12` : '#fff' }}>
            <Text style={{ fontSize: 22, fontWeight: '900', color: col, textAlign: 'right' }}>{n}</Text>
            <Text style={{ fontSize: 12.5, fontWeight: '800', color: '#1a2540', textAlign: 'right' }}>{label}</Text>
          </TouchableOpacity>))}
      </View>
      <View style={[mt.row, { marginBottom: 10 }]}>
        <Field value={q} onChange={setQ} placeholder="بحث في نص القرار أو البند أو الجهة المكلّفة أو الرقم" testID="decisions-search" flex={2} />
        <PickerField label="" options={[{ id: '', name: 'كل الأعوام' }, ...d.years.map((y: string) => ({ id: y, name: y }))]} value={year} onChange={setYear} testID="decisions-year" noPlaceholder />
      </View>
      <Text style={[mt.sub, { marginBottom: 8 }]}>السجل من المحاضر المعتمدة فقط.</Text>
      {d.items.length ? d.items.map((x: any) => (
        <View key={x.session_id + x.item_id} style={[mt.box, { borderRightWidth: 4, borderRightColor: x.overdue ? '#c62828' : EX_COLOR[x.exec_status] }]} testID={`decision-${x.item_id}`}>
          <View style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
            <Text style={{ fontWeight: '900', color: '#1a3a6b' }}>قرار ({x.decision_no}) · {x.year}</Text>
            <TouchableOpacity onPress={() => onOpenSession(x.session_id)} testID={`decision-session-${x.item_id}`}><Text style={{ color: '#1565c0', fontSize: 12.5 }}>الجلسة {x.session_number} — {x.session_date}</Text></TouchableOpacity>
            <View style={{ flex: 1 }} />
            {!!x.outcome_ar && x.outcome && <Badge text={x.outcome_ar} color="#475569" />}
            <Badge text={x.exec_status_ar} color={EX_COLOR[x.exec_status]} testID={`decision-exec-${x.item_id}`} />
            {!!x.superseded && <Badge text={`${x.superseded.effect === 'revoke' ? 'أُلغي' : x.superseded.effect === 'amend' ? 'عُدِّل' : 'أُكِّد'} بالقرار (${x.superseded.decision_no}) — الجلسة ${x.superseded.number}`} color={x.superseded.effect === 'confirm' ? '#2e7d32' : '#b45309'} testID={`decision-superseded-${x.item_id}`} />}
            {!!x.reopens && <Badge text={`إعادة نظر في القرار (${x.reopens.decision_no}) — الجلسة ${x.reopens.number}`} color="#6d28d9" testID={`decision-reopens-${x.item_id}`} />}
            {x.overdue && <Badge text={`متأخر — الموعد ${x.due_date}`} color="#c62828" testID={`decision-overdue-${x.item_id}`} />}
          </View>
          <Text style={{ fontWeight: '800', color: '#1a2540', textAlign: 'right' }}>{x.title}</Text>
          <Text style={{ color: '#334155', textAlign: 'right', fontSize: 13.5, lineHeight: 22 }}>{x.decision}</Text>
          <Text style={mt.sub}>{x.assignee ? `الجهة المكلّفة: ${x.assignee}` : 'لم تُحدَّد جهة مكلّفة'}{x.due_date && !x.overdue ? ` · الموعد ${x.due_date}` : ''}{x.exec_note ? ` · المتابعة: ${x.exec_note} (${x.exec_by})` : ''}</Text>
          {!!x.referral && <Text style={[mt.sub, { color: '#6d28d9', fontWeight: '700' }]} testID={`decision-referral-${x.item_id}`}>
            أُحيل إلى {x.referral.to_council_name}: {x.referral.status_ar}{x.referral.result?.session_number ? ` الجلسة ${x.referral.result.session_number} (${x.referral.result.session_date})` : ''}{x.referral.result?.reason ? ` — ${x.referral.result.reason}` : ''}</Text>}
          <View style={{ flexDirection: 'row-reverse', gap: 8, flexWrap: 'wrap' }}>
            <Btn icon="document-text-outline" label="مستخرج القرار PDF" color="#1a3a6b" outline onPress={() => extract(x)} testID={`decision-extract-${x.item_id}`} />
            {d.can_edit && <Btn icon="checkmark-done-outline" label="متابعة التنفيذ" color="#2e7d32" outline onPress={() => setEx(x)} testID={`decision-exec-btn-${x.item_id}`} />}
            {d.can_edit && (!x.referral || x.referral.status === 'declined') && <Btn icon="arrow-up-circle-outline" label="إحالة لمجلس أعلى" color="#6d28d9" outline onPress={() => setRef(x)} testID={`decision-refer-${x.item_id}`} />}
          </View>
        </View>)) : <Text style={{ textAlign: 'center', color: '#94a3b8', padding: 24 }} testID="decisions-empty">لا توجد قرارات مطابقة</Text>}
      {!!ex && <ExecModal d={ex} onClose={() => setEx(null)} onDone={() => { setEx(null); setMsg({ ok: true, text: 'تم تحديث حالة التنفيذ' }); load(); }} />}
      {!!ref && <ReferModal d={ref} councilId={councilId} onClose={() => setRef(null)} onDone={(m) => { setRef(null); setMsg({ ok: true, text: m }); load(); }} />}
    </View>
  );
};

/** الإحالات الواردة من مجالس أدنى: إدراج في جلسة أو اعتذار */
export const IncomingReferrals = ({ councilId, onChanged }: { councilId: string; onChanged: () => void }) => {
  const [d, setD] = useState<any>(null); const [msg, setMsg] = useState<M>(null); const [pick, setPick] = useState<Record<string, string>>({});
  const load = useCallback(async () => { try { setD((await api.get(`/meetings/councils/${councilId}/referrals`)).data); } catch (e) { setMsg({ ok: false, text: errText(e) }); } }, [councilId]);
  useEffect(() => { load(); }, [load]);
  const act = async (fn: () => Promise<any>) => { try { setMsg({ ok: true, text: (await fn()).data.message }); await load(); onChanged(); } catch (e) { setMsg({ ok: false, text: errText(e) }); } };
  const file = async (rid: string, a: any) => { try { downloadBlob((await api.get(`/meetings/referrals/${rid}/files/${a.id}`, { responseType: 'blob' })).data, a.name); } catch (e) { setMsg({ ok: false, text: errText(e) }); } };
  if (!d) return msg ? <Msg m={msg} testID="referrals-msg" /> : <ActivityIndicator style={{ marginTop: 20 }} />;
  return (
    <View testID="referrals-list">
      <Msg m={msg} testID="referrals-msg" />
      {d.items.length ? d.items.map((r: any) => (
        <View key={r.id} style={mt.box} testID={`referral-${r.id}`}>
          <View style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
            <Ionicons name="arrow-up-circle" size={18} color="#6d28d9" />
            <Text style={{ flex: 1, fontWeight: '800', color: '#1a2540', textAlign: 'right' }}>{r.title}</Text>
            <Badge text={r.status_ar + (r.result?.session_number ? ` الجلسة ${r.result.session_number}` : '')} color={r.status === 'pending' ? '#ef6c00' : r.status === 'added' ? '#2e7d32' : '#64748b'} testID={`referral-status-${r.id}`} />
          </View>
          <Text style={mt.sub}>من {r.from_council_name} — الجلسة {r.from.number} بتاريخ {r.from.date}{r.from.decision_no ? ` · قرار (${r.from.decision_no})` : ''} · {r.by}</Text>
          <Text style={{ color: '#334155', textAlign: 'right', fontSize: 13.5, lineHeight: 22 }}>{r.text}</Text>
          {!!r.note && <Text style={mt.sub}>ملاحظة: {r.note}</Text>}
          {r.attachments.map((a: any) => <TouchableOpacity key={a.id} onPress={() => file(r.id, a)} testID={`referral-file-${a.id}`}><Text style={{ color: '#1565c0', textAlign: 'right', fontSize: 13 }}>مرفق: {a.name}</Text></TouchableOpacity>)}
          {r.status === 'declined' && <Text style={mt.sub}>سبب الاعتذار: {r.result?.reason}</Text>}
          {r.status === 'pending' && d.can_edit && (
            <View style={mt.row}>
              <PickerField label="إدراج في جلسة" options={d.sessions} value={pick[r.id] || ''} onChange={(v) => setPick({ ...pick, [r.id]: v })} testID={`referral-session-${r.id}`} />
              <Btn icon="add-circle-outline" label="إدراج بنداً في جدول الأعمال" color="#2e7d32" disabled={!pick[r.id]} onPress={() => act(() => api.post(`/meetings/referrals/${r.id}/add`, { session_id: pick[r.id] }))} testID={`referral-add-${r.id}`} />
              <Btn icon="close-circle-outline" label="اعتذار" color="#c62828" outline onPress={() => { const reason = window.prompt('سبب الاعتذار عن إدراج الإحالة:'); if (reason) act(() => api.post(`/meetings/referrals/${r.id}/decline`, { reason })); }} testID={`referral-decline-${r.id}`} />
            </View>)}
          {r.status === 'pending' && d.can_edit && !d.sessions.length && <Text style={[mt.sub, { color: '#b45309' }]}>لا توجد جلسة غير مقفلة — أنشئ جلسة جديدة ثم أدرج الإحالة فيها.</Text>}
        </View>)) : <Text style={{ textAlign: 'center', color: '#94a3b8', padding: 24 }} testID="referrals-empty">لا توجد إحالات واردة</Text>}
    </View>
  );
};
