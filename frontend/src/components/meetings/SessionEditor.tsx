import React, { useCallback, useEffect, useState } from 'react';
import { View, Text, TouchableOpacity, ActivityIndicator, Switch } from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import api from '../../services/api';
import { Btn, Msg, Badge, rc } from '../rc/rcUi';
import { Session, Field, Chips, ATT, ST_COLOR, errText, mt, hijri, PickField } from './mtUi';
import { SessionAgenda } from './SessionAgenda';
import { SessionApproval } from './SessionApproval';
import { AgendaDraft, InviteModal } from './SessionInvite';

const TABS: [string, string, any][] = [['info', 'بيانات الجلسة', 'information-circle-outline'], ['att', 'الحضور والنصاب', 'people-outline'], ['agenda', 'جدول الأعمال والمداولات', 'list-outline'], ['sign', 'المحضر والاعتماد', 'shield-checkmark-outline']];

const Attendance = ({ s, setS, ro, people, onRefresh }: { s: Session; setS: (p: Partial<Session>) => void; ro: boolean; people: any[]; onRefresh: () => void }) => {
  const present = s.attendance.filter((a) => a.status === 'present' || a.status === 'delegate').length;
  const need = s.quorum.required, ok = s.attendance.length > 0 && present >= need;
  const setA = (i: number, p: any) => setS({ attendance: s.attendance.map((a, j) => (j === i ? { ...a, ...p } : a)) });
  const setG = (i: number, p: any) => setS({ guests: s.guests.map((g, j) => (j === i ? { ...g, ...p } : g)) });
  const sugg = people.filter((p) => !s.guests.some((g) => g.name === p.name));
  return (
    <View testID="session-attendance">
      <View style={[mt.box, { flexDirection: 'row-reverse', alignItems: 'center', flexWrap: 'wrap' }]}>
        <Ionicons name={ok ? 'checkmark-circle' : 'alert-circle'} size={20} color={ok ? '#2e7d32' : '#c62828'} />
        <Text style={{ fontWeight: '800', color: ok ? '#2e7d32' : '#c62828' }} testID="quorum-state">{ok ? 'النصاب مكتمل' : 'النصاب غير مكتمل'} — الحاضرون {present} من {s.attendance.length} · المطلوب {need}</Text>
        <View style={{ flex: 1 }} />
        {!ro && <Btn icon="refresh-outline" label="تحديث من عضوية المجلس" color="#475569" outline onPress={onRefresh} testID="att-refresh" />}
      </View>
      <View style={rc.card}>
        {s.attendance.map((a, i) => (
          <View key={a.member_id} style={rc.tr} testID={`att-row-${i}`}>
            <View style={{ flex: 2, minWidth: 160 }}>
              <Text style={[rc.td, { fontWeight: '700' }]}>{a.name}</Text>
              <Text style={{ fontSize: 11.5, color: '#64748b', textAlign: 'right' }}>{a.role_ar}{a.title ? ` · ${a.title}` : ''}</Text>
            </View>
            <Chips options={ATT} value={a.status} onChange={(v) => setA(i, { status: v })} testPrefix={`att-${i}`} disabled={ro} />
            {a.status === 'delegate' && <Field value={a.delegate_name} onChange={(v) => setA(i, { delegate_name: v })} placeholder="اسم المنيب عنه" testID={`att-delegate-${i}`} width={170} editable={!ro} />}
            <Field value={a.note} onChange={(v) => setA(i, { note: v })} placeholder="ملاحظة (تأخر، غادر…)" testID={`att-note-${i}`} editable={!ro} />
          </View>))}
      </View>
      <View style={mt.box}>
        <Text style={mt.h}>مدعوون من خارج المجلس</Text>
        <Text style={mt.sub}>لا يُحتسبون في النصاب ولا التصويت. تُحفظ أسماؤهم لتُقترح في الجلسات القادمة.</Text>
        {s.guests.map((g, i) => (
          <View key={i} style={mt.row}>
            <Field value={g.name} onChange={(v) => setG(i, { name: v })} placeholder="الاسم" testID={`guest-name-${i}`} editable={!ro} />
            <Field value={g.title} onChange={(v) => setG(i, { title: v })} placeholder="الصفة" testID={`guest-title-${i}`} editable={!ro} />
            {!ro && <TouchableOpacity onPress={() => setS({ guests: s.guests.filter((_, j) => j !== i) })} testID={`guest-del-${i}`}><Ionicons name="close-circle" size={18} color="#c62828" /></TouchableOpacity>}
          </View>))}
        {!ro && <View style={{ flexDirection: 'row-reverse', gap: 6, flexWrap: 'wrap', alignItems: 'center' }}>
          <Btn icon="person-add-outline" label="إضافة مدعو" color="#1565c0" outline onPress={() => setS({ guests: [...s.guests, { name: '', title: '' }] })} testID="guest-add" />
          {sugg.map((p, i) => <TouchableOpacity key={i} onPress={() => setS({ guests: [...s.guests, p] })} style={{ paddingVertical: 5, paddingHorizontal: 10, borderRadius: 8, backgroundColor: '#eef2ff' }} testID={`guest-sugg-${i}`}>
            <Text style={{ fontSize: 12.5, color: '#3730a3', fontWeight: '700' }}>+ {p.name}</Text></TouchableOpacity>)}
        </View>}
      </View>
    </View>
  );
};

/** محرر الجلسة: البيانات · الحضور · جدول الأعمال · المحضر والاعتماد */
export const SessionEditor = ({ sessionId, onBack }: { sessionId: string; onBack: () => void }) => {
  const [s, setSession] = useState<Session | null>(null); const [dirty, setDirty] = useState(false);
  const [tab, setTab] = useState('info'); const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null); const [people, setPeople] = useState<any[]>([]);
  const [err, setErr] = useState(''); const [invite, setInvite] = useState(false);
  const take = (x: Session) => { setSession(x); setDirty(false); };
  const load = useCallback(async () => {
    try { const r = (await api.get(`/meetings/sessions/${sessionId}`)).data; take(r); api.get(`/meetings/councils/${r.council_id}/people`).then((p) => setPeople(p.data.items)).catch(() => {}); }
    catch (e) { setErr(errText(e, 'تعذر فتح الجلسة')); }
  }, [sessionId]);
  useEffect(() => { load(); }, [load]);
  if (err) return <Text style={{ color: '#c62828', textAlign: 'right' }} testID="session-error">{err}</Text>;
  if (!s) return <ActivityIndicator style={{ marginTop: 30 }} />;
  const ro = !s.can_edit;
  const setS = (p: Partial<Session>) => { setSession({ ...s, ...p }); setDirty(true); };
  const save = async () => {
    setMsg(null);
    try { take((await api.put(`/meetings/sessions/${s.id}`, s)).data); setMsg({ ok: true, text: 'تم الحفظ' }); return true; }
    catch (e) { setMsg({ ok: false, text: errText(e, 'تعذر الحفظ') }); return false; }
  };
  const back = () => { if (!dirty || window.confirm('توجد تعديلات غير محفوظة — الخروج دون حفظ؟')) onBack(); };
  return (
    <View testID="session-editor">
      <View style={[rc.card, { padding: 14, flexDirection: 'row-reverse', alignItems: 'center', gap: 10, flexWrap: 'wrap' }]}>
        <TouchableOpacity onPress={back} testID="session-back"><Ionicons name="arrow-forward" size={22} color="#2962ff" /></TouchableOpacity>
        <View style={{ flex: 1, minWidth: 220 }}>
          <Text style={{ fontSize: 18, fontWeight: '800', color: '#1a2540', textAlign: 'right' }} testID="session-title">{s.council_name} — الجلسة {s.kind_ar} رقم ({s.number}) · {s.year}</Text>
          <Text style={mt.sub} testID="session-date-hijri-head">{hijri(s.date) ? `${hijri(s.date)} الموافق ${s.date}م` : s.date}{s.place ? ` · ${s.place}` : ''}</Text>
        </View>
        <Badge text={s.status_ar} color={ST_COLOR[s.status]} testID="session-status" />
        {!ro && <Btn icon="save-outline" label={dirty ? 'حفظ التعديلات' : 'محفوظ'} color="#2e7d32" disabled={!dirty} onPress={save} testID="session-save" />}
      </View>
      {ro && s.status !== 'approved' && <Text style={[mt.sub, { marginBottom: 8, color: '#6d28d9', fontWeight: '700' }]} testID="session-readonly-note">{s.status === 'pending_sign' ? 'المحضر مقفل بانتظار التوقيع — لتعديله أعده للتحرير من تبويب «المحضر والاعتماد».' : 'للاطلاع فقط — تحرير المحضر للرئيس ونائبه وأمين السر.'}</Text>}
      <Msg m={msg} testID="session-msg" />
      <View style={{ flexDirection: 'row-reverse', gap: 6, flexWrap: 'wrap', marginBottom: 12 }}>
        {TABS.map(([k, label, icon]) => (
          <TouchableOpacity key={k} onPress={() => setTab(k)} testID={`session-tab-${k}`} style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 6, paddingVertical: 9, paddingHorizontal: 14, borderRadius: 10, backgroundColor: tab === k ? '#1a2540' : '#fff', borderWidth: 1, borderColor: tab === k ? '#1a2540' : '#e3e7ee' }}>
            <Ionicons name={icon} size={15} color={tab === k ? '#fff' : '#1a2540'} /><Text style={{ fontSize: 13, fontWeight: '800', color: tab === k ? '#fff' : '#1a2540' }}>{label}</Text>
          </TouchableOpacity>))}
      </View>
      {tab === 'info' && (
        <View testID="session-info-tab"><View style={mt.box} testID="session-info">
          <Chips options={[['regular', 'عادية'], ['extraordinary', 'استثنائية'], ['urgent', 'طارئة']]} value={s.kind} onChange={(v) => setS({ kind: v })} testPrefix="session-kind" disabled={ro} />
          <View style={mt.row}>
            <Field label="رقم الجلسة" value={String(s.number)} onChange={(v) => setS({ number: Number(v.replace(/[^0-9]/g, '') || 0) })} testID="session-number" width={110} editable={!ro} />
            <PickField label="التاريخ" value={s.date} onChange={(v) => setS({ date: v })} testID="session-date" editable={!ro} />
            <PickField type="time" label="وقت البدء" value={s.start_time} onChange={(v) => setS({ start_time: v })} testID="session-start" width={130} editable={!ro} />
            <PickField type="time" label="وقت الانتهاء" value={s.end_time} onChange={(v) => setS({ end_time: v })} testID="session-end" width={130} editable={!ro} />
            <Field label="مكان الاجتماع" value={s.place} onChange={(v) => setS({ place: v })} testID="session-place" editable={!ro} />
          </View>
          {!!hijri(s.date) && <Text style={mt.sub} testID="session-date-hijri">التاريخ الهجري: {hijri(s.date)} — يُكتب تلقائياً في المحضر</Text>}
          <View style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 6 }}><Switch value={s.remote} disabled={ro} onValueChange={(v) => setS({ remote: v })} testID="session-remote" /><Text style={mt.sub}>اجتماع عن بُعد</Text></View>
          <View style={mt.row}>
            <Field label="عنوان / موضوع الجلسة (اختياري)" value={s.title} onChange={(v) => setS({ title: v })} testID="session-subject" flex={2} editable={!ro} />
            <Field label="رئيس الجلسة" value={s.chair_name} onChange={(v) => setS({ chair_name: v })} testID="session-chair" editable={!ro} />
            <Field label="أمين السر" value={s.secretary_name} onChange={(v) => setS({ secretary_name: v })} testID="session-secretary" editable={!ro} />
          </View>
          {!!s.prev && <Text style={mt.sub}>المحضر السابق المعتمد: الجلسة رقم ({s.prev.number}) بتاريخ {s.prev.date} — يُصادَق عليه في البند الأول من هذه الجلسة.</Text>}
        </View>
          <AgendaDraft s={s} setS={setS} ro={ro} />
          {!ro && (s.status === 'draft' || s.status === 'invited') && (
            <View style={[mt.box, { flexDirection: 'row-reverse', alignItems: 'center', flexWrap: 'wrap' }]} testID="session-invite-cta">
              <Ionicons name="paper-plane-outline" size={18} color="#1565c0" />
              <Text style={{ flex: 1, minWidth: 220, textAlign: 'right', color: '#334155', fontSize: 13 }}>{s.invited_at ? `وُجّهت الدعوة إلى ${s.invited_count} عضو مرتبط بحساب (${String(s.invited_at).slice(0, 10)}).` : 'بعد إكمال البنود وجّه الدعوة للأعضاء: تصل حساباتهم إشعاراً، وتشاركها خارجياً بالواتساب أو البريد.'}</Text>
              <Btn icon="send-outline" label={s.status === 'invited' ? 'إعادة توجيه الدعوة' : 'توجيه الدعوة للأعضاء'} color="#1565c0" onPress={async () => { if (dirty && !(await save())) return; setInvite(true); }} testID="session-invite-open" />
            </View>)}
        </View>)}
      {invite && <InviteModal s={s} onClose={() => setInvite(false)} onSession={take} />}
      {tab === 'att' && <Attendance s={s} setS={setS} ro={ro} people={people} onRefresh={async () => { if (dirty && !(await save())) return; try { take((await api.post(`/meetings/sessions/${s.id}/refresh-members`)).data); } catch (e) { setMsg({ ok: false, text: errText(e) }); } }} />}
      {tab === 'agenda' && <SessionAgenda s={s} setS={setS} ro={ro} />}
      {tab === 'sign' && <SessionApproval s={s} dirty={dirty} onSession={take} save={save} />}
    </View>
  );
};
