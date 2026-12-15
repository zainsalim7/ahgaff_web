import React, { useState } from 'react';
import { View, Text, TextInput, TouchableOpacity, Platform } from 'react-native';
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
  const [v, setV] = useState({ enabled: d.enabled, sync_enabled: d.sync_enabled, months: String(d.months), message: d.message, manual_message: d.manual_message });
  const [key, setKey] = useState('');
  const fail = (e: any) => onSaved({ ok: false, text: e?.response?.data?.detail || 'فشلت العملية' });
  const save = () => api.put('/results/blocks/settings', { ...v, months: Number(v.months) }).then((r) => onSaved({ ok: true, text: r.data.message })).catch(fail);
  const rotate = () => {
    if (Platform.OS === 'web' && !window.confirm('توليد مفتاح جديد يوقف المفتاح الحالي فوراً، ولن تُقبل مزامنات الوافدين حتى يوضع المفتاح الجديد عندهم. متابعة؟')) return;
    api.post('/results/blocks/key/rotate').then((r) => { setKey(r.data.key); onSaved({ ok: true, text: r.data.message }); }).catch(fail);
  };
  return (
    <View style={rs.card} testID="blocks-settings">
      <View style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
        <Switch on={v.enabled} onPress={() => setV({ ...v, enabled: !v.enabled })} yes="الحجب مفعّل" no="الحجب معطّل" testID="blocks-enabled-toggle" />
        <Switch on={v.sync_enabled} onPress={() => setV({ ...v, sync_enabled: !v.sync_enabled })} yes="المزامنة تعمل" no="المزامنة موقوفة" testID="blocks-sync-toggle" />
        <Text style={{ fontSize: 12.5, color: '#475569' }}>يُحجب من بلغت متأخراته (أشهر):</Text>
        <TextInput style={[inp, { width: 60, textAlign: 'center' }]} value={v.months} onChangeText={(x) => setV({ ...v, months: x })} testID="blocks-months" />
      </View>
      <Text style={hint}>رسالة الطالب المحجوب بالمتأخرات — «{'{n}'}» يُستبدل بعدد الأشهر</Text>
      <TextInput style={[inp, { minHeight: 48 }]} multiline value={v.message} onChangeText={(x) => setV({ ...v, message: x })} testID="blocks-message" />
      <Text style={hint}>رسالة الطالب المحجوب من الإدارة</Text>
      <TextInput style={inp} value={v.manual_message} onChangeText={(x) => setV({ ...v, manual_message: x })} testID="blocks-manual-message" />
      <TouchableOpacity style={[rs.btn, { backgroundColor: '#2962ff', alignSelf: 'flex-end', marginTop: 10 }]} onPress={save} testID="blocks-save-btn"><Text style={rs.btnTxt}>حفظ الإعدادات</Text></TouchableOpacity>
      <View style={{ borderTopWidth: 1, borderColor: '#eef1f6', marginTop: 14, paddingTop: 12 }}>
        <Text style={rs.title}>مفتاح المزامنة</Text>
        <Text style={hint} testID="blocks-key-info">{d.key.source === 'site' ? `مفتاح مولَّد من الموقع — ${d.key.rotated_by_name} · ${d.key.rotated_at ? new Date(d.key.rotated_at).toLocaleString('ar-EG') : ''}`
          : d.key.source === 'env' ? 'يُستخدم المفتاح المضبوط في إعدادات الخادم. توليد مفتاح من هنا يحل محله.' : 'لا يوجد مفتاح بعد'}</Text>
        {d.can_key ? <TouchableOpacity style={[rs.btn, { backgroundColor: '#b45309', alignSelf: 'flex-end' }]} onPress={rotate} testID="blocks-key-rotate"><Text style={rs.btnTxt}>توليد مفتاح جديد</Text></TouchableOpacity>
          : <Text style={hint}>تغيير المفتاح لمدير النظام فقط</Text>}
        {!!key && <View style={{ backgroundColor: '#fff7ed', borderWidth: 1, borderColor: '#fed7aa', borderRadius: 8, padding: 10, marginTop: 8 }}>
          <Text style={{ fontSize: 12, color: '#c2410c', textAlign: 'right', fontWeight: '700', marginBottom: 4 }}>انسخه الآن وضعه في نظام الوافدين — لن يُعرض مرة أخرى:</Text>
          <Text selectable style={{ fontFamily: 'monospace', fontSize: 13, textAlign: 'left' }} testID="blocks-key-value">{key}</Text>
        </View>}
      </View>
    </View>
  );
};
