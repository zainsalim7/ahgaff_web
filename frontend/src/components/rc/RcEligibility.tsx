import React, { useCallback, useEffect, useState } from 'react';
import { View, Text, ActivityIndicator } from 'react-native';
import api from '../../services/api';
import { AbsenceSummaryTable, SummaryData } from '../reports/AbsenceSummaryTable';
import { downloadReport } from '../reports/ReportShell';
import { RcAbsenceBar } from './RcWorkflow';
import { RcEligOverrides } from './RcEligOverrides';
import { Btn, Badge, rc } from './rcUi';

/** تبويب «الحضور والأهلية»: محصلة الغياب للمستوى من النظام + اعتمادها ونشرها */
export const RcEligibility = ({ departmentId, level, semesterId, onChanged, onOpenFull }: {
  departmentId: string; level: string; semesterId: string; onChanged: () => void; onOpenFull: () => void;
}) => {
  const [d, setD] = useState<SummaryData | null>(null);
  const [err, setErr] = useState(''); const [rk, setRk] = useState(0);
  const params = { department_id: departmentId, level: Number(level), semester_id: semesterId };
  const load = useCallback(async () => {
    setErr('');
    try { setD((await api.get('/reports/absence-summary', { params })).data); } catch (e: any) { setErr(e?.response?.data?.detail || 'تعذر جلب كشف الأهلية'); }
  }, [departmentId, level, semesterId]);
  useEffect(() => { setD(null); load(); }, [load]);
  const exp = (fmt: 'pdf' | 'xlsx') => downloadReport('/reports/absence-summary', { ...params, fmt, view: 'sheet' }, ['كشف الأهلية', `م${level}`], fmt);
  return (
    <View testID="rc-elig">
      <RcAbsenceBar departmentId={departmentId} level={level} semesterId={semesterId} onChanged={() => { load(); setRk((x) => x + 1); onChanged(); }} />
      <RcEligOverrides base={params} d={d} reloadKey={rk} onChanged={() => { load(); onChanged(); }} />
      <View style={[rc.card, { padding: 10, flexDirection: 'row-reverse', alignItems: 'center', gap: 8, flexWrap: 'wrap' }]}>
        <Text style={{ fontSize: 16, fontWeight: '800', color: '#1a2540' }}>كشف الحضور والأهلية</Text>
        {!!d && <Badge text={`مؤهل ${d.counts.first}`} color="#2e7d32" testID="rc-elig-first" />}
        {!!d && <Badge text={`دور ثانٍ ${d.counts.takmili}`} color="#ef6c00" testID="rc-elig-takmili" />}
        {!!d && <Badge text={`إعادة ${d.counts.repeat}`} color="#c62828" testID="rc-elig-repeat" />}
        {!!d && <Badge text={`فصل ${d.counts.dismiss}`} color="#7f1d1d" testID="rc-elig-dismiss" />}
        <View style={{ flex: 1 }} />
        <Btn icon="grid-outline" label="Excel" color="#15803d" outline onPress={() => exp('xlsx')} testID="rc-elig-export-xlsx" />
        <Btn icon="document-outline" label="PDF" color="#b91c1c" outline onPress={() => exp('pdf')} testID="rc-elig-export-pdf" />
        <Btn icon="open-outline" label="المحصلة الكاملة" color="#475569" outline onPress={onOpenFull} testID="rc-elig-open-full" />
      </View>
      {!!err && <Text style={{ color: '#c62828', textAlign: 'right', marginBottom: 8 }} testID="rc-elig-error">{err}</Text>}
      {!d ? (!err && <ActivityIndicator style={{ marginTop: 20 }} />) : d.rows.length ? <AbsenceSummaryTable d={d} />
        : <Text style={{ textAlign: 'center', color: '#94a3b8', marginVertical: 30 }} testID="rc-elig-empty">لا يوجد طلاب في هذا المستوى</Text>}
    </View>
  );
};
