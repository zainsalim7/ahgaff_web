import React, { useCallback, useEffect, useState } from 'react';
import { View, Text, ScrollView, TouchableOpacity, ActivityIndicator, TextInput } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { Ionicons } from '@expo/vector-icons';
import api, { facultiesAPI } from '../src/services/api';
import { PickerField, Opt, downloadBlob } from '../src/components/results/resultsUi';
import { StatTable, Tbl } from '../src/components/stats/StatTable';
import { StaffData } from '../src/components/stats/StaffData';
import { Trends } from '../src/components/stats/Trends';

type Comp = { total: number; missing: Record<string, number> };
const TABS = [['students', 'الطلبة', 'people'], ['staff', 'الهيئة التدريسية والكادر', 'school'], ['ministry', 'نماذج الوزارة', 'document-text'], ['trend', 'اللقطات والمقارنة', 'trending-up'], ['data', 'بيانات الكادر', 'create']] as const;
const card = { backgroundColor: '#fff', borderRadius: 14, padding: 16, marginBottom: 14, borderWidth: 1, borderColor: '#e2e8f0' } as const;

export default function StatsCenter() {
  const [tab, setTab] = useState<'students' | 'staff' | 'ministry' | 'trend' | 'data'>('students');
  const [facs, setFacs] = useState<Opt[]>([]); const [fac, setFac] = useState(''); const [withRes, setWithRes] = useState(false);
  const [d, setD] = useState<{ tables: Tbl[]; completeness: Comp } | null>(null); const [err, setErr] = useState('');
  const [names, setNames] = useState<{ title: string; rows: any[] } | null>(null); const [q, setQ] = useState('');
  useEffect(() => { facultiesAPI.getAll().then((r) => setFacs((r.data || []).map((x: any) => ({ id: x.id || x._id, name: x.name })))).catch(() => {}); }, []);
  const load = useCallback(() => {
    if (tab === 'data' || tab === 'trend') return;
    setD(null); setErr(''); setNames(null);
    api.get(tab === 'students' ? '/stats-center/students' : tab === 'ministry' ? '/stats-center/ministry' : '/stats-center/staff', { params: tab === 'students' ? { faculty_id: fac, results: withRes } : {} })
      .then((r) => setD(r.data)).catch((e) => setErr(e?.response?.data?.detail || 'تعذر تحميل الإحصاءات'));
  }, [tab, fac, withRes]);
  useEffect(() => { load(); }, [load]);
  const excel = (t: Tbl) => api.get('/stats-center/export', { params: { key: t.key, faculty_id: fac, results: withRes }, responseType: 'blob' }).then((r) => downloadBlob(r.data, `${t.title}.xlsx`)).catch(() => setErr('تعذر التصدير'));
  const drill = (t: Tbl, f: any, label: string) => api.get('/stats-center/students/names', { params: f }).then((r) => { setQ(''); setNames({ title: `${t.title} — ${label}`, rows: r.data }); }).catch(() => setErr('تعذر عرض الأسماء'));
  const miss = d?.completeness ? Object.entries(d.completeness.missing).filter(([, n]) => n > 0) : [];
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
        {tab === 'data' ? <StaffData /> : tab === 'trend' ? <Trends /> : (
          <>
            {tab === 'students' && (
              <View style={[card, { flexDirection: 'row-reverse', gap: 12, flexWrap: 'wrap', alignItems: 'flex-end' }]}>
                <PickerField label="الكلية" options={facs} value={fac} onChange={setFac} testID="stc-faculty" allLabel="كل الكليات" maxWidth={300} />
                <TouchableOpacity onPress={() => setWithRes(!withRes)} testID="stc-results-toggle" style={{ flexDirection: 'row-reverse', gap: 6, alignItems: 'center', paddingVertical: 9 }}>
                  <Ionicons name={withRes ? 'checkbox' : 'square-outline'} size={20} color="#0f766e" /><Text style={{ color: '#1a2540', fontWeight: '700' }}>أضف الناجحين والراسبين من مركز النتائج (أبطأ)</Text>
                </TouchableOpacity>
              </View>
            )}
            {!!err && <Text style={{ color: '#b91c1c', textAlign: 'right', marginBottom: 10 }} testID="stc-error">{err}</Text>}
            {!d && !err && <ActivityIndicator style={{ marginVertical: 30 }} />}
            {tab === 'ministry' && d && (
              <View style={[card, { flexDirection: 'row-reverse', gap: 12, flexWrap: 'wrap', alignItems: 'center' }]}>
                <Text style={{ textAlign: 'right', color: '#475569', fontSize: 12.5, lineHeight: 20, flex: 1, minWidth: 260 }}>جداول من نموذج التقرير السنوي للوزارة (الفصل الثالث: أعضاء هيئة التدريس، وجدول انضباط الطلبة، والكادر الإداري) بأعمدتها. نزّلها ملف Word وانسخها إلى التقرير.</Text>
                <TouchableOpacity onPress={() => api.get('/stats-center/ministry/docx', { responseType: 'blob' }).then((r) => downloadBlob(r.data, 'نماذج التقرير السنوي.docx')).catch(() => setErr('تعذر التنزيل'))} testID="stc-ministry-docx"
                  style={{ flexDirection: 'row-reverse', gap: 6, alignItems: 'center', backgroundColor: '#1565c0', borderRadius: 999, paddingVertical: 9, paddingHorizontal: 16 }}>
                  <Ionicons name="download-outline" size={15} color="#fff" /><Text style={{ color: '#fff', fontWeight: '800' }}>نزّل كل النماذج (Word)</Text>
                </TouchableOpacity>
              </View>
            )}
            {d && miss.length > 0 && (
              <View style={[card, { backgroundColor: '#fffbeb', borderColor: '#fde68a' }]} testID="stc-completeness">
                <Text style={{ textAlign: 'right', color: '#92400e', fontWeight: '800', marginBottom: 4 }}>اكتمال البيانات ({d.completeness.total} {tab === 'students' ? 'طالباً مقيداً' : 'أكاديمياً'})</Text>
                <Text style={{ textAlign: 'right', color: '#92400e', fontSize: 12.5, lineHeight: 20 }}>غير مسجَّل: {miss.map(([k, n]) => `${k} ${n}`).join(' · ')}. الأرقام المبنية على هذه الحقول ناقصة بقدر ذلك.</Text>
              </View>
            )}
            {names && (
              <View style={card} testID="stc-names">
                <View style={{ flexDirection: 'row-reverse', justifyContent: 'space-between', alignItems: 'center', gap: 10, marginBottom: 8 }}>
                  <Text style={{ textAlign: 'right', fontWeight: '800', color: '#1a2540', flex: 1 }}>{names.title} ({names.rows.length})</Text>
                  <TextInput value={q} onChangeText={setQ} placeholder="بحث بالاسم أو رقم القيد" testID="stc-names-search" style={{ borderWidth: 1, borderColor: '#dbe2ea', borderRadius: 8, padding: 7, minWidth: 200, textAlign: 'right' }} />
                  <TouchableOpacity onPress={() => setNames(null)} testID="stc-names-close"><Ionicons name="close-circle" size={24} color="#64748b" /></TouchableOpacity>
                </View>
                <View style={{ maxHeight: 320 }}><ScrollView nestedScrollEnabled>
                  {names.rows.filter((r) => !q || `${r.name} ${r.reg_no}`.includes(q)).map((r, i) => (
                    <Text key={r.reg_no + i} style={{ textAlign: 'right', color: '#334155', fontSize: 13, paddingVertical: 5, borderTopWidth: 1, borderTopColor: '#eef2f7' }} testID={`stc-name-${i}`}>
                      {i + 1}. {r.name} — {r.reg_no} — م{r.level} — {r.status}{r.nationality ? ` — ${r.nationality}` : ''}</Text>
                  ))}
                </ScrollView></View>
              </View>
            )}
            {d?.tables.map((t) => <StatTable key={t.key} t={t} onExcel={() => excel(t)} onCell={tab === 'students' ? (f, label) => drill(t, f, label) : undefined} />)}
          </>
        )}
      </ScrollView>
    </SafeAreaView>
  );
}
