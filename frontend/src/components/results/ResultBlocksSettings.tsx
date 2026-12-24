import React, { useState } from 'react';
import { View, Text, TextInput, TouchableOpacity } from 'react-native';
import api from '../../services/api';
import { rs } from './resultsUi';
import type { BData } from './ResultBlocksPanel';

const inp: any = { borderWidth: 1, borderColor: '#d7dce5', borderRadius: 8, paddingHorizontal: 10, paddingVertical: 8, fontSize: 13, textAlign: 'right', backgroundColor: '#fff' };
const hint: any = { fontSize: 11.5, color: '#64748b', textAlign: 'right', marginBottom: 4, marginTop: 8 };

const Switch = ({ on, onPress, yes, no, testID }: { on: boolean; onPress: () => void; yes: string; no: string; testID: string }) => (
  <TouchableOpacity onPress={onPress} testID={testID} style={{ paddingHorizontal: 14, paddingVertical: 8, borderRadius: 8, backgroundColor: on ? '#2e7d32' : '#e2e8f0' }}>
    <Text style={{ fontWeight: '800', fontSize: 12.5, color: on ? '#fff' : '#475569' }}>{on ? yes : no}</Text>
  </TouchableOpacity>
);

export const BlocksSettings = ({ d, onSaved }: { d: BData; onSaved: (m: { ok: boolean; text: string }) => void }) => {
  const [v, setV] = useState({ enabled: d.enabled, feed_enabled: d.feed_enabled, manual_enabled: d.manual_enabled, months: String(d.months), message: d.message, manual_message: d.manual_message, notify_message: d.notify_message });
  const [key, setKey] = useState('');
  const [url, setUrl] = useState(d.feed_url || '');
  const saveUrl = () => api.put('/results/blocks/key', { url: url.trim() }).then((r) => onSaved({ ok: true, text: r.data.message })).catch(fail);
  const saveKey = () => api.put('/results/blocks/key', { key: key.trim() }).then((r) => { setKey(''); onSaved({ ok: true, text: r.data.message }); }).catch(fail);
  const fail = (e: any) => onSaved({ ok: false, text: e?.response?.data?.detail || 'فشلت العملية' });
  const save = () => api.put('/results/blocks/settings', { ...v, months: Number(v.months) }).then((r) => onSaved({ ok: true, text: r.data.message })).catch(fail);
  return (
    <View style={rs.card} testID="blocks-settings">
      <View style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
        <Switch on={v.enabled} onPress={() => setV({ ...v, enabled: !v.enabled })} yes="الحجب مفعّل (للكل)" no="الحجب غير مفعّل (للكل)" testID="blocks-enabled-toggle" />
        <Text style={{ fontSize: 12, color: '#64748b', flex: 1, textAlign: 'right' }}>المفتاح العام: عند إيقافه يرى الجميع نتائجهم مهما كان الخياران أدناه.</Text>
      </View>
      <View style={{ marginTop: 10, paddingRight: 14, borderRightWidth: 3, borderRightColor: '#e2e8f0', opacity: v.enabled ? 1 : 0.45, gap: 8 }} testID="blocks-kinds">
        <View style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
          <Switch on={v.feed_enabled} onPress={() => setV({ ...v, feed_enabled: !v.feed_enabled })} yes="حجب الوافدين" no="رفع عن الوافدين" testID="blocks-feed-enabled-toggle" />
          <Text style={{ fontSize: 12.5, color: '#475569' }}>يُحجب من بلغت متأخراته (أشهر):</Text>
          <TextInput style={[inp, { width: 60, textAlign: 'center' }]} value={v.months} onChangeText={(x) => setV({ ...v, months: x })} testID="blocks-months" />
        </View>
        <View style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
          <Switch on={v.manual_enabled} onPress={() => setV({ ...v, manual_enabled: !v.manual_enabled })} yes="حجب من قبل الإدارة" no="رفع الحجب من قبل الإدارة" testID="blocks-manual-enabled-toggle" />
          <Text style={{ fontSize: 12, color: '#64748b', flex: 1, textAlign: 'right' }}>الرفع هنا مؤقت للجميع: القائمة تبقى كما هي، ويعود الحجب عند إعادة التشغيل.</Text>
        </View>
      </View>
      <Text style={hint}>رسالة الطالب المحجوب بالمتأخرات — «{'{n}'}» يُستبدل بعدد الأشهر</Text>
      <TextInput style={[inp, { minHeight: 48 }]} multiline value={v.message} onChangeText={(x) => setV({ ...v, message: x })} testID="blocks-message" />
      <Text style={hint}>رسالة الطالب المحجوب من الإدارة</Text>
      <TextInput style={inp} value={v.manual_message} onChangeText={(x) => setV({ ...v, manual_message: x })} testID="blocks-manual-message" />
      <Text style={hint}>نص الإشعار المسبق لمن ستُحجب نتيجته (يُرسل بزر «إشعار المحدد»)</Text>
      <TextInput style={[inp, { minHeight: 48 }]} multiline value={v.notify_message} onChangeText={(x) => setV({ ...v, notify_message: x })} testID="blocks-notify-message" />
      <TouchableOpacity style={[rs.btn, { backgroundColor: '#2962ff', alignSelf: 'flex-end', marginTop: 10 }]} onPress={save} testID="blocks-save-btn"><Text style={rs.btnTxt}>حفظ الإعدادات</Text></TouchableOpacity>
      <View style={{ borderTopWidth: 1, borderColor: '#eef1f6', marginTop: 14, paddingTop: 12 }}>
        <Text style={rs.title}>مفتاح مزامنة الوافدين</Text>
        <Text style={hint} testID="blocks-key-info">{d.key_set_at ? `مُدخل — ${d.key_set_by_name} · ${new Date(d.key_set_at).toLocaleString('ar-EG')}` : d.key_configured ? 'مُدخل من إعدادات الخادم. إدخال مفتاح هنا يحل محله.' : 'لم يُدخل مفتاح بعد'}
          {' · '}يولّده مدير نظام الوافدين. لا يُعرض بعد الحفظ.</Text>
        {d.can_key ? <View style={{ flexDirection: 'row-reverse', gap: 8, alignItems: 'center' }}>
          <TextInput style={[inp, { flex: 1, textAlign: 'left' }]} secureTextEntry autoComplete="off" placeholder="ألصق المفتاح الجديد هنا" value={key} onChangeText={setKey} testID="blocks-key-input" />
          <TouchableOpacity style={[rs.btn, { backgroundColor: '#b45309', opacity: key.trim() ? 1 : 0.45 }]} disabled={!key.trim()} onPress={saveKey} testID="blocks-key-save"><Text style={rs.btnTxt}>حفظ المفتاح</Text></TouchableOpacity>
        </View> : <Text style={hint}>إدخال المفتاح لمدير النظام فقط</Text>}
        <Text style={hint}>رابط نظام الوافدين الذي تُجلب منه متأخرات التغذية</Text>
        <View style={{ flexDirection: 'row-reverse', gap: 8, alignItems: 'center' }}>
          <TextInput style={[inp, { flex: 1, textAlign: 'left' }]} editable={d.can_key} autoCapitalize="none" placeholder="https://..." value={url} onChangeText={setUrl} testID="blocks-url-input" />
          {d.can_key && <TouchableOpacity style={[rs.btn, { backgroundColor: '#b45309', opacity: url.trim() ? 1 : 0.45 }]} disabled={!url.trim()} onPress={saveUrl} testID="blocks-url-save"><Text style={rs.btnTxt}>حفظ الرابط</Text></TouchableOpacity>}
        </View>
      </View>
    </View>
  );
};
