import React, { useEffect, useState } from 'react';
import { View, Text, TouchableOpacity, TextInput, ActivityIndicator } from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import { useRouter } from 'expo-router';
import api from '../../services/api';
import { PickerField } from '../results/resultsUi';

const card = { backgroundColor: '#fff', borderRadius: 14, padding: 16, marginBottom: 14, borderWidth: 1, borderColor: '#e2e8f0' } as const;
const p = { textAlign: 'right', color: '#475569', fontSize: 12.5, lineHeight: 20 } as const;
const lacks = (e: any) => [!e.qualification_level && 'درجة المؤهل', e.category === 'academic' && !e.academic_title && 'اللقب العلمي', e.category === 'academic' && !e.affiliation && 'صفة الانتماء', !e.gender && 'الجنس', !e.nationality && 'الجنسية'].filter(Boolean) as string[];

export const StaffData = () => {
  const router = useRouter();
  const [rows, setRows] = useState<any[] | null>(null); const [err, setErr] = useState('');
  const [q, setQ] = useState(''); const [cat, setCat] = useState(''); const [unit, setUnit] = useState(''); const [openG, setOpenG] = useState(''); const [only, setOnly] = useState(true);
  const [canManage, setCanManage] = useState(false); const [msg, setMsg] = useState(''); const [busy, setBusy] = useState(false);
  const remind = async () => {
    setBusy(true); setMsg('');
    const d = await api.post('/stats-center/staff/remind', null, { params: { dry: true } }).then((r) => r.data).catch(() => null);
    if (!d) { setBusy(false); return setMsg('تعذر الإرسال'); }
    if (!d.reminded) { setBusy(false); return setMsg(`لا أحد يصله التذكير — ${d.no_account} ناقصو البيانات بلا حساب دخول أو لديهم طلب معلّق`); }
    if (!window.confirm(`سيُرسل إشعار إلى ${d.reminded} موظفاً ليكملوا بياناتهم من التطبيق${d.no_account ? ` (${d.no_account} بلا حساب دخول لن يصلهم)` : ''}. متابعة؟`)) return setBusy(false);
    api.post('/stats-center/staff/remind').then((r) => setMsg(r.data.message)).catch((e) => setMsg(e?.response?.data?.detail || 'تعذر الإرسال')).finally(() => setBusy(false)); };
  useEffect(() => { api.get('/stats-center/staff/list').then((r) => { setCanManage(!!r.data.can_manage); setRows(r.data.rows); }).catch((e) => setErr(e?.response?.data?.detail || 'تعذر التحميل')); }, []);
  if (!rows) return <View style={card}>{err ? <Text style={{ color: '#b91c1c', textAlign: 'right' }} testID="stc-staff-error">{err}</Text> : <ActivityIndicator />}</View>;
  const cats: string[] = Array.from(new Set(rows.map((e) => e.category_ar)));
  const units: string[] = Array.from(new Set(rows.filter((e) => !cat || e.category_ar === cat).map((e) => e.faculty))).sort();
  const shown = rows.filter((e) => (!cat || e.category_ar === cat) && (!unit || e.faculty === unit) && (!q || `${e.full_name} ${e.employee_no}`.includes(q)) && (!only || lacks(e).length > 0));
  const gm: Record<string, any[]> = {};
  shown.forEach((e) => { const g = `${e.faculty}${e.department ? ` — ${e.department}` : ''}`; (gm[g] = gm[g] || []).push(e); });
  const groups = Object.entries(gm).sort((a, b) => a[0].localeCompare(b[0], 'ar'));
  const incomplete = rows.filter((e) => lacks(e).length > 0).length;
  return (
    <View testID="stc-staff-data">
      <View style={card}>
        <Text style={{ textAlign: 'right', fontWeight: '800', color: '#1a2540', fontSize: 15, marginBottom: 6 }}>اكتمال بيانات الكادر</Text>
        <Text style={p}>بيانات الكادر تُدخَل في مكان واحد: «سجل الموظفين» في الشؤون الإدارية (درجة المؤهل، اللقب العلمي، صفة الانتماء، الحالة، وغيرها). مركز الإحصاء يقرأ منه فقط. هذه الصفحة تبيّن من ينقصه ماذا؛ اضغط على الاسم لفتح ملفه في سجل الموظفين وتعبئته، أو استعمل «استيراد» في سجل الموظفين للتعبئة الجماعية من Excel.</Text>
        <Text style={{ textAlign: 'right', color: incomplete ? '#b45309' : '#0f766e', fontWeight: '800', marginTop: 8 }} testID="stc-staff-summary">{incomplete} من {rows.length} موظفاً بياناتهم الإحصائية ناقصة</Text>
        {canManage && incomplete > 0 && (
          <TouchableOpacity onPress={remind} disabled={busy} testID="stc-staff-remind" style={{ alignSelf: 'flex-end', marginTop: 10, backgroundColor: '#1a2540', borderRadius: 999, paddingVertical: 9, paddingHorizontal: 16, flexDirection: 'row-reverse', gap: 8, alignItems: 'center', opacity: busy ? 0.6 : 1 }}>
            <Ionicons name="notifications" size={16} color="#fff" /><Text style={{ color: '#fff', fontWeight: '800', fontSize: 13 }}>ذكّر الناقصين بإكمال بياناتهم من التطبيق</Text>
          </TouchableOpacity>
        )}
        {!!msg && <Text style={[p, { marginTop: 8, color: '#1a2540', fontWeight: '700' }]} testID="stc-staff-remind-msg">{msg}</Text>}
      </View>
      <View style={card}>
        <View style={{ flexDirection: 'row-reverse', gap: 10, flexWrap: 'wrap', alignItems: 'flex-end' }}>
          <PickerField label="الفئة" options={cats.map((c) => ({ id: c, name: c }))} value={cat} onChange={setCat} testID="stc-staff-cat" allLabel="كل الفئات" maxWidth={200} />
          <PickerField label="الكلية / الوحدة الإدارية" options={units.map((c) => ({ id: c, name: c }))} value={unit} onChange={setUnit} testID="stc-staff-unit" allLabel="الكل" maxWidth={280} />
          <View style={{ flex: 1, minWidth: 220 }}>
            <TextInput value={q} onChangeText={setQ} placeholder="بحث بالاسم أو الرقم الوظيفي" testID="stc-staff-search" style={{ borderWidth: 1, borderColor: '#dbe2ea', borderRadius: 8, padding: 9, textAlign: 'right' }} />
          </View>
        </View>
        <TouchableOpacity onPress={() => setOnly(!only)} testID="stc-staff-only" style={{ flexDirection: 'row-reverse', gap: 6, alignItems: 'center', marginTop: 10 }}>
          <Ionicons name={only ? 'checkbox' : 'square-outline'} size={20} color="#0f766e" /><Text style={{ color: '#1a2540', fontWeight: '700', fontSize: 13 }}>ناقصو البيانات فقط</Text>
        </TouchableOpacity>
        <Text style={[p, { marginTop: 6 }]}>{shown.length} موظفاً في {groups.length} مجموعة — اضغط على المجموعة لعرض أسمائها.</Text>
      </View>
      {groups.map(([g, list]) => {
        const isOpen = !!q || openG === g;
        return (
          <View key={g} style={{ backgroundColor: '#fff', borderRadius: 12, marginBottom: 10, borderWidth: 1, borderColor: isOpen ? '#1565c0' : '#e2e8f0', overflow: 'hidden' }} testID={`stc-staff-group-${g}`}>
            <TouchableOpacity onPress={() => setOpenG(openG === g ? '' : g)} style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 10, paddingVertical: 12, paddingHorizontal: 16, backgroundColor: isOpen ? '#eff6ff' : '#fff' }} testID={`stc-staff-group-toggle-${g}`}>
              <Text style={{ flex: 1, textAlign: 'right', fontWeight: '800', color: '#1a2540', fontSize: 14 }}>{g}</Text>
              <Text style={{ color: '#475569', fontSize: 12.5, fontWeight: '700' }}>{list.length} موظفاً</Text>
              <Ionicons name={isOpen ? 'chevron-up' : 'chevron-back'} size={18} color="#64748b" />
            </TouchableOpacity>
            {isOpen && <View style={{ paddingHorizontal: 16, paddingBottom: 8 }}>
              {list.map((e) => {
                const l = lacks(e);
                return (
                  <TouchableOpacity key={e.id} onPress={() => router.push({ pathname: '/hr-employees', params: { employeeId: e.id } } as any)} style={{ borderTopWidth: 1, borderTopColor: '#eef2f7', paddingVertical: 9 }} testID={`stc-staff-row-${e.employee_no}`}>
                    <Text style={{ textAlign: 'right', fontWeight: '800', color: '#1565c0', fontSize: 13.5 }}>{e.full_name} <Text style={{ color: '#64748b', fontWeight: '400' }}>({e.employee_no}) · {e.category_ar} · {e.contract} · {e.job_status}</Text></Text>
                    <Text style={[p, { color: l.length ? '#b45309' : '#0f766e' }]}>{l.length ? `ينقصه: ${l.join('، ')}` : `${e.qualification_level}${e.academic_title ? ` · ${e.academic_title}` : ''}${e.affiliation ? ` · ${e.affiliation}` : ''}`}</Text>
                  </TouchableOpacity>
                );
              })}
            </View>}
          </View>
        );
      })}
    </View>
  );
};
