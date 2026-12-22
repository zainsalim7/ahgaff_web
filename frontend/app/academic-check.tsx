import React, { useEffect, useState } from 'react';
import { View, Text, ScrollView, TouchableOpacity, ActivityIndicator, TextInput } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { Ionicons } from '@expo/vector-icons';
import { useLocalSearchParams } from 'expo-router';
import api, { facultiesAPI, departmentsAPI } from '../src/services/api';
import { PickerField, ChipRow, Opt } from '../src/components/results/resultsUi';
import { FindingRow, Finding } from '../src/components/rc/RcLevelCheck';

type Area = { area: string; title: string; summary: Record<string, number>; findings: Finding[] };
type Res = { semester: string; scope: string; counts: { courses: number; slots: number }; areas: Area[]; note: string };
type Act = { action: string; auto: string[]; todo: string[] };
const AREAS: Opt[] = [{ id: 'schedule', name: 'الجدول الأسبوعي' }, { id: 'lectures', name: 'المحاضرات واليومي' }, { id: 'workload', name: 'نصاب المدرسين' },
  { id: 'students', name: 'الطلاب والتسجيل' }, { id: 'structure', name: 'الشعب والمجموعات والمشترك' }];
const KINDS: Opt[] = [{ id: 'course', name: 'مقرر' }, { id: 'teacher', name: 'مدرس' }, { id: 'student', name: 'طالب' }];
const LINK: Record<string, string> = { slots: 'خانات الجدول', future_lectures: 'محاضرات قادمة', done_lectures: 'محاضرات منفَّذة', students: 'طلاب مسجّلون', attendance: 'سجلات حضور',
  marks: 'درجات مرصودة', loads: 'سجلات عبء', groups: 'مجموعات', shared_links: 'روابط مشاركة', courses: 'مقررات', missed_lectures: 'محاضرات فائتة' };
const card = { backgroundColor: '#fff', borderRadius: 14, padding: 16, marginBottom: 14, borderWidth: 1, borderColor: '#e2e8f0' } as const;
const h = { textAlign: 'right', fontWeight: '800', color: '#1a2540', fontSize: 15, marginBottom: 8 } as const;

const Impact = () => {
  const [kind, setKind] = useState('course'); const [q, setQ] = useState(''); const [d, setD] = useState<any>(null); const [busy, setBusy] = useState(false); const [err, setErr] = useState('');
  const run = (id?: string) => {
    const v = (id || q).trim(); if (!v) return;
    setBusy(true); setErr('');
    api.get('/diagnose/impact', { params: { kind, id: v } }).then((r) => setD(r.data)).catch((e) => { setD(null); setErr(e?.response?.data?.detail || 'تعذر الاستعلام'); }).finally(() => setBusy(false));
  };
  const ent = d && (d.course || d.teacher || d.student);
  return (
    <View style={card} testID="ac-impact-card">
      <Text style={h}>أثر التغيير قبل تنفيذه</Text>
      <Text style={{ textAlign: 'right', color: '#64748b', fontSize: 12.5, marginBottom: 8 }}>اختر مقرراً أو مدرساً أو طالباً لترى ما يرتبط به، وما يحدّثه النظام تلقائياً عند تعديله، وما يبقى عليك إكماله.</Text>
      <ChipRow label="" options={KINDS} value={kind} onChange={(v) => { setKind(v); setD(null); }} testPrefix="ac-impact-kind" />
      <View style={{ flexDirection: 'row-reverse', gap: 8, alignItems: 'center' }}>
        <TextInput value={q} onChangeText={setQ} onSubmitEditing={() => run()} placeholder="الاسم أو الرقم/الرمز" placeholderTextColor="#94a3b8" testID="ac-impact-input"
          style={{ flex: 1, borderWidth: 1, borderColor: '#cbd5e1', borderRadius: 10, padding: 10, textAlign: 'right', backgroundColor: '#fff' }} />
        <TouchableOpacity onPress={() => run()} style={{ backgroundColor: '#1a2540', borderRadius: 999, paddingVertical: 10, paddingHorizontal: 18 }} testID="ac-impact-run-btn">
          {busy ? <ActivityIndicator color="#fff" size="small" /> : <Text style={{ color: '#fff', fontWeight: '800' }}>اعرض الأثر</Text>}
        </TouchableOpacity>
      </View>
      {!!err && <Text style={{ color: '#b91c1c', textAlign: 'right', marginTop: 8 }} testID="ac-impact-error">{err}</Text>}
      {d?.matches && (
        <View style={{ marginTop: 10 }} testID="ac-impact-matches">
          <Text style={{ textAlign: 'right', color: '#b45309', fontSize: 12.5 }}>{d.note}</Text>
          {d.matches.map((m: any) => (
            <TouchableOpacity key={m.id} onPress={() => run(m.id)} style={{ padding: 8 }} testID={`ac-impact-match-${m.id}`}>
              <Text style={{ textAlign: 'right', color: '#1565c0', fontWeight: '700' }}>{m.name}{m.level ? ` — م${m.level}` : ''}{m.section ? ` شعبة ${m.section}` : ''}{m.reg_no ? ` (${m.reg_no})` : ''}</Text>
            </TouchableOpacity>
          ))}
        </View>
      )}
      {ent && (
        <View style={{ marginTop: 12 }} testID="ac-impact-result">
          <Text style={{ textAlign: 'right', fontWeight: '800', color: '#1a2540' }}>{ent.name}{ent.section ? ` — شعبة ${ent.section}` : ''}{ent.status ? ` — ${ent.status}` : ''}</Text>
          <Text style={{ textAlign: 'right', color: '#475569', fontSize: 12.5, marginVertical: 6 }}>
            المرتبط به: {Object.entries(d.linked).filter(([, v]) => v).map(([k, v]) => `${LINK[k] || k} ${v}`).join(' · ') || 'لا شيء'}
          </Text>
          {(d.actions as Act[]).map((a) => (
            <View key={a.action} style={{ borderTopWidth: 1, borderTopColor: '#e2e8f0', paddingVertical: 8 }}>
              <Text style={{ textAlign: 'right', fontWeight: '800', color: '#1a2540', fontSize: 13.5 }}>{a.action}</Text>
              {a.auto.map((x, i) => <Text key={`a${i}`} style={{ textAlign: 'right', color: '#0f766e', fontSize: 12.5, lineHeight: 20 }}>✓ تلقائياً: {x}</Text>)}
              {a.todo.map((x, i) => <Text key={`t${i}`} style={{ textAlign: 'right', color: '#b45309', fontSize: 12.5, lineHeight: 20 }}>• عليك: {x}</Text>)}
            </View>
          ))}
        </View>
      )}
    </View>
  );
};

export default function AcademicCheck() {
  const qp = useLocalSearchParams<{ faculty_id?: string; department_id?: string; area?: string }>();
  const [facs, setFacs] = useState<Opt[]>([]); const [deps, setDeps] = useState<any[]>([]);
  const [fac, setFac] = useState(String(qp.faculty_id || '')); const [dep, setDep] = useState(String(qp.department_id || '')); const [area, setArea] = useState(String(qp.area || ''));
  const [d, setD] = useState<Res | null>(null); const [busy, setBusy] = useState(false); const [err, setErr] = useState('');
  useEffect(() => {
    facultiesAPI.getAll().then((r) => setFacs((r.data || []).map((x: any) => ({ id: x.id || x._id, name: x.name })))).catch(() => {});
    departmentsAPI.getAll().then((r) => setDeps(r.data || [])).catch(() => {});
  }, []);
  const depOpts: Opt[] = deps.filter((x) => !fac || x.faculty_id === fac).map((x) => ({ id: x.id || x._id, name: x.name }));
  const run = () => {
    setBusy(true); setErr('');
    api.get('/diagnose/academic', { params: { area: area || 'all', faculty_id: fac, department_id: dep } }).then((r) => setD(r.data))
      .catch((e) => { setD(null); setErr(e?.response?.data?.detail || 'تعذر الفحص'); }).finally(() => setBusy(false));
  };
  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: '#f4f6fb' }} edges={['bottom']}>
      <ScrollView style={{ flex: 1 }} contentContainerStyle={{ padding: 20, paddingBottom: 60, maxWidth: 1100, width: '100%', alignSelf: 'center' }}>
        <View style={card}>
          <Text style={h}>الفحص الأكاديمي</Text>
          <Text style={{ textAlign: 'right', color: '#64748b', fontSize: 12.5, marginBottom: 10 }}>
            يفحص بيانات الفصل الحالي بقواعد ثابتة ويعرض كل مشكلة مع سببها والإجراء المقترح. قراءة فقط — لا يعدّل شيئاً.
          </Text>
          <View style={{ flexDirection: 'row-reverse', gap: 10, flexWrap: 'wrap' }}>
            <PickerField label="الكلية" options={facs} value={fac} onChange={(v) => { setFac(v); setDep(''); }} testID="ac-faculty" allLabel="كل الكليات" maxWidth={280} />
            <PickerField label="القسم" options={depOpts} value={dep} onChange={setDep} testID="ac-department" allLabel="كل الأقسام" maxWidth={280} />
          </View>
          <ChipRow label="المجال" options={AREAS} value={area} onChange={setArea} testPrefix="ac-area" allLabel="الكل" />
          <TouchableOpacity onPress={run} disabled={busy} style={{ alignSelf: 'flex-end', backgroundColor: '#6d28d9', borderRadius: 999, paddingVertical: 11, paddingHorizontal: 26, flexDirection: 'row-reverse', gap: 8, alignItems: 'center' }} testID="ac-run-btn">
            {busy ? <ActivityIndicator color="#fff" size="small" /> : <Ionicons name="medkit-outline" size={17} color="#fff" />}
            <Text style={{ color: '#fff', fontWeight: '800' }}>افحص</Text>
          </TouchableOpacity>
          {!!err && <Text style={{ color: '#b91c1c', textAlign: 'right', marginTop: 8 }} testID="ac-error">{err}</Text>}
        </View>
        {d && (
          <View testID="ac-result">
            <Text style={{ textAlign: 'right', color: '#334155', fontSize: 12.5, marginBottom: 10 }} testID="ac-result-head">
              {d.semester} · {d.counts.courses} مقرر نشط · {d.counts.slots} خانة في الجدول{d.scope ? ` · ${d.scope}` : ''}
            </Text>
            {d.areas.map((a) => (
              <View key={a.area} style={card} testID={`ac-area-card-${a.area}`}>
                <Text style={h}>{a.title} — <Text style={{ color: '#b91c1c' }}>أخطاء {a.summary.high}</Text> · <Text style={{ color: '#b45309' }}>للمراجعة {a.summary.medium}</Text> · <Text style={{ color: '#475569' }}>للعلم {a.summary.info}</Text></Text>
                {!a.findings.length && <Text style={{ textAlign: 'right', color: '#0f766e', fontWeight: '700' }}>لم يجد الفحص ملاحظات.</Text>}
                {a.findings.map((f) => <FindingRow key={f.code} f={f} />)}
              </View>
            ))}
            <Text style={{ textAlign: 'right', color: '#94a3b8', fontSize: 11.5, marginBottom: 14 }}>{d.note}</Text>
          </View>
        )}
        <Impact />
      </ScrollView>
    </SafeAreaView>
  );
}
