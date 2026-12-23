import React, { useCallback, useEffect, useState } from 'react';
import { View, Text, TouchableOpacity, TextInput, ActivityIndicator } from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import api from '../../services/api';
import { PickerField } from '../results/resultsUi';
import { StatTable, Tbl, Brand } from './StatTable';

const card = { backgroundColor: '#fff', borderRadius: 14, padding: 16, marginBottom: 14, borderWidth: 1, borderColor: '#e2e8f0' } as const;
const p = { textAlign: 'right', color: '#475569', fontSize: 12.5, lineHeight: 20 } as const;

export const Trends = ({ brand, sign }: { brand?: Brand | null; sign?: boolean }) => {
  const [snaps, setSnaps] = useState<{ rows: any[]; can_manage: boolean } | null>(null); const [tables, setTables] = useState<{ key: string; title: string; cols: string[] }[]>([]);
  const [key, setKey] = useState(''); const [col, setCol] = useState('0'); const [t, setT] = useState<Tbl | null>(null);
  const [label, setLabel] = useState(''); const [busy, setBusy] = useState(false); const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const fail = (e: any) => setMsg({ ok: false, text: typeof e?.response?.data?.detail === 'string' ? e.response.data.detail : 'تعذر التنفيذ' });
  const load = useCallback(() => api.get('/stats-center/snapshots').then((r) => setSnaps(r.data)).catch(fail), []);
  useEffect(() => { load(); api.get('/stats-center/trend').then((r) => { setTables(r.data.tables); setKey(r.data.tables[0]?.key || ''); }).catch(() => {}); }, [load]);
  useEffect(() => { if (!key) return; setT(null); api.get('/stats-center/trend', { params: { key, col: Number(col) } }).then((r) => setT(r.data.table)).catch(fail); }, [key, col, snaps]);
  const take = () => { setBusy(true); setMsg(null); api.post('/stats-center/snapshots', { label }).then((r) => { setLabel(''); setMsg({ ok: true, text: r.data.message }); load(); }).catch(fail).finally(() => setBusy(false)); };
  const del = (id: string) => window.confirm('حذف هذه اللقطة من المقارنات؟') && api.delete(`/stats-center/snapshots/${id}`).then(load).catch(fail);
  const cur = tables.find((x) => x.key === key);
  return (
    <View testID="stc-trends">
      <View style={card}>
        <Text style={{ textAlign: 'right', fontWeight: '800', color: '#1a2540', fontSize: 15, marginBottom: 6 }}>اللقطات المحفوظة</Text>
        <Text style={p}>اللقطة نسخة مؤرَّخة من كل جداول المركز كما هي لحظة الحفظ، لتُقارن بها الأرقام لاحقاً. تُحفظ لقطة تلقائية عند أول فتح لهذه الصفحة في كل شهر. احفظ لقطة يدوية في المواعيد المهمة (بداية الفصل، بعد اعتماد النتائج) — اللقطة اليدوية تتضمن الناجحين والراسبين.</Text>
        {msg && <Text style={{ textAlign: 'right', color: msg.ok ? '#0f766e' : '#b91c1c', marginTop: 8, fontWeight: '700' }} testID="stc-snap-msg">{msg.text}</Text>}
        {snaps?.can_manage && (
          <View style={{ flexDirection: 'row-reverse', gap: 10, flexWrap: 'wrap', marginTop: 10, alignItems: 'center' }}>
            <TextInput value={label} onChangeText={setLabel} placeholder="اسم اللقطة (اختياري) مثل: نهاية الفصل الثاني" testID="stc-snap-label" style={{ borderWidth: 1, borderColor: '#dbe2ea', borderRadius: 8, padding: 8, textAlign: 'right', minWidth: 280, flex: 1, maxWidth: 420 }} />
            <TouchableOpacity onPress={take} disabled={busy} testID="stc-snap-take" style={{ flexDirection: 'row-reverse', gap: 6, alignItems: 'center', backgroundColor: '#0f766e', borderRadius: 999, paddingVertical: 9, paddingHorizontal: 16 }}>
              {busy ? <ActivityIndicator size="small" color="#fff" /> : <Ionicons name="camera-outline" size={15} color="#fff" />}<Text style={{ color: '#fff', fontWeight: '800' }}>احفظ لقطة الآن</Text>
            </TouchableOpacity>
          </View>
        )}
        {!snaps && !msg && <ActivityIndicator style={{ marginTop: 10 }} />}
        {(snaps?.rows || []).map((s) => (
          <View key={s.id} style={{ borderTopWidth: 1, borderTopColor: '#eef2f7', paddingVertical: 8, marginTop: 6, flexDirection: 'row-reverse', alignItems: 'center', gap: 10 }} testID={`stc-snap-${s.id}`}>
            <Text style={{ textAlign: 'right', flex: 1, color: '#1a2540', fontWeight: '700', fontSize: 13 }}>{s.label} <Text style={{ color: '#64748b', fontWeight: '400' }}>· {s.kind === 'auto' ? 'تلقائية' : 'يدوية'} · {String(s.created_at).slice(0, 10)} · {s.by}</Text></Text>
            {snaps?.can_manage && <TouchableOpacity onPress={() => del(s.id)} testID={`stc-snap-del-${s.id}`}><Ionicons name="trash-outline" size={18} color="#b91c1c" /></TouchableOpacity>}
          </View>
        ))}
      </View>
      <View style={[card, { flexDirection: 'row-reverse', gap: 10, flexWrap: 'wrap' }]}>
        <PickerField label="الجدول" options={tables.map((x) => ({ id: x.key, name: x.title }))} value={key} onChange={(v) => { if (v) { setKey(v); setCol('0'); } }} testID="stc-trend-table" maxWidth={460} />
        <PickerField label="المؤشر" options={(cur?.cols || []).map((c, i) => ({ id: String(i), name: c }))} value={col} onChange={(v) => v && setCol(v)} testID="stc-trend-col" maxWidth={300} />
      </View>
      {t ? <StatTable t={t} brand={brand} sign={sign} onPdf={() => api.get('/stats-center/pdf', { params: { tab: 'trend', key, col: Number(col), letterhead_id: brand?.id || '', sign: !!sign }, responseType: 'blob' }).then((r) => { const u = URL.createObjectURL(r.data); const a = document.createElement('a'); a.href = u; a.download = 'تطور المؤشر.pdf'; a.click(); }).catch(fail)} /> : key ? <ActivityIndicator /> : null}
    </View>
  );
};
