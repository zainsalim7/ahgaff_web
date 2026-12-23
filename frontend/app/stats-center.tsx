import React, { useEffect, useState } from 'react';
import { View, Text, ScrollView, TouchableOpacity } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { Ionicons } from '@expo/vector-icons';
import api, { facultiesAPI } from '../src/services/api';
import { PickerField, Opt, downloadBlob } from '../src/components/results/resultsUi';
import { Brand } from '../src/components/stats/StatTable';
import { Section } from '../src/components/stats/Section';
import { StaffData } from '../src/components/stats/StaffData';
import { Trends } from '../src/components/stats/Trends';

type Tab = 'students' | 'staff' | 'ministry' | 'trend' | 'data';
const TABS = [['students', 'الطلبة', 'people'], ['staff', 'الهيئة التدريسية والكادر', 'school'], ['ministry', 'نماذج الوزارة', 'document-text'], ['trend', 'اللقطات والمقارنة', 'trending-up'], ['data', 'بيانات الكادر', 'create']] as const;
const ENDPOINT: Record<string, string> = { students: '/stats-center/students', staff: '/stats-center/staff', ministry: '/stats-center/ministry' };
const HINT: Record<string, string> = {
  students: 'اضغط على عنوان الجدول لعرضه. الأرقام المسطَّرة تُفتح بالنقر لعرض أسماء أصحابها.',
  staff: 'اضغط على عنوان الجدول لعرضه. المؤهل واللقب والانتماء والحالة الوظيفية تُعبَّأ من تبويب «بيانات الكادر».',
  ministry: 'جداول نموذج التقرير السنوي للوزارة بأعمدتها. اضغط على العنوان لعرض الجدول، أو نزّلها كلها ملف Word بهوية الجامعة.',
};
const card = { backgroundColor: '#fff', borderRadius: 14, padding: 16, marginBottom: 14, borderWidth: 1, borderColor: '#e2e8f0' } as const;

export default function StatsCenter() {
  const [tab, setTab] = useState<Tab>('students');
  const [facs, setFacs] = useState<Opt[]>([]); const [fac, setFac] = useState(''); const [withRes, setWithRes] = useState(false);
  const [cat, setCat] = useState<Record<string, { key: string; title: string }[]>>({}); const [err, setErr] = useState('');
  const [lhs, setLhs] = useState<Opt[]>([]); const [lh, setLh] = useState(''); const [brand, setBrand] = useState<Brand | null>(null);
  useEffect(() => {
    facultiesAPI.getAll().then((r) => setFacs((r.data || []).map((x: any) => ({ id: x.id || x._id, name: x.name })))).catch(() => {});
    api.get('/stats-center/catalog').then((r) => setCat(r.data)).catch((e) => setErr(e?.response?.data?.detail || 'تعذر فتح مركز الإحصاء'));
    api.get('/stats-center/letterheads').then((r) => {
      setLhs(r.data.map((x: any) => ({ id: x.id, name: x.name + (x.is_default ? ' (الافتراضية)' : '') })));
      const saved = typeof localStorage !== 'undefined' ? localStorage.getItem('stc_letterhead') : '';
      setLh(r.data.some((x: any) => x.id === saved) ? saved! : r.data[0]?.id || 'default');
    }).catch(() => setLh('default'));
  }, []);
  useEffect(() => {
    if (!lh) return;
    if (typeof localStorage !== 'undefined' && lh !== 'default') localStorage.setItem('stc_letterhead', lh);
    api.get(`/stats-center/letterheads/${lh}`).then((r) => setBrand(r.data)).catch(() => setBrand(null));
  }, [lh]);
  const docx = () => api.get('/stats-center/ministry/docx', { params: { letterhead_id: brand?.id || '' }, responseType: 'blob' }).then((r) => downloadBlob(r.data, 'نماذج التقرير السنوي.docx')).catch(() => setErr('تعذر التنزيل'));
  const isTables = tab === 'students' || tab === 'staff' || tab === 'ministry';
  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: '#f4f6fb' }} edges={['bottom']}>
      <ScrollView style={{ flex: 1 }} contentContainerStyle={{ padding: 20, paddingBottom: 60, maxWidth: 1250, width: '100%', alignSelf: 'center' }}>
        <View style={{ flexDirection: 'row-reverse', gap: 8, marginBottom: 14, flexWrap: 'wrap' }}>
          {TABS.map(([k, label, icon]) => (
            <TouchableOpacity key={k} onPress={() => setTab(k)} testID={`stc-tab-${k}`}
              style={{ flexDirection: 'row-reverse', gap: 6, alignItems: 'center', paddingVertical: 9, paddingHorizontal: 16, borderRadius: 999, backgroundColor: tab === k ? '#1a2540' : '#fff', borderWidth: 1, borderColor: tab === k ? '#1a2540' : '#dbe2ea' }}>
              <Ionicons name={icon as any} size={15} color={tab === k ? '#fff' : '#1a2540'} /><Text style={{ color: tab === k ? '#fff' : '#1a2540', fontWeight: '800' }}>{label}</Text>
            </TouchableOpacity>
          ))}
        </View>
        {!!err && <Text style={{ color: '#b91c1c', textAlign: 'right', marginBottom: 10 }} testID="stc-error">{err}</Text>}
        {tab === 'data' && <StaffData />}
        {tab === 'trend' && <Trends brand={brand} />}
        {isTables && (
          <>
            <View style={[card, { flexDirection: 'row-reverse', gap: 12, flexWrap: 'wrap', alignItems: 'flex-end' }]}>
              <Text style={{ textAlign: 'right', color: '#475569', fontSize: 12.5, lineHeight: 20, flex: 1, minWidth: 240 }} testID="stc-hint">{HINT[tab]}</Text>
              {tab === 'students' && <PickerField label="الكلية" options={facs} value={fac} onChange={setFac} testID="stc-faculty" allLabel="كل الكليات" maxWidth={240} />}
              <PickerField label="كليشة الطباعة والتصدير" options={lhs} value={lh === 'default' ? '' : lh} onChange={(v) => v && setLh(v)} testID="stc-letterhead" maxWidth={250} />
              {tab === 'ministry' && (
                <TouchableOpacity onPress={docx} testID="stc-ministry-docx" style={{ flexDirection: 'row-reverse', gap: 6, alignItems: 'center', backgroundColor: '#1565c0', borderRadius: 999, paddingVertical: 9, paddingHorizontal: 16 }}>
                  <Ionicons name="download-outline" size={15} color="#fff" /><Text style={{ color: '#fff', fontWeight: '800' }}>نزّل كل النماذج (Word)</Text>
                </TouchableOpacity>
              )}
            </View>
            {tab === 'students' && (
              <TouchableOpacity onPress={() => setWithRes(!withRes)} testID="stc-results-toggle" style={{ flexDirection: 'row-reverse', gap: 6, alignItems: 'center', marginBottom: 10 }}>
                <Ionicons name={withRes ? 'checkbox' : 'square-outline'} size={20} color="#0f766e" /><Text style={{ color: '#1a2540', fontWeight: '700', fontSize: 13 }}>أضف الناجحين والراسبين من مركز النتائج إلى جدول الانضباط (أبطأ)</Text>
              </TouchableOpacity>
            )}
            {(cat[tab] || []).map((c, i) => (
              <Section key={c.key} n={i + 1} tkey={c.key} title={c.title} endpoint={ENDPOINT[tab]} brand={brand} drill={tab === 'students'}
                params={tab === 'students' ? { faculty_id: fac, results: withRes && c.key === 's_discipline' } : {}} />
            ))}
          </>
        )}
      </ScrollView>
    </SafeAreaView>
  );
}
