import React, { useEffect, useState } from 'react';
import { View, Text, TouchableOpacity, ActivityIndicator } from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import { router } from 'expo-router';
import api from '../../services/api';
import { ModalShell } from '../results/resultsUi';
import { ScrollBox } from '../ScrollBox';

export type Finding = { code: string; severity: 'high' | 'medium' | 'info'; severity_ar: string; title: string; why: string; fix: string; nav: string; count: number; items: string[] };
type Res = { courses: number; sections: number; students: number; summary: Record<string, number>; findings: Finding[]; note: string };
const COL = { high: '#b91c1c', medium: '#b45309', info: '#475569' };
const ICON: Record<string, any> = { high: 'alert-circle', medium: 'warning', info: 'information-circle' };

export const FindingRow = ({ f }: { f: Finding }) => {
  const [open, setOpen] = useState(f.severity !== 'info');
  const c = COL[f.severity];
  return (
    <View style={{ borderWidth: 1, borderColor: c + '55', borderRadius: 10, marginBottom: 8, backgroundColor: '#fff' }} testID={`rc-check-${f.code}`}>
      <TouchableOpacity onPress={() => setOpen(!open)} style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 8, padding: 10 }} testID={`rc-check-toggle-${f.code}`}>
        <Ionicons name={ICON[f.severity]} size={18} color={c} />
        <Text style={{ flex: 1, textAlign: 'right', fontWeight: '800', color: '#1a2540', fontSize: 13.5 }}>{f.title}</Text>
        <Text style={{ color: c, fontWeight: '800', fontSize: 12 }}>{f.severity_ar} · {f.count}</Text>
        <Ionicons name={open ? 'chevron-up' : 'chevron-down'} size={16} color="#64748b" />
      </TouchableOpacity>
      {open && (
        <View style={{ paddingHorizontal: 12, paddingBottom: 10, gap: 6 }}>
          <Text style={{ textAlign: 'right', color: '#334155', fontSize: 12.5, lineHeight: 20 }}><Text style={{ fontWeight: '800' }}>السبب: </Text>{f.why}</Text>
          <Text style={{ textAlign: 'right', color: '#0f766e', fontSize: 12.5, lineHeight: 20 }}><Text style={{ fontWeight: '800' }}>الإجراء المقترح: </Text>{f.fix}</Text>
          {f.items.map((x, i) => <Text key={i} style={{ textAlign: 'right', color: '#475569', fontSize: 12 }}>• {x}</Text>)}
          {f.count > f.items.length && <Text style={{ textAlign: 'right', color: '#94a3b8', fontSize: 11.5 }}>و{f.count - f.items.length} أخرى…</Text>}
          {!!f.nav && (
            <TouchableOpacity onPress={() => router.push(f.nav as any)} style={{ alignSelf: 'flex-end' }} testID={`rc-check-nav-${f.code}`}>
              <Text style={{ color: '#1565c0', fontWeight: '700', fontSize: 12.5 }}>فتح الصفحة المعنية ←</Text>
            </TouchableOpacity>
          )}
        </View>
      )}
    </View>
  );
};

/** 🩺 فحص سلامة بيانات المستوى: قراءة فقط */
export const RcLevelCheck = ({ params, onClose }: { params: any; onClose: () => void }) => {
  const [d, setD] = useState<Res | null>(null); const [err, setErr] = useState('');
  useEffect(() => { api.get('/rc/level-check', { params }).then((r) => setD(r.data)).catch((e) => setErr(e?.response?.data?.detail || 'تعذر الفحص')); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <ModalShell title="فحص بيانات المستوى" icon="medkit-outline" onClose={onClose} testID="rc-check-modal">
      {!d && !err && <ActivityIndicator color="#1565c0" style={{ margin: 24 }} />}
      {!!err && <Text style={{ color: '#b91c1c', textAlign: 'right' }} testID="rc-check-error">{err}</Text>}
      {d && (
        <ScrollBox maxHeight="520px">
          <Text style={{ textAlign: 'right', color: '#334155', fontSize: 12.5, marginBottom: 8 }} testID="rc-check-summary">
            {d.courses} مقرر · {d.sections} شعبة · {d.students} طالب — أخطاء: {d.summary.high} · للمراجعة: {d.summary.medium} · للعلم: {d.summary.info}
          </Text>
          {!d.findings.length && <Text style={{ textAlign: 'right', color: '#0f766e', fontWeight: '800', marginBottom: 8 }} testID="rc-check-clean">لم يجد الفحص ملاحظات.</Text>}
          {d.findings.map((f) => <FindingRow key={f.code} f={f} />)}
          <Text style={{ textAlign: 'right', color: '#94a3b8', fontSize: 11.5 }}>{d.note}</Text>
        </ScrollBox>
      )}
    </ModalShell>
  );
};
