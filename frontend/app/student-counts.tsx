import React, { useCallback, useEffect, useRef, useState } from 'react';
import { View, Text, ScrollView, TouchableOpacity, ActivityIndicator } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { Ionicons } from '@expo/vector-icons';
import api, { facultiesAPI } from '../src/services/api';
import { PickerField, Opt, downloadBlob } from '../src/components/results/resultsUi';

type Row = { faculty: string; department: string; level: number; level_name: string; [k: string]: any };
type Data = { rows: Row[]; total: Record<string, number>; columns: { key: string; label: string }[]; other: Record<string, number>; note: string };
const TITLE = 'إحصائية الطلبة على مستوى الكليات والأقسام والمستويات';
const th: React.CSSProperties = { border: '1px solid #64748b', padding: '7px 10px', background: '#475569', color: '#fff', fontWeight: 800, fontSize: 13, textAlign: 'center' };
const td: React.CSSProperties = { border: '1px solid #94a3b8', padding: '6px 10px', fontSize: 13, textAlign: 'center', color: '#1a2540' };
const pill = { borderRadius: 999, paddingVertical: 10, paddingHorizontal: 18, flexDirection: 'row-reverse', gap: 8, alignItems: 'center', borderWidth: 1 } as const;

const span = (rows: Row[], i: number, same: (a: Row, b: Row) => boolean) => {
  if (i > 0 && same(rows[i - 1], rows[i])) return 0;
  let n = 1; while (i + n < rows.length && same(rows[i], rows[i + n])) n++;
  return n;
};

export default function StudentCounts() {
  const [facs, setFacs] = useState<Opt[]>([]); const [fac, setFac] = useState(''); const [d, setD] = useState<Data | null>(null); const [err, setErr] = useState('');
  const box = useRef<any>(null);
  useEffect(() => { facultiesAPI.getAll().then((r) => setFacs((r.data || []).map((x: any) => ({ id: x.id || x._id, name: x.name })))).catch(() => {}); }, []);
  const load = useCallback(() => {
    setErr(''); setD(null);
    api.get('/reports/student-counts', { params: { faculty_id: fac } }).then((r) => setD(r.data)).catch((e) => setErr(e?.response?.data?.detail || 'تعذر تحميل التقرير'));
  }, [fac]);
  useEffect(() => { load(); }, [load]);
  const excel = () => api.get('/reports/student-counts/export', { params: { faculty_id: fac }, responseType: 'blob' }).then((r) => downloadBlob(r.data, 'إحصائية الطلبة.xlsx')).catch(() => setErr('تعذر التصدير'));
  const pdf = () => api.get('/reports/student-counts/export-pdf', { params: { faculty_id: fac }, responseType: 'blob' }).then((r) => downloadBlob(r.data, 'إحصائية الطلبة.pdf')).catch(() => setErr('تعذر التصدير'));
  const print = () => {
    const w = window.open('', '_blank'); if (!w || !box.current) return;
    w.document.write(`<html dir="rtl"><head><title>${TITLE}</title><style>body{font-family:Tahoma,Arial;padding:16px}h3{text-align:center}table{border-collapse:collapse;width:100%}</style></head><body><h3>${TITLE}</h3>${box.current.innerHTML}</body></html>`);
    w.document.close(); w.focus(); w.print();
  };
  const sameF = (a: Row, b: Row) => a.faculty === b.faculty;
  const sameD = (a: Row, b: Row) => a.faculty === b.faculty && a.department === b.department;
  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: '#f4f6fb' }} edges={['bottom']}>
      <ScrollView style={{ flex: 1 }} contentContainerStyle={{ padding: 20, paddingBottom: 60, maxWidth: 1100, width: '100%', alignSelf: 'center' }}>
        <View style={{ backgroundColor: '#fff', borderRadius: 14, padding: 16, borderWidth: 1, borderColor: '#e2e8f0' }}>
          <Text style={{ textAlign: 'right', fontWeight: '800', color: '#1a2540', fontSize: 16, marginBottom: 10 }}>{TITLE}</Text>
          <View style={{ flexDirection: 'row-reverse', gap: 10, flexWrap: 'wrap', alignItems: 'flex-end', marginBottom: 12 }}>
            <PickerField label="الكلية" options={facs} value={fac} onChange={setFac} testID="sc-faculty" allLabel="كل الكليات" maxWidth={300} />
            <TouchableOpacity onPress={excel} disabled={!d} style={[pill, { borderColor: '#0f766e' }]} testID="sc-excel-btn">
              <Ionicons name="download-outline" size={16} color="#0f766e" /><Text style={{ color: '#0f766e', fontWeight: '800' }}>تصدير Excel</Text>
            </TouchableOpacity>
            <TouchableOpacity onPress={pdf} disabled={!d} style={[pill, { borderColor: '#b91c1c' }]} testID="sc-pdf-btn">
              <Ionicons name="document-text-outline" size={16} color="#b91c1c" /><Text style={{ color: '#b91c1c', fontWeight: '800' }}>تصدير PDF</Text>
            </TouchableOpacity>
            <TouchableOpacity onPress={print} disabled={!d} style={[pill, { borderColor: '#1a2540', backgroundColor: '#1a2540' }]} testID="sc-print-btn">
              <Ionicons name="print-outline" size={16} color="#fff" /><Text style={{ color: '#fff', fontWeight: '800' }}>طباعة</Text>
            </TouchableOpacity>
          </View>
          {!!err && <Text style={{ color: '#b91c1c', textAlign: 'right' }} testID="sc-error">{err}</Text>}
          {!d && !err && <ActivityIndicator style={{ marginVertical: 20 }} />}
          {d && (
            <ScrollView horizontal contentContainerStyle={{ minWidth: '100%' }}>
              <div ref={box} style={{ width: '100%' }}>
                <table style={{ borderCollapse: 'collapse', direction: 'rtl', width: '100%' }} data-testid="sc-table">
                  <thead><tr><th style={th}>الكلية</th><th style={th}>القسم / التخصص</th><th style={th}>المستوى</th>{d.columns.map((c) => <th key={c.key} style={th}>{c.label}</th>)}</tr></thead>
                  <tbody>
                    {d.rows.map((r, i) => {
                      const sf = span(d.rows, i, sameF); const sd = span(d.rows, i, sameD);
                      return (
                        <tr key={`${r.faculty}|${r.department}|${r.level}`} data-testid={`sc-row-${i}`}>
                          {sf > 0 && <td style={{ ...td, fontWeight: 800 }} rowSpan={sf}>{r.faculty}</td>}
                          {sd > 0 && <td style={{ ...td, fontWeight: 700 }} rowSpan={sd}>{r.department}</td>}
                          <td style={td}>{r.level_name}</td>
                          {d.columns.map((c) => <td key={c.key} style={{ ...td, fontWeight: c.key === 'enrolled' ? 800 : 400 }}>{r[c.key]}</td>)}
                        </tr>
                      );
                    })}
                    <tr data-testid="sc-total-row"><td style={th} colSpan={3}>الإجمالي العام</td>{d.columns.map((c) => <td key={c.key} style={th}>{d.total[c.key]}</td>)}</tr>
                  </tbody>
                </table>
              </div>
            </ScrollView>
          )}
          {d && !d.rows.length && <Text style={{ textAlign: 'right', color: '#64748b', marginTop: 10 }}>لا يوجد طلاب ضمن نطاقك.</Text>}
          {d && <Text style={{ textAlign: 'right', color: '#64748b', fontSize: 12, marginTop: 10 }} testID="sc-note">{d.note}</Text>}
          {d && Object.keys(d.other).length > 0 && <Text style={{ textAlign: 'right', color: '#b45309', fontSize: 12, marginTop: 4 }} testID="sc-other">
            طلاب بحالات أخرى غير معروضة في الأعمدة: {Object.entries(d.other).map(([k, v]) => `${k} ${v}`).join(' · ')}</Text>}
        </View>
      </ScrollView>
    </SafeAreaView>
  );
}
