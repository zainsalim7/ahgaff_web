import React, { useEffect, useState } from 'react';
import { View, Text, TouchableOpacity, ActivityIndicator, TextInput, ScrollView } from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import api from '../../services/api';
import { downloadBlob } from '../results/resultsUi';
import { StatTable, Tbl, Brand } from './StatTable';

type Props = { n: number; tkey: string; title: string; endpoint: string; tab: string; params: Record<string, any>; brand: Brand | null; drill?: boolean; sign?: boolean };

export const Section = ({ n, tkey, title, endpoint, tab, params, brand, drill, sign }: Props) => {
  const [open, setOpen] = useState(false); const [t, setT] = useState<Tbl | null>(null); const [comp, setComp] = useState<any>(null); const [err, setErr] = useState('');
  const [names, setNames] = useState<{ title: string; rows: any[] } | null>(null); const [q, setQ] = useState('');
  const sig = JSON.stringify(params);
  useEffect(() => {
    if (!open) return;
    setT(null); setErr(''); setNames(null);
    api.get(endpoint, { params: { ...params, key: tkey } }).then((r) => { setT(r.data.tables[0] || null); setComp(r.data.completeness || null); if (!r.data.tables[0]) setErr('لا بيانات'); })
      .catch((e) => setErr(e?.response?.data?.detail || 'تعذر تحميل الجدول'));
  }, [open, sig, endpoint, tkey]);
  const excel = () => api.get('/stats-center/export', { params: { ...params, key: tkey, letterhead_id: brand?.id || '' }, responseType: 'blob' }).then((r) => downloadBlob(r.data, `${title}.xlsx`)).catch(() => setErr('تعذر التصدير'));
  const pdf = () => api.get('/stats-center/pdf', { params: { ...params, tab, key: tkey, letterhead_id: brand?.id || '', sign: !!sign }, responseType: 'blob' }).then((r) => downloadBlob(r.data, `${title}.pdf`)).catch(() => setErr('تعذر تصدير PDF'));
  const cell = (f: any, label: string) => api.get('/stats-center/students/names', { params: f }).then((r) => { setQ(''); setNames({ title: label, rows: r.data }); }).catch(() => setErr('تعذر عرض الأسماء'));
  const miss = comp ? Object.entries(comp.missing as Record<string, number>).filter(([, v]) => v > 0) : [];
  return (
    <View style={{ backgroundColor: '#fff', borderRadius: 12, marginBottom: 10, borderWidth: 1, borderColor: open ? '#1565c0' : '#e2e8f0', overflow: 'hidden' }} testID={`stc-sec-${tkey}`}>
      <TouchableOpacity onPress={() => setOpen(!open)} testID={`stc-sec-toggle-${tkey}`} style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 12, paddingVertical: 13, paddingHorizontal: 16, backgroundColor: open ? '#eff6ff' : '#fff' }}>
        <View style={{ width: 28, height: 28, borderRadius: 14, backgroundColor: '#1a2540', alignItems: 'center', justifyContent: 'center' }}><Text style={{ color: '#fff', fontWeight: '800', fontSize: 12.5 }}>{n}</Text></View>
        <Text style={{ flex: 1, textAlign: 'right', fontWeight: '800', color: '#1a2540', fontSize: 14.5 }}>{title}</Text>
        <Ionicons name={open ? 'chevron-up' : 'chevron-back'} size={18} color="#64748b" />
      </TouchableOpacity>
      {open && (
        <View style={{ paddingHorizontal: 16, paddingBottom: 16 }}>
          {!t && !err && <ActivityIndicator style={{ marginVertical: 18 }} />}
          {!!err && <Text style={{ color: '#b91c1c', textAlign: 'right', marginTop: 10 }} testID={`stc-sec-error-${tkey}`}>{err}</Text>}
          {t && <StatTable t={t} hideTitle brand={brand} sign={sign} onExcel={excel} onPdf={pdf} onCell={drill ? cell : undefined} />}
          {t && miss.length > 0 && <Text style={{ textAlign: 'right', color: '#92400e', fontSize: 12, marginTop: 6 }} testID={`stc-sec-missing-${tkey}`}>بيانات غير مسجَّلة (من {comp.total}): {miss.map(([k, v]) => `${k} ${v}`).join(' · ')} — الأرقام المبنية عليها ناقصة بقدر ذلك.</Text>}
          {names && (
            <View style={{ marginTop: 12, borderWidth: 1, borderColor: '#bfdbfe', borderRadius: 10, padding: 12 }} testID="stc-names">
              <View style={{ flexDirection: 'row-reverse', justifyContent: 'space-between', alignItems: 'center', gap: 10, marginBottom: 8 }}>
                <Text style={{ textAlign: 'right', fontWeight: '800', color: '#1a2540', flex: 1, fontSize: 13 }}>{names.title} ({names.rows.length})</Text>
                <TextInput value={q} onChangeText={setQ} placeholder="بحث بالاسم أو رقم القيد" testID="stc-names-search" style={{ borderWidth: 1, borderColor: '#dbe2ea', borderRadius: 8, padding: 7, minWidth: 190, textAlign: 'right' }} />
                <TouchableOpacity onPress={() => setNames(null)} testID="stc-names-close"><Ionicons name="close-circle" size={24} color="#64748b" /></TouchableOpacity>
              </View>
              <View style={{ maxHeight: 300 }}><ScrollView nestedScrollEnabled>
                {names.rows.filter((r) => !q || `${r.name} ${r.reg_no}`.includes(q)).map((r, i) => (
                  <Text key={r.reg_no + i} style={{ textAlign: 'right', color: '#334155', fontSize: 13, paddingVertical: 5, borderTopWidth: 1, borderTopColor: '#eef2f7' }} testID={`stc-name-${i}`}>
                    {i + 1}. {r.name} — {r.reg_no} — م{r.level} — {r.status}{r.nationality ? ` — ${r.nationality}` : ''}</Text>
                ))}
              </ScrollView></View>
            </View>
          )}
        </View>
      )}
    </View>
  );
};
