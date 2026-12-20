import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { View, Text, TouchableOpacity, TextInput, ActivityIndicator } from 'react-native';
import api from '../../services/api';
import { Badge, rc } from './rcUi';
import { RcGraceLab } from './RcGraceLab';
import { downloadBlob } from '../results/resultsUi';
import { Btn } from './rcUi';

export const ST_COLOR: Record<string, string> = { pass: '#2e7d32', second: '#ef6c00', exc: '#b45309', failed: '#c62828', incomplete: '#64748b', repeat: '#9f1239', dismiss: '#7f1d1d' };
const ORDER = ['pass', 'second', 'exc', 'failed', 'repeat', 'dismiss', 'incomplete'];

const Card = ({ k, label, n, on, onPress }: { k: string; label: string; n: number; on: boolean; onPress: () => void }) => (
  <TouchableOpacity onPress={onPress} testID={`rc-sum-card-${k}`}
    style={{ minWidth: 118, flexGrow: 1, padding: 12, borderRadius: 12, borderWidth: 2, borderColor: on ? ST_COLOR[k] : '#eef1f6', backgroundColor: on ? `${ST_COLOR[k]}12` : '#fff' }}>
    <Text style={{ fontSize: 24, fontWeight: '900', color: ST_COLOR[k], textAlign: 'right' }}>{n}</Text>
    <Text style={{ fontSize: 12.5, fontWeight: '800', color: '#1a2540', textAlign: 'right' }}>{label}</Text>
  </TouchableOpacity>
);

const Row = ({ i, r }: { i: number; r: any }) => (
  <View style={rc.tr} testID={`rc-sum-row-${r.student_db_id}`}>
    <Text style={[rc.td, { width: 28, color: '#94a3b8' }]}>{i + 1}</Text>
    <Text style={[rc.td, { flex: 2, fontWeight: '700' }]} numberOfLines={1}>{r.name}</Text>
    <Text style={[rc.td, { width: 80, color: '#64748b' }]}>{r.reg_no}</Text>
    <View style={{ width: 100 }}><Badge text={r.status_ar} color={ST_COLOR[r.status]} /></View>
    <View style={{ flex: 4, flexDirection: 'row-reverse', flexWrap: 'wrap', gap: 4 }}>
      {r.courses.filter((c: any) => c.need || c.status === 'repeat' || c.status === 'dismiss' || Object.keys(c.grace || {}).length).map((c: any) => (
        <Text key={c.course_id} style={{ fontSize: 11.5, paddingHorizontal: 6, paddingVertical: 2, borderRadius: 6, backgroundColor: c.need ? '#fff7ed' : '#fef2f2', color: '#1a2540' }}>
          {c.name}: {[c.need ? `ينقصه ${c.need.amount} (${c.need.field_ar})` : c.status === 'dismiss' || c.status === 'repeat' ? `غياب ${c.att_pct ?? '—'}%` : '',
            Object.keys(c.grace || {}).length ? `رأفة +${Object.values(c.grace).reduce((a: number, b: any) => a + Number(b || 0), 0)}` : ''].filter(Boolean).join(' · ')}
        </Text>
      ))}
    </View>
    <Text style={[rc.td, { width: 70, fontWeight: '800', color: r.need_count ? '#ef6c00' : '#94a3b8' }]}>{r.need_count ? r.total_need : '—'}</Text>
  </View>
);

/** 📊 الملخصات: الحالات · من ينقصه · مختبر الرأفة على النطاق المختار */
export const RcSummaries = ({ departmentId, level, semesterId, onChanged }: { departmentId: string; level: string; semesterId: string; onChanged: () => void }) => {
  const [d, setD] = useState<any>(null);
  const [err, setErr] = useState('');
  const [sel, setSel] = useState<string[]>([]);
  const [maxNeed, setMaxNeed] = useState('');
  const [q, setQ] = useState('');
  const load = useCallback(async () => {
    setErr('');
    try { setD((await api.get('/rc/summaries', { params: { department_id: departmentId, level, semester_id: semesterId } })).data); }
    catch (e: any) { setErr(e?.response?.data?.detail || 'تعذر جلب الملخصات'); }
  }, [departmentId, level, semesterId]);
  useEffect(() => { setD(null); load(); }, [load]);
  const rows = useMemo(() => (d?.rows || []).filter((r: any) => (!sel.length || sel.includes(r.status))
    && (!maxNeed || (r.need_count > 0 && r.total_need <= Number(maxNeed))) && (!q || r.name.includes(q) || String(r.reg_no).includes(q))), [d, sel, maxNeed, q]);
  if (err) return <Text style={{ color: '#c62828', textAlign: 'right' }} testID="rc-sum-error">{err}</Text>;
  if (!d) return <ActivityIndicator style={{ marginTop: 20 }} />;
  const exportX = async (fmt: 'xlsx' | 'pdf', group = '') => {
    try { downloadBlob((await api.get('/rc/summaries/export', { params: { department_id: departmentId, level, semester_id: semesterId, fmt, group, statuses: sel.join(','), max_need: maxNeed, q }, responseType: 'blob' })).data, `${group === 'council' ? 'تقرير المجلس' : `الملخصات${group ? ' حسب المقرر' : ''}`} م${level}.${fmt}`); }
    catch { setErr('فشل التصدير'); }
  };
  const toggle = (k: string) => setSel(sel.includes(k) ? sel.filter((x) => x !== k) : [...sel, k]);
  return (
    <View testID="rc-summaries">
      <View style={{ flexDirection: 'row-reverse', flexWrap: 'wrap', gap: 8, marginBottom: 12 }}>
        {ORDER.map((k) => <Card key={k} k={k} label={d.status_ar[k]} n={d.counts[k] || 0} on={sel.includes(k)} onPress={() => toggle(k)} />)}
      </View>
      <View style={[rc.card, { padding: 10, flexDirection: 'row-reverse', alignItems: 'center', gap: 10, flexWrap: 'wrap' }]}>
        <Text style={[rc.th, { fontSize: 13 }]}>النطاق: {sel.length ? sel.map((k) => d.status_ar[k]).join(' · ') : 'كل الطلاب'}</Text>
        <Text style={rc.th}>ينقصه ≤</Text>
        <TextInput value={maxNeed} onChangeText={(v) => setMaxNeed(v.replace(/[^0-9.]/g, ''))} placeholder="—" style={rc.input} testID="rc-sum-maxneed" />
        <Text style={rc.th}>درجة</Text>
        <TextInput value={q} onChangeText={setQ} placeholder="بحث بالاسم أو القيد" style={[rc.input, { width: 180, textAlign: 'right', paddingHorizontal: 8 }]} testID="rc-sum-search" />
        <View style={{ flex: 1 }} />
        <Badge text={`${rows.length} طالب`} color="#1a2540" testID="rc-sum-count" />
        <Btn icon="download-outline" label="Excel" color="#475569" outline onPress={() => exportX('xlsx')} testID="rc-sum-export-xlsx" />
        <Btn icon="document-outline" label="PDF" color="#b91c1c" outline onPress={() => exportX('pdf')} testID="rc-sum-export-pdf" />
        <Btn icon="layers-outline" label="حسب المقرر Excel" color="#1e3a8a" outline onPress={() => exportX('xlsx', 'course')} testID="rc-sum-export-course-xlsx" />
        <Btn icon="layers-outline" label="حسب المقرر PDF" color="#1e3a8a" outline onPress={() => exportX('pdf', 'course')} testID="rc-sum-export-course-pdf" />
        <Btn icon="grid-outline" label="ملخص الدور الأول Excel" color="#9a3412" onPress={async () => { try { downloadBlob((await api.get('/rc/summaries/round1', { params: { department_id: departmentId, level, semester_id: semesterId, fmt: 'xlsx' }, responseType: 'blob' })).data, `ملخص الدور الأول - م${level}.xlsx`); } catch { setErr('فشل التصدير'); } }} testID="rc-sum-export-round1" />
        <Btn icon="print-outline" label="تقرير المجلس" color="#7c2d12" onPress={() => exportX('pdf', 'council')} testID="rc-sum-export-council" />
      </View>
      <View style={rc.card}>
        <View style={[rc.tr, { backgroundColor: '#f8fafc' }]}>
          <Text style={[rc.th, { width: 28 }]}>#</Text><Text style={[rc.th, { flex: 2 }]}>الاسم</Text><Text style={[rc.th, { width: 80 }]}>القيد</Text>
          <Text style={[rc.th, { width: 100 }]}>الحالة</Text><Text style={[rc.th, { flex: 4 }]}>ما ينقصه لكل مقرر</Text><Text style={[rc.th, { width: 70 }]}>مجموع النقص</Text>
        </View>
        {rows.length ? rows.map((r: any, i: number) => <Row key={r.student_db_id} i={i} r={r} />)
          : <Text style={{ textAlign: 'center', color: '#94a3b8', padding: 20 }} testID="rc-sum-empty">لا يوجد طلاب في هذا النطاق</Text>}
      </View>
      <Text style={{ fontSize: 11.5, color: '#64748b', textAlign: 'right', marginBottom: 12 }}>
        «ما ينقصه» = الدرجات اللازمة للنجاح في آخر دور رُصد. الفصل والإعادة بالغياب لا تعالجها الدرجات (تظهر نسبة الغياب). {d.note}.
      </Text>
      <RcGraceLab departmentId={departmentId} level={level} semesterId={semesterId} statuses={sel} statusAr={d.status_ar} onApplied={() => { load(); onChanged(); }} />
    </View>
  );
};
