import React, { useRef, useState } from 'react';
import { View, Text, TouchableOpacity } from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import api from '../../services/api';
import { downloadBlob } from '../results/resultsUi';
import { Btn, Msg, Badge, confirmBox } from '../rc/rcUi';
import { Session, Field, errText, mt } from './mtUi';

type M = { ok: boolean; text: string } | null;
const pickFile = (accept: string, cb: (f: File) => void) => { const i = document.createElement('input'); i.type = 'file'; i.accept = accept; i.onchange = () => i.files?.[0] && cb(i.files[0]); i.click(); };

/** المرفقات · حالة الجلسة · طباعة المحضر · التوقيع (ورقي أو إلكتروني) · الاعتماد */
export const SessionApproval = ({ s, dirty, onSession, save }: { s: Session; dirty: boolean; onSession: (s: Session) => void; save: () => Promise<boolean> }) => {
  const [msg, setMsg] = useState<M>(null); const busy = useRef(false);
  const [ad, setAd] = useState<{ title: string; text: string } | null>(null);
  const run = async (fn: () => Promise<any>, ok?: string) => {
    if (busy.current) return; busy.current = true; setMsg(null);
    try { const r = await fn(); if (r?.data?.id) onSession(r.data); if (ok) setMsg({ ok: true, text: ok }); } catch (e) { setMsg({ ok: false, text: errText(e) }); } finally { busy.current = false; }
  };
  const upload = (url: string, f: File, ok: string) => { const fd = new FormData(); fd.append('file', f); return run(() => api.post(url, fd, { headers: { 'Content-Type': 'multipart/form-data' } }), ok); };
  const openFile = async (id: string, name: string) => { try { downloadBlob((await api.get(`/meetings/sessions/${s.id}/files/${id}`, { responseType: 'blob' })).data, name); } catch (e) { setMsg({ ok: false, text: errText(e, 'تعذر فتح الملف') }); } };
  const pdf = async () => {
    if (dirty && !(await save())) return;
    try { downloadBlob((await api.get(`/meetings/sessions/${s.id}/pdf`, { responseType: 'blob' })).data, `محضر ${s.council_name} - جلسة ${s.number} (${s.year.replace('/', '-')}).pdf`); } catch (e) { setMsg({ ok: false, text: errText(e, 'تعذر إنشاء المحضر') }); }
  };
  const go = async (to: string, label: string) => {
    if (dirty && !(await save())) return;
    const post = (force = false) => api.post(`/meetings/sessions/${s.id}/status`, { to, force });
    if (busy.current) return; busy.current = true; setMsg(null);
    try { onSession((await post()).data); }
    catch (e: any) {
      if (e?.response?.status === 409 && await confirmBox(`${errText(e)}\n\nتأكيد الانعقاد دون نصاب؟ سيُذكر ذلك في المحضر.`)) { try { onSession((await post(true)).data); } catch (x) { setMsg({ ok: false, text: errText(x) }); } }
      else if (e?.response?.status !== 409) setMsg({ ok: false, text: errText(e, `تعذر الانتقال إلى «${label}»`) });
    } finally { busy.current = false; }
  };
  const sign = async (withImage: boolean) => {
    const send = (image = '') => run(() => api.post(`/meetings/sessions/${s.id}/sign`, { image }), 'تم التوقيع');
    if (!withImage) return send();
    pickFile('image/png,image/jpeg', (f) => { const r = new FileReader(); r.onload = () => send(String(r.result)); r.readAsDataURL(f); });
  };
  const unapprove = () => { const reason = window.prompt('سبب إلغاء اعتماد المحضر:'); if (reason) run(() => api.post(`/meetings/sessions/${s.id}/unapprove`, { reason }), 'أُلغي الاعتماد'); };
  const FWD: Record<string, string> = { invited: 'توجيه الدعوة', held: 'انعقدت الجلسة — بدء تحرير المحضر', pending_sign: 'إنهاء المحضر وطلب التوقيع' };
  const ORDER = ['draft', 'invited', 'held', 'pending_sign', 'approved'];
  const signed = (k: string) => s.signatures?.[k];
  return (
    <View testID="session-approval">
      <Msg m={msg} testID="session-approval-msg" />
      <View style={mt.box}>
        <Text style={mt.h}>المرفقات</Text>
        {s.attachments.length ? s.attachments.map((a) => (
          <View key={a.id} style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 8 }}>
            <Ionicons name="attach" size={16} color="#475569" />
            <TouchableOpacity onPress={() => openFile(a.id, a.name)} style={{ flex: 1 }} testID={`att-open-${a.id}`}><Text style={{ color: '#1565c0', textAlign: 'right', fontSize: 13 }}>{a.name}</Text></TouchableOpacity>
            {s.can_edit && <TouchableOpacity onPress={() => run(() => api.delete(`/meetings/sessions/${s.id}/attachments/${a.id}`))} testID={`att-del-${a.id}`}><Ionicons name="trash-outline" size={16} color="#c62828" /></TouchableOpacity>}
          </View>)) : <Text style={mt.sub}>لا توجد مرفقات</Text>}
        {s.can_edit && <View style={{ flexDirection: 'row-reverse' }}><Btn icon="cloud-upload-outline" label="إرفاق ملف" color="#475569" outline onPress={() => pickFile('*/*', (f) => upload(`/meetings/sessions/${s.id}/attachments`, f, 'تم الإرفاق'))} testID="att-add" /></View>}
      </View>
      <View style={mt.box}>
        <View style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
          <Text style={mt.h}>المحضر</Text>
          <View style={{ flex: 1 }} />
          <Btn icon="print-outline" label={s.status === 'approved' ? 'تنزيل المحضر المعتمد PDF' : 'معاينة / طباعة المحضر PDF'} color="#1a3a6b" onPress={pdf} testID="session-pdf" />
        </View>
        <Text style={mt.sub}>يصدر بترويسة الجهة المالكة للمجلس (الهوية البصرية للجامعة)، وقبل الاعتماد يحمل عبارة «مسودة غير معتمدة».</Text>
        {s.transitions.map((t) => { const fwd = ORDER.indexOf(t.to) > ORDER.indexOf(s.status); return (
          <View key={t.to} style={{ flexDirection: 'row-reverse' }}>
            <Btn icon={fwd ? 'arrow-back-circle' : 'arrow-undo-outline'} label={fwd ? FWD[t.to] : t.to === 'held' ? 'إعادة المحضر للتحرير (تُلغى التواقيع)' : `رجوع إلى «${t.label}»`} color={fwd ? '#1565c0' : '#ef6c00'} outline={!fwd} onPress={() => go(t.to, t.label)} testID={`session-go-${t.to}`} />
          </View>); })}
      </View>
      {s.status === 'invited' && (
        <View style={[mt.box, { flexDirection: 'row-reverse', alignItems: 'center', flexWrap: 'wrap' }]} testID="session-invite-box">
          <Ionicons name="notifications-outline" size={18} color="#1565c0" />
          <Text style={{ flex: 1, minWidth: 220, textAlign: 'right', color: '#334155', fontSize: 13 }} testID="session-invite-state">{s.invited_at ? `أُرسلت الدعوة بجدول الأعمال إلى ${s.invited_count} عضو مرتبط بحساب (${String(s.invited_at).slice(0, 10)}). الأعضاء بلا حساب يُبلَّغون خارج النظام.` : 'لم تُرسل دعوة بعد.'}</Text>
          {s.transitions.length > 0 && <Btn icon="send-outline" label="إعادة إرسال الدعوة (بعد تعديل الجدول)" color="#1565c0" outline onPress={async () => { if (dirty && !(await save())) return; run(async () => { const r = await api.post(`/meetings/sessions/${s.id}/invite`); onSession((await api.get(`/meetings/sessions/${s.id}`)).data); setMsg({ ok: true, text: r.data.message }); }); }} testID="session-invite-resend" />}
        </View>)}
      {(s.status === 'pending_sign' || s.status === 'approved') && (
        <View style={mt.box} testID="session-sign-box">
          <Text style={mt.h}>التوقيع والاعتماد</Text>
          <Text style={mt.sub}>الأصل: اطبع المحضر، يوقّعه الرئيس وأمين السر، ثم ارفع نسخته الممسوحة. أو يوقّعان إلكترونياً كلٌّ من حسابه.</Text>
          <View style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
            <Ionicons name="document-attach-outline" size={17} color="#475569" />
            {s.signed_copy ? <TouchableOpacity onPress={() => openFile(s.signed_copy!.id, s.signed_copy!.name)} testID="signed-copy-open"><Text style={{ color: '#1565c0', fontSize: 13, fontWeight: '700' }}>النسخة الموقّعة: {s.signed_copy.name} · {s.signed_copy.by}</Text></TouchableOpacity>
              : <Text style={mt.sub}>لم تُرفع نسخة ورقية موقّعة</Text>}
            {s.status === 'pending_sign' && s.transitions.length > 0 && <Btn icon="cloud-upload-outline" label={s.signed_copy ? 'استبدال النسخة' : 'رفع النسخة الورقية الموقّعة'} color="#0f766e" outline onPress={() => pickFile('application/pdf,image/*', (f) => upload(`/meetings/sessions/${s.id}/signed-copy`, f, 'تم رفع النسخة الموقّعة'))} testID="signed-copy-upload" />}
          </View>
          <View style={{ flexDirection: 'row-reverse', gap: 8, flexWrap: 'wrap' }}>
            {(['chair', 'secretary'] as const).map((k) => <Badge key={k} text={`${k === 'chair' ? 'الرئيس' : 'أمين السر'}: ${signed(k) ? `وقّع إلكترونياً — ${signed(k).name} (${signed(k).at.slice(0, 10)})` : 'لم يوقّع إلكترونياً'}`} color={signed(k) ? '#2e7d32' : '#64748b'} testID={`sign-state-${k}`} />)}
          </View>
          <View style={{ flexDirection: 'row-reverse', gap: 8, flexWrap: 'wrap' }}>
            {s.can_sign && <Btn icon="finger-print-outline" label="توقيع إلكتروني بحسابي" color="#6d28d9" onPress={() => sign(false)} testID="session-sign" />}
            {s.can_sign && <Btn icon="image-outline" label="توقيع مع صورة توقيعي" color="#6d28d9" outline onPress={() => sign(true)} testID="session-sign-image" />}
            {s.can_approve && <Btn icon="shield-checkmark" label="اعتماد المحضر وإقفاله" color="#2e7d32" disabled={!s.signed_copy && !(signed('chair') && signed('secretary'))} onPress={async () => { if (await confirmBox('اعتماد المحضر؟ يُقفل بعدها ولا يُعدّل.')) run(() => api.post(`/meetings/sessions/${s.id}/approve`), 'تم اعتماد المحضر'); }} testID="session-approve" />}
            {s.can_unapprove && <Btn icon="lock-open-outline" label="إلغاء الاعتماد" color="#c62828" outline onPress={unapprove} testID="session-unapprove" />}
          </View>
          {s.status === 'approved' && <Text style={{ color: '#2e7d32', fontWeight: '800', textAlign: 'right' }} testID="session-approved-note">اعتُمد المحضر في {String(s.approved_at).slice(0, 10)} — {s.approved_by}{s.ratified ? ` · صُودق عليه في الجلسة ${s.ratified.number}${s.ratified.status === 'amended' ? ' مع تعديلات' : ''}` : ' · بانتظار التصديق عليه في الجلسة التالية'}</Text>}
        </View>)}
      {s.status === 'approved' && (s.addenda.length > 0 || s.can_addendum) && (
        <View style={mt.box} testID="session-addenda">
          <Text style={mt.h}>ملاحق المحضر</Text>
          <Text style={mt.sub}>الملحق يُضاف بتوقيع رئيس المجلس للتصويب أو الاستدراك. لا يغيّر نص المحضر الأصلي، ولا يُحذف، ويُطبع في آخر المحضر.</Text>
          {s.addenda.map((a) => (
            <View key={a.id} style={{ borderRightWidth: 3, borderRightColor: '#6d28d9', paddingRight: 10, gap: 3 }} testID={`addendum-${a.no}`}>
              <Text style={{ fontWeight: '800', color: '#1a2540', textAlign: 'right' }}>ملحق ({a.no}){a.title ? `: ${a.title}` : ''}</Text>
              <Text style={{ color: '#334155', textAlign: 'right', fontSize: 13.5, lineHeight: 22 }}>{a.text}</Text>
              <Text style={mt.sub}>وقّعه {a.by} في {a.at.slice(0, 10)}</Text>
            </View>))}
          {s.can_addendum && !ad && <View style={{ flexDirection: 'row-reverse' }}><Btn icon="add-circle-outline" label="إضافة ملحق" color="#6d28d9" outline onPress={() => setAd({ title: '', text: '' })} testID="addendum-new" /></View>}
          {!!ad && <View style={{ gap: 8 }}>
            <Field label="عنوان الملحق (اختياري)" value={ad.title} onChange={(v) => setAd({ ...ad, title: v })} testID="addendum-title" />
            <Field label="نص الملحق" value={ad.text} onChange={(v) => setAd({ ...ad, text: v })} multiline testID="addendum-text" />
            <View style={{ flexDirection: 'row-reverse', gap: 8 }}>
              <Btn icon="finger-print-outline" label="توقيع الملحق وإضافته" color="#6d28d9" onPress={async () => { if (await confirmBox('إضافة الملحق بتوقيعك؟ لا يُعدّل ولا يُحذف بعد إضافته.')) { await run(async () => { const r = await api.post(`/meetings/sessions/${s.id}/addenda`, ad); setAd(null); return r; }, 'أُضيف الملحق'); } }} testID="addendum-save" />
              <Btn icon="close-outline" label="إلغاء" color="#64748b" outline onPress={() => setAd(null)} testID="addendum-cancel" />
            </View>
          </View>}
        </View>)}
    </View>
  );
};
