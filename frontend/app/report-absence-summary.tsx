import { goBack } from '../src/utils/navigation';
import React, { useEffect, useRef, useState } from 'react';
import { router, useLocalSearchParams } from 'expo-router';
import { RcAbsenceBar } from '../src/components/rc/RcWorkflow';
import { View, Text, ScrollView, TouchableOpacity, ActivityIndicator, TextInput } from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import { SafeAreaView } from 'react-native-safe-area-context';
import { Picker } from '@react-native-picker/picker';
import api, { departmentsAPI, facultiesAPI } from '../src/services/api';
import { useAuth } from '../src/contexts/AuthContext';
import { facultyMeta, Fac } from '../src/components/results/resultsUi';
import { ReportHero, ReportFilters, ReportEmpty, ReportKpis, downloadReport, reportPage } from '../src/components/reports/ReportShell';
import { AbsenceSummaryTable, SummaryData } from '../src/components/reports/AbsenceSummaryTable';

const Pick = ({ label, value, onChange, items, all, width, enabled = true, testID }: {
  label: string; value: string; onChange: (v: string) => void; items: { id: string; name: string }[]; all: string; width?: number; enabled?: boolean; testID: string;
}) => (
  <View style={width ? { width } : { flex: 1, minWidth: 160 }}>
    <Text style={reportPage.label}>{label}</Text>
    <View style={[reportPage.pickerBox, !enabled && { opacity: 0.6 }]}>
      <Picker selectedValue={value} onValueChange={onChange} style={reportPage.picker} enabled={enabled} testID={testID}>
        <Picker.Item label={all} value="" />
        {items.map((x) => <Picker.Item key={x.id} label={x.name} value={x.id} />)}
      </Picker>
    </View>
  </View>
);

const OUT_AR: Record<string, string> = { first: 'دور أول', takmili: 'دور ثانٍ', repeat: 'إعادة', dismiss: 'فصل' };

export default function AbsenceSummaryReport() {
  const { hasPermission } = useAuth();
  const qp = useLocalSearchParams<{ faculty?: string; department_id?: string; level?: string; semester_id?: string }>();
  const fromRc = !!(qp.department_id && qp.level && qp.semester_id);
  const autoRan = useRef(false);
  const [faculties, setFaculties] = useState<any[]>([]);
  const [departments, setDepartments] = useState<any[]>([]);
  const [semesters, setSemesters] = useState<any[]>([]);
  const [f, setF] = useState({ faculty: String(qp.faculty || ''), department_id: String(qp.department_id || ''), level: String(qp.level || ''), section: '', semester_id: String(qp.semester_id || '') });
  const [data, setData] = useState<SummaryData | null>(null);
  const [running, setRunning] = useState(false);
  const [exporting, setExporting] = useState<'' | 'pdf' | 'excel'>('');
  const [err, setErr] = useState('');
  const [outcome, setOutcome] = useState('');
  const [q, setQ] = useState('');

  useEffect(() => {
    departmentsAPI.getAll().then((r) => setDepartments(r.data || [])).catch(() => {});
    facultiesAPI.getAll().then((r) => setFaculties(r.data || [])).catch(() => {});
    api.get('/semesters').then((r) => {
      const list = (r.data?.items || r.data || []) as any[];
      setSemesters(list);
      const act = list.find((s) => s.is_active || s.status === 'active');
      if (act && !qp.semester_id) setF((x) => ({ ...x, semester_id: act.id }));
    }).catch(() => {});
  }, []);

  const meta = facultyMeta(faculties as Fac[], f.faculty || departments.find((d) => d.id === f.department_id)?.faculty_id || '');
  useEffect(() => { const fid = departments.find((d) => d.id === f.department_id)?.faculty_id; if (!f.faculty && fid) setF((x) => ({ ...x, faculty: fid })); }, [departments]);
  const ready = !!f.department_id && !!f.level;
  const [guests, setGuests] = useState(false);
  const params = (g = guests) => ({ department_id: f.department_id, level: Number(f.level), ...(f.section ? { section: f.section } : {}), ...(f.semester_id ? { semester_id: f.semester_id } : {}), ...(g ? { guests: true } : {}) });
  const toggleGuests = async (g: boolean) => {
    setGuests(g); if (!data) return;
    setRunning(true);
    try { setData((await api.get('/reports/absence-summary', { params: params(g) })).data); } catch (e: any) { setErr(e?.response?.data?.detail || 'فشل تنفيذ التقرير'); } finally { setRunning(false); }
  };
  const run = async () => {
    if (!ready) { setErr('اختر القسم والمستوى'); return; }
    setRunning(true); setErr('');
    try { setData((await api.get('/reports/absence-summary', { params: params() })).data); setOutcome(''); }
    catch (e: any) { setErr(e?.response?.data?.detail || 'فشل تنفيذ التقرير'); }
    finally { setRunning(false); }
  };
  const [briefing, setBriefing] = useState('');
  useEffect(() => { if (fromRc && !autoRan.current) { autoRan.current = true; run(); } }, []);
  const exp = async (fmt: 'pdf' | 'excel', view: 'sheet' | 'summary' = 'sheet') => {
    view === 'sheet' ? setExporting(fmt) : setBriefing(fmt);
    await downloadReport('/reports/absence-summary', { ...params(), fmt: fmt === 'pdf' ? 'pdf' : 'xlsx', view, ...(outcome ? { outcome } : {}), ...(q.trim() ? { q: q.trim() } : {}) },
      [view === 'summary' ? 'ملخص المحصلة' : 'المحصلة النهائية للغياب', `م${f.level}`, f.section, OUT_AR[outcome] || ''], fmt === 'pdf' ? 'pdf' : 'xlsx');
    setExporting(''); setBriefing('');
  };
  const c = data?.counts, cc = data?.cell_counts;
  const qt = q.trim().split(/\s+/).join(' ');
  const shown = !data ? [] : data.rows.filter((r) => (!outcome || (outcome === 'first' ? r.all_first : r.outcomes.includes(outcome))) && (!qt || (r.name || '').split(/\s+/).join(' ').includes(qt) || String((r as any).reg_no || '').startsWith(qt)));
  const kpi = (key: string, label: string, color: string, icon: any, sub: string) => ({
    label, value: (c as any)?.[key] ?? 0, color, icon, sub, active: outcome === key, testID: `as-kpi-${key}`, onPress: () => setOutcome(outcome === key ? '' : key),
  });
  const canExp = hasPermission('export_reports');

  return (
    <SafeAreaView style={reportPage.container} edges={['bottom']}>
      <ScrollView contentContainerStyle={reportPage.content}>
        <ReportHero title="المحصلة النهائية للغياب" subtitle="كشف الغياب الرسمي لمستوى وشعبة: دور أول · دور ثانٍ · إعادة · فصل — بحدود إعدادات الكلية"
          onBack={() => goBack()} canExport={!!data?.rows.length && hasPermission('export_reports')} onPdf={() => exp('pdf')} onExcel={() => exp('excel')}
          exporting={exporting} testID="absence-summary-hero" />
        <ReportFilters onRun={run} running={running} hasRun={!!data}>
          <Pick label="الكلية" value={f.faculty} onChange={(v) => setF({ ...f, faculty: v, department_id: '', level: '', section: '' })} items={faculties} all="اختر الكلية" testID="as-faculty" />
          <Pick label="القسم" value={f.department_id} onChange={(v) => setF({ ...f, department_id: v })} enabled={!!f.faculty}
            items={departments.filter((d) => d.faculty_id === f.faculty)} all={f.faculty ? 'اختر القسم' : 'اختر الكلية أولاً'} testID="as-department" />
          <Pick label="المستوى" value={f.level} onChange={(v) => setF({ ...f, level: v })} items={meta.levels} all="اختر" width={120} testID="as-level" />
          <Pick label="الشعبة" value={f.section} onChange={(v) => setF({ ...f, section: v })} items={meta.sections} all={meta.sections.length ? 'الكل' : 'لا توجد شعب'} enabled={meta.sections.length > 0} width={120} testID="as-section" />
          <Pick label="الفصل الدراسي" value={f.semester_id} onChange={(v) => setF({ ...f, semester_id: v })} items={semesters.map((s) => ({ id: s.id, name: `${s.name || ''} ${s.academic_year || ''}`.trim() }))} all="كل الفصول" testID="as-semester" />
        </ReportFilters>
        {!!err && <Text style={{ color: '#c62828', textAlign: 'right', marginBottom: 8 }} testID="as-error">{err}</Text>}
        {data && !!f.semester_id && !!f.department_id && !!f.level && <RcAbsenceBar key={`${f.department_id}-${f.level}-${f.semester_id}`} departmentId={f.department_id} level={f.level} semesterId={f.semester_id}
          onBack={fromRc ? () => router.canGoBack() ? router.back() : router.push({ pathname: '/results-center', params: { department_id: f.department_id, level: f.level, semester_id: f.semester_id } } as any) : undefined} />}
        {data && c && (
          <>
            <ReportKpis testID="as-kpis" items={[
              { label: 'الطلاب', value: data.students, color: '#1a2540', icon: 'people', sub: guests && data.guests_total ? `${data.home_students ?? 0} من القسم + ${data.students - (data.home_students ?? 0)} ضيف` : 'من القسم والمستوى', active: !outcome && false, onPress: () => setOutcome(''), testID: 'as-kpi-all' },
              kpi('first', 'دور أول', '#2e7d32', 'checkmark-circle', 'في كل مقرراته'),
              kpi('takmili', 'دور ثانٍ', '#ef6c00', 'alert-circle', `في ${cc?.takmili ?? 0} مقرر`),
              kpi('repeat', 'إعادة', '#c62828', 'refresh-circle', `في ${cc?.repeat ?? 0} مقرر`),
              kpi('dismiss', 'فصل', '#6b0f0f', 'close-circle', `في ${cc?.dismiss ?? 0} مقرر`),
            ]} />
            <Text style={{ fontSize: 11.5, color: '#64748b', textAlign: 'right', marginBottom: 6 }} testID="as-kpi-hint">
              الأرقام = عدد الطلاب: «دور أول» من كانت كل مقرراته دور أول، والبقية من لديه هذه النتيجة في مقرر واحد على الأقل (لذلك قد يُعدّ الطالب في أكثر من مربع). اضغط مربعاً لعرض طلابه فقط وتصديرهم.
            </Text>
            {canExp && (
              <View style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 8, flexWrap: 'wrap', marginBottom: 8 }} testID="as-brief-bar">
                <Text style={{ fontSize: 12.5, fontWeight: '700', color: '#1a2540' }}>ملخص {outcome ? `«${OUT_AR[outcome]}» (${shown.length} طالب)` : `كل الطلاب (${shown.length})`}:</Text>
                {(['pdf', 'excel'] as const).map((fm) => (
                  <TouchableOpacity key={fm} onPress={() => exp(fm, 'summary')} disabled={!!briefing || !shown.length} testID={`as-brief-${fm}`}
                    style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 5, paddingHorizontal: 10, paddingVertical: 6, borderRadius: 8, backgroundColor: fm === 'pdf' ? '#b91c1c' : '#15803d', opacity: shown.length ? 1 : 0.5 }}>
                    {briefing === fm ? <ActivityIndicator size="small" color="#fff" /> : <Ionicons name={fm === 'pdf' ? 'document' : 'grid'} size={13} color="#fff" />}
                    <Text style={{ color: '#fff', fontSize: 12, fontWeight: '700' }}>ملخص {fm === 'pdf' ? 'PDF' : 'Excel'}</Text>
                  </TouchableOpacity>
                ))}
                <Text style={{ fontSize: 11.5, color: '#64748b' }}>· أزرار PDF وExcel في الأعلى تصدّر الكشف التفصيلي لنفس الطلاب</Text>
              </View>
            )}
          </>
        )}
        {data && (
          <View style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 8, borderWidth: 1, borderColor: '#e2e8f0', borderRadius: 10, paddingHorizontal: 10, backgroundColor: '#fff', marginBottom: 8, maxWidth: 420 }}>
            <Ionicons name="search" size={16} color="#8a95a8" />
            <TextInput value={q} onChangeText={setQ} placeholder="بحث باسم الطالب أو رقم قيده" placeholderTextColor="#94a3b8" style={{ flex: 1, paddingVertical: 8, textAlign: 'right', fontSize: 13.5, outlineStyle: 'none' } as any} testID="as-student-search" />
            {!!q && <TouchableOpacity onPress={() => setQ('')} testID="as-student-search-clear"><Ionicons name="close-circle" size={16} color="#94a3b8" /></TouchableOpacity>}
            {!!qt && <Text style={{ fontSize: 12, color: '#64748b' }} testID="as-student-search-count">{shown.length} طالب</Text>}
          </View>
        )}
        {data && (
          <View style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 8, marginBottom: 8 }} testID="as-guests-bar">
            <label style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 12.5, color: '#334155', cursor: 'pointer', fontWeight: 700, direction: 'rtl' }}>
              <input type="checkbox" checked={guests} disabled={running} onChange={(e) => toggleGuests(e.target.checked)} data-testid="as-guests-toggle" />إظهار الطلاب من أقسام/مستويات أخرى (مقررات مشتركة)</label>
            <Text style={{ fontSize: 12, color: '#64748b' }} testID="as-guests-count">{data.guests_total ? `${data.guests_total} طالب من أقسام/مستويات أخرى${guests ? ' — في آخر الكشف' : ' (مخفيون، والأعداد أعلاه لطلاب القسم فقط)'}` : 'لا يوجد طلاب من أقسام أخرى في مقررات هذا المستوى'}</Text>
          </View>
        )}
        {data && (shown.length ? <AbsenceSummaryTable d={{ ...data, rows: shown }} /> : <ReportEmpty text={qt ? `لا يوجد طالب يطابق «${qt}»` : outcome ? 'لا يوجد طلاب بهذه النتيجة' : 'لا يوجد طلاب في هذا المستوى/الشعبة'} />)}
      </ScrollView>
    </SafeAreaView>
  );
}
