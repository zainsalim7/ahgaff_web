import React, { useEffect, useState } from 'react';
import { View, Text, TouchableOpacity, ActivityIndicator } from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import api from '../../services/api';
import { FindingRow, Finding } from './RcLevelCheck';

type Res = { verdict: string; findings: Finding[]; summary: Record<string, number>; report: string; note: string; student: any;
  courses: { name: string; registered: boolean; counted: boolean; result: string; note: string }[] };

/** 🔬 تشخيص حالة طالب: لماذا نتيجته هكذا؟ السبب والحل، وتقرير يُنسخ للمبرمج — قراءة فقط */
export const RcStudentExplain = ({ studentId, semesterId }: { studentId: string; semesterId: string }) => {
  const [d, setD] = useState<Res | null>(null); const [err, setErr] = useState(''); const [copied, setCopied] = useState(false);
  useEffect(() => {
    setD(null); setErr('');
    api.get('/rc/student-explain', { params: { student_db_id: studentId, semester_id: semesterId } }).then((r) => setD(r.data)).catch((e) => setErr(e?.response?.data?.detail || 'تعذر التشخيص'));
  }, [studentId, semesterId]);
  const copy = async () => { try { await navigator.clipboard.writeText(d!.report); setCopied(true); setTimeout(() => setCopied(false), 2500); } catch { window.prompt('انسخ التقرير:', d!.report); } };
  if (err) return <Text style={{ color: '#b91c1c', textAlign: 'right', marginBottom: 8 }} testID="rc-explain-error">{err}</Text>;
  if (!d) return <View style={{ flexDirection: 'row-reverse', gap: 8, alignItems: 'center', marginBottom: 8 }}><ActivityIndicator color="#6d28d9" /><Text style={{ color: '#64748b', fontSize: 12.5 }}>جارٍ تشخيص حالة الطالب…</Text></View>;
  const odd = d.courses.filter((c) => !c.registered || !c.counted);
  return (
    <View style={{ borderWidth: 1, borderColor: '#ddd6fe', backgroundColor: '#faf5ff', borderRadius: 12, padding: 10, marginBottom: 10 }} testID="rc-explain">
      <View style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 8, flexWrap: 'wrap', marginBottom: 6 }}>
        <Ionicons name="medkit-outline" size={18} color="#6d28d9" />
        <Text style={{ flex: 1, textAlign: 'right', fontWeight: '800', color: '#1a2540', fontSize: 13.5 }} testID="rc-explain-verdict">التشخيص — {d.verdict}</Text>
        <TouchableOpacity onPress={copy} style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 6, backgroundColor: '#1a2540', borderRadius: 999, paddingVertical: 6, paddingHorizontal: 12 }} testID="rc-explain-copy">
          <Ionicons name={copied ? 'checkmark' : 'copy-outline'} size={14} color="#fff" /><Text style={{ color: '#fff', fontWeight: '800', fontSize: 12 }}>{copied ? 'نُسخ التقرير' : 'نسخ تقرير للمبرمج'}</Text>
        </TouchableOpacity>
      </View>
      <Text style={{ textAlign: 'right', color: '#475569', fontSize: 12, marginBottom: 6 }} testID="rc-explain-summary">
        {d.student.department} · المستوى {d.student.level} — أخطاء: {d.summary.high} · للمراجعة: {d.summary.medium} · للعلم: {d.summary.info}
      </Text>
      {!d.findings.length && <Text style={{ textAlign: 'right', color: '#0f766e', fontWeight: '800', marginBottom: 6 }} testID="rc-explain-clean">لم يجد التشخيص ملاحظات على هذا الطالب.</Text>}
      {d.findings.map((f) => <FindingRow key={f.code} f={f} />)}
      {odd.length > 0 && (
        <View style={{ marginTop: 2, marginBottom: 6 }} testID="rc-explain-courses">
          <Text style={{ textAlign: 'right', fontWeight: '800', color: '#334155', fontSize: 12.5, marginBottom: 2 }}>مقررات المستوى التي ليست له كمقرر عادي:</Text>
          {odd.map((c) => <Text key={c.name} style={{ textAlign: 'right', color: '#475569', fontSize: 12 }}>• {c.name}: {c.note || '—'}{c.result ? ` · ${c.result}` : ''} · {c.counted ? 'محتسب' : 'غير محتسب'}</Text>)}
        </View>
      )}
      <Text style={{ textAlign: 'right', color: '#94a3b8', fontSize: 11.5 }}>{d.note}</Text>
    </View>
  );
};
