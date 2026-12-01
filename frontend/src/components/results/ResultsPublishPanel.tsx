import React, { useCallback, useEffect, useState } from 'react';
import { View, Text, TouchableOpacity, ActivityIndicator, Platform, Alert } from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import api from '../../services/api';
import { PickerField, Opt, rs } from './resultsUi';
import { ResultsHistory } from './ResultsHistory';

const confirmBox = async (msg: string) => Platform.OS === 'web' ? window.confirm(msg)
  : new Promise<boolean>((r) => Alert.alert('تأكيد', msg, [{ text: 'إلغاء', onPress: () => r(false) }, { text: 'نعم', onPress: () => r(true) }]));

/** 📢 النشر للطلاب: اختر الكلية/القسم/المستوى ← يُنشر كل جديد معتمد غير منشور، والمنشور سابقاً لا يتغير */
export const ResultsPublishPanel = ({ canManage, faculties, departments }: { canManage: boolean; faculties: Opt[]; departments: (Opt & { faculty_id?: string })[] }) => {
  const [s, setS] = useState({ faculty_id: '', department_id: '', level: '' });
  const [items, setItems] = useState<any[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [showLog, setShowLog] = useState(!canManage);
  const load = useCallback(async () => {
    if (!canManage) return;
    setItems(null);
    try { setItems((await api.get('/results/publish-scope', { params: s })).data.items); } catch (e: any) { setItems([]); setMsg({ ok: false, text: e?.response?.data?.detail || 'تعذر الجلب' }); }
  }, [s, canManage]);
  useEffect(() => { load(); }, [load]);
  const deps = departments.filter((d) => !s.faculty_id || d.faculty_id === s.faculty_id);
  const levels = [1, 2, 3, 4, 5, 6, 7].map((x) => ({ id: String(x), name: `المستوى ${x}` }));
  const [logKey, setLogKey] = useState(0);
  const scopeName = deps.find((d) => d.id === s.department_id)?.name || faculties.find((x) => x.id === s.faculty_id)?.name || 'كل نطاقك';
  const publish = async () => {
    if (!(await confirmBox(`نشر ${items?.length} تحديث للطلاب: ${scopeName}${s.level ? ` · المستوى ${s.level}` : ''}؟`))) return;
    setBusy(true); setMsg(null);
    try { const r = await api.post('/results/publish-scope', s); setMsg({ ok: true, text: r.data.message }); load(); setLogKey((k) => k + 1); }
    catch (e: any) { setMsg({ ok: false, text: e?.response?.data?.detail || 'فشل النشر' }); } finally { setBusy(false); }
  };
  return (
    <View testID="results-publish-panel">
      {canManage && (
        <>
          <View style={[rs.card, { backgroundColor: '#f5f3ff', borderColor: '#ddd6fe' }]}>
            <Text style={rs.hint}>بعد الحفظ والاعتماد في مركز النتائج أو الرفع من Excel تبقى النتائج الجديدة مخفية. اختر النطاق ثم «نشر» — يُنشر كل جديد أو مُحدَّث في النطاق دفعة واحدة، وما نُشر سابقاً ولم يتغير يبقى كما هو.</Text>
          </View>
          <View style={rs.card}>
            <View style={{ flexDirection: 'row-reverse', flexWrap: 'wrap', gap: 12, alignItems: 'flex-end' }}>
              {faculties.length > 1 && <PickerField label="الكلية" options={faculties} value={s.faculty_id} onChange={(v) => setS({ faculty_id: v, department_id: '', level: '' })} testID="pub-faculty" allLabel="الكل" />}
              <PickerField label="القسم" options={deps} value={s.department_id} onChange={(v) => setS({ ...s, department_id: v, level: '' })} testID="pub-department" allLabel="الكل" />
              <PickerField label="المستوى" options={levels} value={s.level} onChange={(v) => setS({ ...s, level: v })} testID="pub-level" allLabel="الكل" maxWidth={160} />
              <TouchableOpacity style={[rs.btn, { backgroundColor: '#6d28d9', flexDirection: 'row-reverse', gap: 6, opacity: busy || !items?.length ? 0.5 : 1 }]}
                disabled={busy || !items?.length} onPress={publish} testID="pub-submit-btn">
                {busy ? <ActivityIndicator color="#fff" /> : <><Ionicons name="megaphone-outline" size={16} color="#fff" /><Text style={rs.btnTxt}>{items?.length ? `نشر ${items.length} تحديث للطلاب` : 'لا جديد للنشر'}</Text></>}
              </TouchableOpacity>
            </View>
          </View>
          {msg && <View style={[rs.card, { backgroundColor: msg.ok ? '#e8f5e9' : '#ffebee' }]} testID="pub-msg"><Text style={{ color: msg.ok ? '#2e7d32' : '#c62828', textAlign: 'right' }}>{msg.text}</Text></View>}
          <Text style={[rs.title, { marginVertical: 8 }]}>بانتظار النشر في هذا النطاق</Text>
          {!items ? <ActivityIndicator /> : !items.length ? <Text style={{ color: '#94a3b8', textAlign: 'right', marginBottom: 8 }} testID="pub-none">لا توجد تحديثات جديدة — المنشور للطلاب كما هو</Text>
            : items.map((b) => (
              <View key={b.id} style={rs.card} testID={`pub-item-${b.id}`}>
                <Text style={rs.title}>{b.scope_name} · المستوى {b.level} · {b.semester === 1 ? 'الفصل الأول' : 'الفصل الثاني'}{b.academic_year ? ` · ${b.academic_year}` : ''}</Text>
                <Text style={{ color: '#475569', textAlign: 'right', fontSize: 12.5 }}>{b.file_name} · جديد {b.counts?.new ?? 0} · مُحدَّث {b.counts?.changed ?? 0}</Text>
                <Text style={{ color: '#94a3b8', textAlign: 'right', fontSize: 11.5 }}>{b.created_by_name} · {new Date(b.created_at).toLocaleString('ar-EG')}</Text>
              </View>
            ))}
        </>
      )}
      <TouchableOpacity onPress={() => setShowLog(!showLog)} style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 6, marginVertical: 10 }} testID="pub-log-toggle">
        <Ionicons name={showLog ? 'chevron-down' : 'chevron-back'} size={16} color="#475569" />
        <Text style={[rs.title, { color: '#475569' }]}>سجل العمليات (إخفاء · إظهار · تراجع)</Text>
      </TouchableOpacity>
      {showLog && <ResultsHistory key={logKey} canManage={canManage} />}
    </View>
  );
};
