import React, { useState } from 'react';
import { Alert, Platform, Text, TouchableOpacity, View } from 'react-native';
import api from '../../services/api';

const ask = (m: string) => (Platform.OS === 'web' ? Promise.resolve(window.confirm(m)) : new Promise<boolean>((ok) => Alert.alert('تأكيد الدمج', m, [{ text: 'إلغاء', onPress: () => ok(false) }, { text: 'ادمج', onPress: () => ok(true) }])));
const tell = (m: string) => (Platform.OS === 'web' ? window.alert(m) : Alert.alert('', m));

/** 🔗 تنبيه التوليد: خانات متطابقة مع شعبة/مستوى آخر — هل المقصود محاضرة مشتركة؟ «نعم» = دمج المقررين كمشترك (الأداة القائمة) */
export const ShareCandidates = ({ items, onMerged }: { items: any[]; onMerged: (primaryId: string, removedIds: string[]) => void }) => {
  const [hidden, setHidden] = useState<string[]>([]);
  const [busy, setBusy] = useState('');
  const list = (items || []).filter((x) => !hidden.includes(x.a.id + x.b.id));
  if (!list.length) return null;
  const merge = async (x: any) => {
    const body = { course_ids: [x.a.id, x.b.id], primary_id: x.primary_id };
    setBusy(x.a.id + x.b.id);
    try {
      const p = (await api.post('/courses-tools/merge-shared', { ...body, dry_run: true })).data.plan;
      const ok = await ask(`سيصبح المقرران مقرراً واحداً مشتركاً «${p.primary.name}»:\n• خانات تُنقل: ${p.slots_to_move} (منها ${p.sync_groups} موعد متزامن يصير محاضرة واحدة)\n• محاضرات تُنقل: ${p.lectures_to_move} — تُوحَّد: ${p.lectures_to_merge}\n• الساعات بعد الدمج: ${p.new_weekly_hours}\nكشف حضور واحد يضم طلاب الشعبتين. يمكن الفك لاحقاً من صفحة المقررات «فك الدمج». متابعة؟`);
      if (!ok) return;
      const r = await api.post('/courses-tools/merge-shared', { ...body, dry_run: false });
      tell(r.data.message || 'تم الدمج');
      onMerged(x.primary_id, [x.a.id, x.b.id].filter((i) => i !== x.primary_id));
    } catch (e: any) {
      const d = e?.response?.data?.detail;
      tell(typeof d === 'string' ? d : 'تعذّر الدمج');
    } finally { setBusy(''); }
  };
  return (
    <View style={{ backgroundColor: '#fff8e1', borderColor: '#ffcc80', borderWidth: 1, borderRadius: 10, padding: 10, marginTop: 8 }} testID="share-candidates">
      <Text style={{ fontSize: 13, fontWeight: '800', color: '#e65100', textAlign: 'right' }}>هل المقصود محاضرة مشتركة؟ ({list.length})</Text>
      {list.map((x) => (
        <View key={x.a.id + x.b.id} style={{ marginTop: 8, borderTopWidth: 1, borderTopColor: '#ffe0b2', paddingTop: 8 }} testID="share-candidate-item">
          <Text style={{ fontSize: 12.5, color: '#3e2723', textAlign: 'right', lineHeight: 20 }}>
            «{x.a.name}» ({x.a.where}) يطابق «{x.b.name}» ({x.b.where}): المدرس نفسه والوقت نفسه{x.same_room ? ' والقاعة نفسها' : ''}{x.same_name ? ' واسم المقرر نفسه' : ''} — {x.matches.join('، ')}
          </Text>
          {x.blocked ? <Text style={{ fontSize: 12, color: '#b71c1c', textAlign: 'right', marginTop: 4 }} testID="share-candidate-blocked">{x.blocked}</Text> : (
            <View style={{ flexDirection: 'row-reverse', gap: 8, marginTop: 6, flexWrap: 'wrap' }}>
              <TouchableOpacity disabled={!!busy} onPress={() => merge(x)} style={{ backgroundColor: '#e65100', borderRadius: 999, paddingHorizontal: 12, paddingVertical: 6, opacity: busy ? 0.5 : 1 }} testID="share-candidate-merge-btn">
                <Text style={{ color: '#fff', fontWeight: '800', fontSize: 12 }}>{busy === x.a.id + x.b.id ? 'جارٍ…' : 'نعم، مشتركة — ادمج المقررين'}</Text>
              </TouchableOpacity>
              <TouchableOpacity onPress={() => setHidden([...hidden, x.a.id + x.b.id])} style={{ backgroundColor: '#f1f5f9', borderRadius: 999, paddingHorizontal: 12, paddingVertical: 6 }} testID="share-candidate-dismiss-btn">
                <Text style={{ color: '#475569', fontWeight: '800', fontSize: 12 }}>لا، منفصلتان</Text>
              </TouchableOpacity>
            </View>
          )}
        </View>
      ))}
    </View>
  );
};
