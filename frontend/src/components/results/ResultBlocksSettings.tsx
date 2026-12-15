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
  const [v, setV] = useState({ enabled: d.enabled, months: String(d.months), message: d.message, manual_message: d.manual_message });
  const fail = (e: any) => onSaved({ ok: false, text: e?.response?.data?.detail || 'فشلت العملية' });
  const save = () => api.put('/results/blocks/settings', { ...v, months: Number(v.months) }).then((r) => onSaved({ ok: true, text: r.data.message })).catch(fail);
  return (
    <View style={rs.card} testID="blocks-settings">
      <View style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
        <Switch on={v.enabled} onPress={() => setV({ ...v, enabled: !v.enabled })} yes="الحجب مفعّل" no="الحجب معطّل" testID="blocks-enabled-toggle" />
        <Text style={{ fontSize: 12.5, color: '#475569' }}>يُحجب من بلغت متأخراته (أشهر):</Text>
        <TextInput style={[inp, { width: 60, textAlign: 'center' }]} value={v.months} onChangeText={(x) => setV({ ...v, months: x })} testID="blocks-months" />
      </View>
      <Text style={hint}>رسالة الطالب المحجوب بالمتأخرات — «{'{n}'}» يُستبدل بعدد الأشهر</Text>
      <TextInput style={[inp, { minHeight: 48 }]} multiline value={v.message} onChangeText={(x) => setV({ ...v, message: x })} testID="blocks-message" />
      <Text style={hint}>رسالة الطالب المحجوب من الإدارة</Text>
      <TextInput style={inp} value={v.manual_message} onChangeText={(x) => setV({ ...v, manual_message: x })} testID="blocks-manual-message" />
      <TouchableOpacity style={[rs.btn, { backgroundColor: '#2962ff', alignSelf: 'flex-end', marginTop: 10 }]} onPress={save} testID="blocks-save-btn"><Text style={rs.btnTxt}>حفظ الإعدادات</Text></TouchableOpacity>
      <Text style={hint} testID="blocks-key-info">{d.key_configured ? 'مفتاح المزامنة مضبوط في إعدادات الخادم. يولّده مدير نظام الوافدين، وإن غيّره يجب تحديثه هنا.' : 'مفتاح المزامنة غير مضبوط في إعدادات الخادم.'}</Text>
    </View>
  );
};
