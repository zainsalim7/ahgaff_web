import React, { useEffect, useState } from 'react';
import { View, Text, TouchableOpacity, ActivityIndicator, Linking } from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import api from '../../services/api';
import { ModalShell } from '../results/resultsUi';
import { Btn, Msg } from '../rc/rcUi';
import { Session, Field, emptyItem, errText, mt } from './mtUi';

/** بنود جدول الأعمال (العناوين فقط) — تُجمع قبل توجيه الدعوة */
export const AgendaDraft = ({ s, setS, ro }: { s: Session; setS: (p: Partial<Session>) => void; ro: boolean }) => {
  const items = s.items;
  const setI = (i: number, p: any) => setS({ items: items.map((x, j) => (j === i ? { ...x, ...p } : x)) });
  const move = (i: number, d: number) => { const a = [...items]; [a[i], a[i + d]] = [a[i + d], a[i]]; setS({ items: a }); };
  const add = () => { const at = items.findIndex((x) => x.kind === 'aob'); const a = [...items]; a.splice(at < 0 ? a.length : at, 0, emptyItem()); setS({ items: a }); };
  return (
    <View style={mt.box} testID="agenda-draft">
      <Text style={mt.h}>بنود جدول الأعمال ({items.length})</Text>
      <Text style={mt.sub}>أضف بنود الاجتماع هنا؛ تُذكر في الدعوة، ثم تُدوَّن مداولاتها وقراراتها من تبويب «جدول الأعمال والمداولات».</Text>
      {items.map((it, i) => (
        <View key={it.id || `n${i}`} style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 8, flexWrap: 'wrap' }} testID={`draft-item-${i}`}>
          <View style={{ width: 26, height: 26, borderRadius: 13, backgroundColor: '#1a2540', alignItems: 'center', justifyContent: 'center' }}><Text style={{ color: '#fff', fontWeight: '800', fontSize: 12 }}>{i + 1}</Text></View>
          <Field value={it.title} onChange={(v) => setI(i, { title: v })} placeholder="عنوان البند" testID={`draft-item-title-${i}`} flex={3} editable={!ro && it.kind !== 'ratify'} />
          <Field value={it.presenter} onChange={(v) => setI(i, { presenter: v })} placeholder="مقدّم البند" testID={`draft-item-presenter-${i}`} editable={!ro} />
          {!ro && <View style={{ flexDirection: 'row', gap: 6 }}>
            <TouchableOpacity disabled={i === 0} onPress={() => move(i, -1)} testID={`draft-item-up-${i}`}><Ionicons name="chevron-up" size={18} color={i === 0 ? '#cbd5e1' : '#475569'} /></TouchableOpacity>
            <TouchableOpacity disabled={i === items.length - 1} onPress={() => move(i, 1)} testID={`draft-item-down-${i}`}><Ionicons name="chevron-down" size={18} color={i === items.length - 1 ? '#cbd5e1' : '#475569'} /></TouchableOpacity>
            {it.kind !== 'ratify' && <TouchableOpacity onPress={() => setS({ items: items.filter((_, j) => j !== i) })} testID={`draft-item-del-${i}`}><Ionicons name="trash-outline" size={17} color="#c62828" /></TouchableOpacity>}
          </View>}
        </View>))}
      {!ro && <View style={{ flexDirection: 'row-reverse' }}><Btn icon="add-circle-outline" label="إضافة بند" color="#1565c0" outline onPress={add} testID="draft-item-add" /></View>}
    </View>
  );
};

/** نص الدعوة قابل للتعديل: إرسال لحسابات الأعضاء + مشاركة خارجية (واتساب / بريد / نسخ) */
export const InviteModal = ({ s, onClose, onSession }: { s: Session; onClose: () => void; onSession: (s: Session) => void }) => {
  const [text, setText] = useState(''); const [info, setInfo] = useState<{ with_account: number; without_account: string[] } | null>(null);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null); const [busy, setBusy] = useState(false);
  useEffect(() => {
    api.get(`/meetings/sessions/${s.id}/invite-text`).then((r) => { setText(r.data.text); setInfo(r.data); }).catch((e) => setMsg({ ok: false, text: errText(e, 'تعذر تجهيز نص الدعوة') }));
  }, [s.id]);
  const send = async () => {
    if (busy) return; setBusy(true); setMsg(null);
    try {
      if (s.status === 'draft') onSession((await api.post(`/meetings/sessions/${s.id}/status`, { to: 'invited', invite_text: text })).data);
      else { await api.post(`/meetings/sessions/${s.id}/invite`, { text }); onSession((await api.get(`/meetings/sessions/${s.id}`)).data); }
      setMsg({ ok: true, text: `أُرسلت الدعوة إلى ${info?.with_account ?? 0} عضو مرتبط بحساب` });
    } catch (e) { setMsg({ ok: false, text: errText(e, 'تعذر إرسال الدعوة') }); } finally { setBusy(false); }
  };
  const enc = encodeURIComponent(text);
  const copy = async () => { try { await navigator.clipboard.writeText(text); setMsg({ ok: true, text: 'نُسخ نص الدعوة' }); } catch { setMsg({ ok: false, text: 'تعذر النسخ' }); } };
  return (
    <ModalShell title="توجيه الدعوة للأعضاء" icon="paper-plane-outline" onClose={onClose} testID="invite-modal">
      <Msg m={msg} testID="invite-msg" />
      {!info && !msg ? <ActivityIndicator /> : <View style={{ gap: 10 }}>
        <Field label="نص الدعوة (يمكن تعديله قبل الإرسال)" value={text} onChange={setText} multiline minHeight={260} testID="invite-text" />
        {!!info && <Text style={mt.sub} testID="invite-info">تصل إشعاراً إلى {info.with_account} عضو مرتبط بحساب.{info.without_account.length ? ` بلا حساب (شاركهم خارجياً): ${info.without_account.join('، ')}.` : ''}</Text>}
        <View style={{ flexDirection: 'row-reverse', gap: 8, flexWrap: 'wrap' }}>
          <Btn icon="send" label={busy ? 'جارٍ الإرسال…' : 'إرسال لحسابات الأعضاء'} color="#1565c0" disabled={busy || !text.trim()} onPress={send} testID="invite-send" />
          <Btn icon="logo-whatsapp" label="واتساب" color="#128c7e" outline onPress={() => Linking.openURL(`https://wa.me/?text=${enc}`)} testID="invite-whatsapp" />
          <Btn icon="mail-outline" label="بريد إلكتروني" color="#475569" outline onPress={() => Linking.openURL(`mailto:?subject=${encodeURIComponent(`دعوة لاجتماع ${s.council_name}`)}&body=${enc}`)} testID="invite-email" />
          <Btn icon="copy-outline" label="نسخ النص" color="#475569" outline onPress={copy} testID="invite-copy" />
        </View>
      </View>}
    </ModalShell>
  );
};
