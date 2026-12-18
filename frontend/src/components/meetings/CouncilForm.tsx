import React, { useEffect, useState } from 'react';
import { View, Text, TouchableOpacity, Switch } from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import api from '../../services/api';
import { ModalShell, PickerField } from '../results/resultsUi';
import { Btn, Msg } from '../rc/rcUi';
import { Council, Member, Field, Chips, ROLE_AR, errText, mt } from './mtUi';

const OWNER_KEY: Record<string, string> = { faculty: 'faculties', department: 'departments', org_unit: 'org_units' };
const TYPE_OWNER: Record<string, string> = { trustees: 'university', university: 'university', faculty: 'faculty', department: 'department', unit: 'org_unit' };

const UserLink = ({ m, onPick, idx }: { m: Member; onPick: (id: string, name?: string) => void; idx: number }) => {
  const [q, setQ] = useState(''); const [res, setRes] = useState<any[]>([]);
  useEffect(() => {
    if (q.trim().length < 2) { setRes([]); return; }
    const t = setTimeout(() => api.get('/meetings/user-search', { params: { q } }).then((r) => setRes(r.data.items)).catch(() => setRes([])), 300);
    return () => clearTimeout(t);
  }, [q]);
  if (m.user_id) return (
    <TouchableOpacity onPress={() => onPick('')} style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 4 }} testID={`council-member-unlink-${idx}`}>
      <Ionicons name="person-circle" size={16} color="#2e7d32" /><Text style={{ fontSize: 12, color: '#2e7d32', fontWeight: '700' }}>مرتبط بحساب · فك</Text>
    </TouchableOpacity>);
  return (
    <View style={{ width: 190 }}>
      <Field value={q} onChange={setQ} placeholder="ربط بحساب (بحث بالاسم)" testID={`council-member-user-${idx}`} />
      {res.map((u) => (
        <TouchableOpacity key={u.id} onPress={() => { onPick(u.id, u.name); setQ(''); setRes([]); }} style={{ padding: 6, backgroundColor: '#f1f5f9', borderRadius: 6, marginTop: 2 }} testID={`council-member-user-opt-${u.id}`}>
          <Text style={{ fontSize: 12.5, textAlign: 'right', color: '#1a2540' }}>{u.name} · {u.username}</Text>
        </TouchableOpacity>))}
    </View>);
};

/** تعريف مجلس/لجنة وأعضائه — لصاحب صلاحية «تعريف المجالس» ضمن نطاق الجهة */
export const CouncilForm = ({ council, onClose, onSaved }: { council: Council | null; onClose: () => void; onSaved: (c: Council) => void }) => {
  const [meta, setMeta] = useState<any>(null);
  const [f, setF] = useState<any>(council ? { ...council } : { name: '', type: 'faculty', owner_type: 'faculty', owner_id: '', quorum_pct: 50, chair_casting_vote: true, committee_kind: 'permanent', note: '', is_active: true, members: [] });
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null); const [busy, setBusy] = useState(false);
  useEffect(() => { api.get('/meetings/meta').then((r) => { setMeta(r.data); if (!council && r.data.university && !r.data.faculties.length) setF((x: any) => ({ ...x, type: 'university', owner_type: 'university' })); }).catch((e) => setMsg({ ok: false, text: errText(e) })); }, []);
  const ownerType = f.type === 'committee' ? f.owner_type : TYPE_OWNER[f.type];
  const setM = (i: number, p: Partial<Member>) => setF({ ...f, members: f.members.map((m: Member, j: number) => (j === i ? { ...m, ...p } : m)) });
  const types = meta ? Object.entries(meta.types).filter(([k]) => meta.university || !['trustees', 'university'].includes(k)).map(([id, name]) => ({ id, name: String(name) })) : [];
  const save = async () => {
    setBusy(true); setMsg(null);
    try {
      const body = { ...f, owner_type: ownerType, quorum_pct: Number(f.quorum_pct) };
      const r = council ? await api.put(`/meetings/councils/${council.id}`, body) : await api.post('/meetings/councils', body);
      onSaved(r.data);
    } catch (e) { setMsg({ ok: false, text: errText(e, 'تعذر الحفظ') }); } finally { setBusy(false); }
  };
  return (
    <ModalShell title={council ? `تعديل: ${council.name}` : 'مجلس / لجنة جديدة'} icon="people-outline" onClose={onClose} testID="council-form">
      <Msg m={msg} testID="council-form-msg" />
      {!council && <View style={mt.row}>
        <PickerField label="النوع" options={types} value={f.type} onChange={(v) => setF({ ...f, type: v, owner_id: '' })} testID="council-type" noPlaceholder />
        {f.type === 'committee' && <PickerField label="تتبع" options={[...(meta?.university ? [{ id: 'university', name: 'الجامعة' }] : []), { id: 'faculty', name: 'كلية' }, { id: 'department', name: 'قسم' }, { id: 'org_unit', name: 'وحدة إدارية' }]}
          value={f.owner_type} onChange={(v) => setF({ ...f, owner_type: v, owner_id: '' })} testID="council-owner-type" noPlaceholder />}
        {ownerType !== 'university' && <PickerField label="الجهة المالكة" options={meta?.[OWNER_KEY[ownerType]] || []} value={f.owner_id} onChange={(v) => setF({ ...f, owner_id: v })} testID="council-owner" />}
      </View>}
      <View style={[mt.row, { marginTop: 10 }]}>
        <Field label="اسم المجلس" value={f.name} onChange={(v) => setF({ ...f, name: v })} testID="council-name" placeholder="مثال: مجلس كلية الشريعة والقانون" flex={2} />
        <Field label="النصاب (% من الأعضاء)" value={String(f.quorum_pct)} onChange={(v) => setF({ ...f, quorum_pct: v.replace(/[^0-9.]/g, '') })} testID="council-quorum" width={150} />
      </View>
      <Text style={[mt.sub, { marginTop: 4 }]}>50 = النصف + 1. غير ذلك: النسبة مقرّبة للأعلى (مثل 67 للثلثين).</Text>
      {f.type === 'committee' && <View style={{ marginTop: 10 }}><Chips options={[['permanent', 'لجنة دائمة'], ['temporary', 'لجنة مؤقتة']]} value={f.committee_kind} onChange={(v) => setF({ ...f, committee_kind: v })} testPrefix="council-kind" /></View>}
      <View style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 16, marginTop: 10, flexWrap: 'wrap' }}>
        <View style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 6 }}><Switch value={f.chair_casting_vote} onValueChange={(v) => setF({ ...f, chair_casting_vote: v })} testID="council-casting" /><Text style={mt.sub}>صوت الرئيس مرجِّح عند التساوي</Text></View>
        {!!council && <View style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 6 }}><Switch value={f.is_active} onValueChange={(v) => setF({ ...f, is_active: v })} testID="council-active" /><Text style={mt.sub}>المجلس فعّال (تُنشأ له جلسات)</Text></View>}
      </View>
      <Text style={[mt.h, { marginTop: 16 }]}>الأعضاء</Text>
      <Text style={mt.sub}>المجلس مغلق: لا يطّلع على جلساته ومحاضره إلا العضو المرتبط بحساب. الرئيس ونائبه وأمين السر يحررون المحاضر. العضو بلا حساب (كأعضاء من خارج الجامعة) يُسجَّل اسمه للحضور فقط.</Text>
      {f.members.map((m: Member, i: number) => (
        <View key={i} style={{ borderWidth: 1, borderColor: '#eef1f6', borderRadius: 10, padding: 8, marginTop: 8, gap: 6, opacity: m.active ? 1 : 0.55 }} testID={`council-member-${i}`}>
          <View style={mt.row}>
            <Field value={m.name} onChange={(v) => setM(i, { name: v })} placeholder="الاسم" testID={`council-member-name-${i}`} />
            <Field value={m.title} onChange={(v) => setM(i, { title: v })} placeholder="المنصب / الصفة" testID={`council-member-title-${i}`} />
            <UserLink m={m} idx={i} onPick={(id, name) => setM(i, { user_id: id, ...(name && !m.name ? { name } : {}) })} />
          </View>
          <View style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
            <Chips options={Object.entries(ROLE_AR) as any} value={m.role} onChange={(v) => setM(i, { role: v })} testPrefix={`council-member-role-${i}`} />
            <View style={{ flex: 1 }} />
            <TouchableOpacity onPress={() => setM(i, { active: !m.active })} testID={`council-member-active-${i}`}><Text style={{ fontSize: 12, fontWeight: '700', color: m.active ? '#ef6c00' : '#2e7d32' }}>{m.active ? 'إيقاف العضوية' : 'تفعيل'}</Text></TouchableOpacity>
            {!m.id && <TouchableOpacity onPress={() => setF({ ...f, members: f.members.filter((_: any, j: number) => j !== i) })} testID={`council-member-del-${i}`}><Ionicons name="trash-outline" size={16} color="#c62828" /></TouchableOpacity>}
          </View>
        </View>))}
      <View style={{ flexDirection: 'row-reverse', gap: 8, marginTop: 12, flexWrap: 'wrap' }}>
        <Btn icon="person-add-outline" label="إضافة عضو" color="#1565c0" outline onPress={() => setF({ ...f, members: [...f.members, { name: '', title: '', role: f.members.length ? 'member' : 'chair', user_id: '', active: true }] })} testID="council-member-add" />
        <View style={{ flex: 1 }} />
        <Btn icon="save-outline" label={busy ? 'جارٍ الحفظ…' : 'حفظ'} color="#2e7d32" disabled={busy} onPress={save} testID="council-save" />
      </View>
    </ModalShell>
  );
};
