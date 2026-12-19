import React, { useCallback, useEffect, useState } from 'react';
import { View, Text, TouchableOpacity, ActivityIndicator, Switch } from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import api from '../../services/api';
import { ModalShell } from '../results/resultsUi';
import { Btn, Msg, Badge, rc } from '../rc/rcUi';
import { Council, Session, Field, Chips, ROLE_AR, ST_COLOR, errText, mt, hijri } from './mtUi';
import { CouncilForm } from './CouncilForm';
import { DecisionsRegister, IncomingReferrals } from './CouncilFollowup';

const NewSession = ({ council, onClose, onDone }: { council: Council; onClose: () => void; onDone: (s: Session) => void }) => {
  const [f, setF] = useState({ date: new Date().toISOString().slice(0, 10), start_time: '', place: '', kind: 'regular', remote: false, title: '' });
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const save = async () => { try { onDone((await api.post(`/meetings/councils/${council.id}/sessions`, f)).data); } catch (e) { setMsg({ ok: false, text: errText(e) }); } };
  return (
    <ModalShell title={`جلسة جديدة — ${council.name}`} icon="calendar-outline" onClose={onClose} testID="session-new">
      <Msg m={msg} testID="session-new-msg" />
      <Chips options={[['regular', 'عادية'], ['extraordinary', 'استثنائية'], ['urgent', 'طارئة']]} value={f.kind} onChange={(v) => setF({ ...f, kind: v })} testPrefix="session-new-kind" />
      <View style={[mt.row, { marginTop: 10 }]}>
        <Field label="التاريخ (YYYY-MM-DD)" value={f.date} onChange={(v) => setF({ ...f, date: v })} testID="session-new-date" width={170} />
        <Field label="وقت البدء" value={f.start_time} onChange={(v) => setF({ ...f, start_time: v })} placeholder="10:00" testID="session-new-time" width={110} />
        <Field label="المكان" value={f.place} onChange={(v) => setF({ ...f, place: v })} testID="session-new-place" />
      </View>
      {!!hijri(f.date) && <Text style={[mt.sub, { marginTop: 6 }]} testID="session-new-date-hijri">التاريخ الهجري: {hijri(f.date)}</Text>}
      <View style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 6, marginTop: 10 }}><Switch value={f.remote} onValueChange={(v) => setF({ ...f, remote: v })} testID="session-new-remote" /><Text style={mt.sub}>اجتماع عن بُعد</Text></View>
      <Text style={[mt.sub, { marginVertical: 10 }]}>يُرقَّم تلقائياً ضمن العام الجامعي، ويُضاف بند «التصديق على محضر الجلسة السابقة» والبنود المؤجلة منها و«ما يستجد من أعمال».</Text>
      <Btn icon="add-circle-outline" label="إنشاء الجلسة (مسودة)" color="#2e7d32" onPress={save} testID="session-new-save" />
    </ModalShell>);
};

/** صفحة المجلس: الأعضاء + جلساته (للأعضاء فقط) */
export const CouncilView = ({ council, onBack, onOpen, onChanged }: { council: Council; onBack: () => void; onOpen: (id: string) => void; onChanged: (c: Council) => void }) => {
  const [list, setList] = useState<{ items: Session[]; can_create: boolean } | null>(null);
  const [err, setErr] = useState(''); const [modal, setModal] = useState<'' | 'new' | 'edit'>('');
  const [tab, setTab] = useState('sessions'); const [refs, setRefs] = useState(0);
  const loadRefs = useCallback(() => { if (council.my_role) api.get(`/meetings/councils/${council.id}/referrals`).then((r) => setRefs(r.data.pending)).catch(() => {}); }, [council.id, council.my_role]);
  useEffect(() => { loadRefs(); }, [loadRefs]);
  const load = useCallback(async () => {
    if (!council.my_role) { setList({ items: [], can_create: false }); return; }
    try { setList((await api.get(`/meetings/councils/${council.id}/sessions`)).data); } catch (e) { setErr(errText(e, 'تعذر جلب الجلسات')); }
  }, [council.id, council.my_role]);
  useEffect(() => { load(); }, [load]);
  const active = council.members.filter((m) => m.active);
  return (
    <View testID="council-view">
      <View style={[rc.card, { padding: 14, flexDirection: 'row-reverse', alignItems: 'center', gap: 10, flexWrap: 'wrap' }]}>
        <TouchableOpacity onPress={onBack} testID="council-back"><Ionicons name="arrow-forward" size={22} color="#2962ff" /></TouchableOpacity>
        <View style={{ flex: 1, minWidth: 220 }}>
          <Text style={{ fontSize: 18, fontWeight: '800', color: '#1a2540', textAlign: 'right' }} testID="council-title">{council.name}</Text>
          <Text style={mt.sub}>{council.type_ar}{council.committee_kind ? ` ${council.committee_kind === 'temporary' ? 'مؤقتة' : 'دائمة'}` : ''} · {council.owner_name} · النصاب {council.quorum_pct}%{council.is_active ? '' : ' · معطّل'}</Text>
        </View>
        {!!council.my_role && <Badge text={`صفتك: ${council.my_role_ar}`} color="#1565c0" testID="council-my-role" />}
        {council.can_manage && <Btn icon="create-outline" label="تعديل المجلس والأعضاء" color="#475569" outline onPress={() => setModal('edit')} testID="council-edit" />}
        {list?.can_create && <Btn icon="add-circle-outline" label="جلسة جديدة" color="#2e7d32" onPress={() => setModal('new')} testID="session-new-btn" />}
      </View>
      <View style={mt.box}>
        <Text style={mt.h}>الأعضاء ({active.length})</Text>
        <View style={{ flexDirection: 'row-reverse', flexWrap: 'wrap', gap: 6 }}>
          {active.map((m, i) => <Text key={i} style={{ fontSize: 12.5, paddingHorizontal: 9, paddingVertical: 4, borderRadius: 8, backgroundColor: m.role === 'member' ? '#f1f5f9' : '#e8eefc', color: '#1a2540' }}>
            {m.name}{m.role !== 'member' ? ` · ${ROLE_AR[m.role]}` : ''}{m.user_id ? '' : ' (بلا حساب)'}</Text>)}
        </View>
      </View>
      {!!err && <Text style={{ color: '#c62828', textAlign: 'right', marginBottom: 8 }} testID="council-error">{err}</Text>}
      {!council.my_role ? (
        <View style={[mt.box, { flexDirection: 'row-reverse', alignItems: 'center' }]} testID="council-closed-note">
          <Ionicons name="lock-closed" size={18} color="#6d28d9" />
          <Text style={{ flex: 1, textAlign: 'right', color: '#4c1d95', fontSize: 13, fontWeight: '700' }}>هذا المجلس مغلق على أعضائه. لك تعريفه وإدارة عضويته، أما جلساته ومحاضره وقراراته فلا يطّلع عليها إلا عضو مرتبط بحساب.</Text>
        </View>
      ) : <View style={{ flexDirection: 'row-reverse', gap: 6, flexWrap: 'wrap', marginBottom: 12 }}>
        {([['sessions', 'الجلسات والمحاضر', 'calendar-outline'], ['decisions', 'سجل القرارات', 'list-circle-outline'], ['referrals', `الإحالات الواردة${refs ? ` (${refs})` : ''}`, 'arrow-up-circle-outline']] as [string, string, any][]).map(([k, label, icon]) => (
          <TouchableOpacity key={k} onPress={() => setTab(k)} testID={`council-tab-${k}`} style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 6, paddingVertical: 9, paddingHorizontal: 14, borderRadius: 10, backgroundColor: tab === k ? '#1a2540' : '#fff', borderWidth: 1, borderColor: tab === k ? '#1a2540' : k === 'referrals' && refs ? '#ef6c00' : '#e3e7ee' }}>
            <Ionicons name={icon} size={15} color={tab === k ? '#fff' : '#1a2540'} /><Text style={{ fontSize: 13, fontWeight: '800', color: tab === k ? '#fff' : '#1a2540' }}>{label}</Text>
          </TouchableOpacity>))}
      </View>}
      {!council.my_role ? null : tab === 'decisions' ? <DecisionsRegister councilId={council.id} councilName={council.name} onOpenSession={onOpen} />
        : tab === 'referrals' ? <IncomingReferrals councilId={council.id} onChanged={() => { loadRefs(); load(); }} />
        : !list ? <ActivityIndicator style={{ marginTop: 20 }} /> : (
        <View style={rc.card} testID="sessions-list">
          <View style={[rc.tr, { backgroundColor: '#f8fafc' }]}>
            <Text style={[rc.th, { width: 90 }]}>الجلسة</Text><Text style={[rc.th, { width: 100 }]}>التاريخ</Text><Text style={[rc.th, { flex: 1 }]}>النوع والمكان</Text>
            <Text style={[rc.th, { width: 110 }]}>الحضور</Text><Text style={[rc.th, { width: 80 }]}>القرارات</Text><Text style={[rc.th, { width: 170 }]}>الحالة</Text>
          </View>
          {list.items.length ? list.items.map((s) => (
            <TouchableOpacity key={s.id} style={rc.tr} onPress={() => onOpen(s.id)} testID={`session-row-${s.id}`}>
              <Text style={[rc.td, { width: 90, fontWeight: '800' }]}>{s.number} / {s.year}</Text>
              <Text style={[rc.td, { width: 100 }]}>{s.date}</Text>
              <Text style={[rc.td, { flex: 1 }]} numberOfLines={1}>{s.kind_ar}{s.place ? ` · ${s.place}` : ''}</Text>
              <Text style={[rc.td, { width: 110, color: s.quorum.met ? '#2e7d32' : '#c62828' }]}>{s.quorum.present} من {s.quorum.members}</Text>
              <Text style={[rc.td, { width: 80 }]}>{s.decisions_count}</Text>
              <View style={{ width: 170, gap: 3 }}>
                <Badge text={s.status_ar} color={ST_COLOR[s.status]} />
                {!!s.ratified && <Badge text={`صُودق عليه في الجلسة ${s.ratified.number}`} color="#0f766e" />}
              </View>
            </TouchableOpacity>
          )) : <Text style={{ textAlign: 'center', color: '#94a3b8', padding: 24 }} testID="sessions-empty">لا توجد جلسات بعد</Text>}
        </View>)}
      {modal === 'new' && <NewSession council={council} onClose={() => setModal('')} onDone={(s) => { setModal(''); onOpen(s.id); }} />}
      {modal === 'edit' && <CouncilForm council={council} onClose={() => setModal('')} onSaved={(c) => { setModal(''); onChanged(c); }} />}
    </View>
  );
};
