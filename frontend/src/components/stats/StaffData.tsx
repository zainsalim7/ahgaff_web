import React, { useCallback, useEffect, useState } from 'react';
import { View, Text, TouchableOpacity, TextInput, ActivityIndicator } from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import api from '../../services/api';
import { PickerField, downloadBlob } from '../results/resultsUi';

type Field = { key: string; label: string; options: string[] | null };
const card = { backgroundColor: '#fff', borderRadius: 14, padding: 16, marginBottom: 14, borderWidth: 1, borderColor: '#e2e8f0' } as const;
const pill = { borderRadius: 999, paddingVertical: 8, paddingHorizontal: 14, flexDirection: 'row-reverse', gap: 6, alignItems: 'center', borderWidth: 1 } as const;
const p = { textAlign: 'right', color: '#475569', fontSize: 12.5, lineHeight: 20 } as const;

export const StaffData = () => {
  const [d, setD] = useState<{ rows: any[]; can_manage: boolean; fields: Field[] } | null>(null);
  const [q, setQ] = useState(''); const [cat, setCat] = useState(''); const [unit, setUnit] = useState(''); const [openG, setOpenG] = useState(''); const [edit, setEdit] = useState<any>(null); const [form, setForm] = useState<Record<string, string>>({});
  const [msg, setMsg] = useState<{ ok: boolean; text: string; errors?: string[] } | null>(null); const [busy, setBusy] = useState(false);
  const load = useCallback(() => api.get('/stats-center/staff/list').then((r) => setD(r.data)).catch((e) => setMsg({ ok: false, text: e?.response?.data?.detail || 'تعذر التحميل' })), []);
  useEffect(() => { load(); }, [load]);
  const fail = (e: any) => setMsg({ ok: false, text: typeof e?.response?.data?.detail === 'string' ? e.response.data.detail : 'تعذر التنفيذ' });
  const sheet = () => api.get('/stats-center/staff/sheet', { responseType: 'blob' }).then((r) => downloadBlob(r.data, 'بيانات الكادر.xlsx')).catch(fail);
  const upload = () => {
    const i = document.createElement('input'); i.type = 'file'; i.accept = '.xlsx';
    i.onchange = (ev: any) => {
      const f = ev.target.files?.[0]; if (!f) return;
      const fd = new FormData(); fd.append('file', f); setBusy(true); setMsg(null);
      api.post('/stats-center/staff/sheet', fd, { headers: { 'Content-Type': 'multipart/form-data' } }).then((r) => { setMsg({ ok: true, text: r.data.message, errors: r.data.errors }); load(); }).catch(fail).finally(() => setBusy(false));
    };
    i.click();
  };
  const open = (e: any) => { setEdit(e); setForm(Object.fromEntries((d?.fields || []).map((f) => [f.key, e[f.key] || '']))); setMsg(null); };
  const save = () => { setBusy(true); api.put(`/stats-center/staff/${edit.id}`, form).then(() => { setEdit(null); load(); }).catch(fail).finally(() => setBusy(false)); };
  if (!d) return <View style={card}>{msg ? <Text style={{ color: '#b91c1c', textAlign: 'right' }} testID="stc-staff-error">{msg.text}</Text> : <ActivityIndicator />}</View>;
  const cats: string[] = Array.from(new Set(d.rows.map((e) => e.category_ar)));
  const units: string[] = Array.from(new Set(d.rows.filter((e) => !cat || e.category_ar === cat).map((e) => e.faculty))).sort();
  const rows = d.rows.filter((e) => (!cat || e.category_ar === cat) && (!unit || e.faculty === unit) && (!q || `${e.full_name} ${e.employee_no}`.includes(q)));
  const gm: Record<string, any[]> = {};
  rows.forEach((e) => { const g = `${e.faculty}${e.department ? ` — ${e.department}` : ''}`; (gm[g] = gm[g] || []).push(e); });
  const groups = Object.entries(gm).sort((a, b) => a[0].localeCompare(b[0], 'ar'));
  return (
    <View testID="stc-staff-data">
      <View style={card}>
        <Text style={{ textAlign: 'right', fontWeight: '800', color: '#1a2540', fontSize: 15, marginBottom: 6 }}>البيانات الأكاديمية الإضافية للكادر</Text>
        <Text style={p}>الاسم والفئة والوحدة ونوع العقد والجنس والجنسية تأتي من «سجل الموظفين» وتُعدَّل هناك. هنا تُسجَّل فقط البيانات التي تحتاجها الإحصاءات ولا يحملها السجل: المؤهل، اللقب العلمي، صفة الانتماء، الحالة الوظيفية وتفاصيل المؤهل.</Text>
        {d.can_manage && (
          <View style={{ flexDirection: 'row-reverse', gap: 10, flexWrap: 'wrap', marginTop: 10 }}>
            <TouchableOpacity onPress={sheet} style={[pill, { borderColor: '#1565c0' }]} testID="stc-staff-sheet-btn"><Ionicons name="download-outline" size={15} color="#1565c0" /><Text style={{ color: '#1565c0', fontWeight: '800' }}>نزّل الكشف (Excel)</Text></TouchableOpacity>
            <TouchableOpacity onPress={upload} disabled={busy} style={[pill, { borderColor: '#1a2540', backgroundColor: '#1a2540' }]} testID="stc-staff-upload-btn"><Ionicons name="cloud-upload-outline" size={15} color="#fff" /><Text style={{ color: '#fff', fontWeight: '800' }}>ارفع الكشف بعد التعبئة</Text></TouchableOpacity>
          </View>
        )}
        {msg && <Text style={{ textAlign: 'right', color: msg.ok ? '#0f766e' : '#b91c1c', marginTop: 8, fontWeight: '700' }} testID="stc-staff-msg">{msg.text}</Text>}
        {(msg?.errors || []).map((x, i) => <Text key={i} style={[p, { color: '#b45309' }]}>• {x}</Text>)}
      </View>

      {edit && (
        <View style={[card, { borderColor: '#1565c0' }]} testID="stc-staff-edit">
          <Text style={{ textAlign: 'right', fontWeight: '800', color: '#1a2540', marginBottom: 8 }}>{edit.full_name} — {edit.category_ar}</Text>
          <View style={{ flexDirection: 'row-reverse', gap: 10, flexWrap: 'wrap' }}>
            {d.fields.map((f) => f.options ? (
              <PickerField key={f.key} label={f.label} options={f.options.map((o) => ({ id: o, name: o }))} value={form[f.key] || ''} onChange={(v) => setForm({ ...form, [f.key]: v })} testID={`stc-staff-f-${f.key}`} allLabel="غير محدد" maxWidth={230} />
            ) : (
              <View key={f.key} style={{ minWidth: 210, flex: 1, maxWidth: 260 }}>
                <Text style={{ textAlign: 'right', fontSize: 12, color: '#475569', marginBottom: 4, fontWeight: '700' }}>{f.label}</Text>
                <TextInput value={form[f.key] || ''} onChangeText={(v) => setForm({ ...form, [f.key]: v })} testID={`stc-staff-f-${f.key}`} style={{ borderWidth: 1, borderColor: '#dbe2ea', borderRadius: 8, padding: 8, textAlign: 'right' }} />
              </View>
            ))}
          </View>
          <View style={{ flexDirection: 'row-reverse', gap: 10, marginTop: 12 }}>
            <TouchableOpacity onPress={save} disabled={busy} style={[pill, { borderColor: '#0f766e', backgroundColor: '#0f766e' }]} testID="stc-staff-save-btn"><Text style={{ color: '#fff', fontWeight: '800' }}>حفظ</Text></TouchableOpacity>
            <TouchableOpacity onPress={() => setEdit(null)} style={[pill, { borderColor: '#64748b' }]} testID="stc-staff-cancel-btn"><Text style={{ color: '#64748b', fontWeight: '800' }}>إلغاء</Text></TouchableOpacity>
          </View>
        </View>
      )}

      <View style={card}>
        <View style={{ flexDirection: 'row-reverse', gap: 10, flexWrap: 'wrap', alignItems: 'flex-end' }}>
          <PickerField label="الفئة" options={cats.map((c) => ({ id: c, name: c }))} value={cat} onChange={setCat} testID="stc-staff-cat" allLabel="كل الفئات" maxWidth={200} />
          <PickerField label="الكلية / الوحدة الإدارية" options={units.map((c) => ({ id: c, name: c }))} value={unit} onChange={setUnit} testID="stc-staff-unit" allLabel="الكل" maxWidth={280} />
          <View style={{ flex: 1, minWidth: 220 }}>
            <TextInput value={q} onChangeText={setQ} placeholder="بحث بالاسم أو الرقم الوظيفي" testID="stc-staff-search" style={{ borderWidth: 1, borderColor: '#dbe2ea', borderRadius: 8, padding: 9, textAlign: 'right' }} />
          </View>
        </View>
        <Text style={[p, { marginTop: 8 }]}>{rows.length} موظفاً في {groups.length} مجموعة — اضغط على المجموعة لعرض أسمائها.</Text>
      </View>
      {groups.map(([g, list]) => {
        const isOpen = !!q || openG === g; const missing = list.filter((e) => !e.qualification_level || (e.category === 'academic' && (!e.academic_title || !e.affiliation || !e.job_status))).length;
        return (
          <View key={g} style={{ backgroundColor: '#fff', borderRadius: 12, marginBottom: 10, borderWidth: 1, borderColor: isOpen ? '#1565c0' : '#e2e8f0', overflow: 'hidden' }} testID={`stc-staff-group-${g}`}>
            <TouchableOpacity onPress={() => setOpenG(openG === g ? '' : g)} style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 10, paddingVertical: 12, paddingHorizontal: 16, backgroundColor: isOpen ? '#eff6ff' : '#fff' }} testID={`stc-staff-group-toggle-${g}`}>
              <Text style={{ flex: 1, textAlign: 'right', fontWeight: '800', color: '#1a2540', fontSize: 14 }}>{g}</Text>
              <Text style={{ color: missing ? '#b45309' : '#0f766e', fontSize: 12.5, fontWeight: '700' }}>{list.length} موظفاً{missing ? ` · ${missing} ناقص البيانات` : ' · مكتمل'}</Text>
              <Ionicons name={isOpen ? 'chevron-up' : 'chevron-back'} size={18} color="#64748b" />
            </TouchableOpacity>
            {isOpen && <View style={{ paddingHorizontal: 16, paddingBottom: 8 }}>
              {list.map((e) => (
                <TouchableOpacity key={e.id} onPress={() => d.can_manage && open(e)} style={{ borderTopWidth: 1, borderTopColor: '#eef2f7', paddingVertical: 9 }} testID={`stc-staff-row-${e.employee_no}`}>
                  <Text style={{ textAlign: 'right', fontWeight: '800', color: '#1a2540', fontSize: 13.5 }}>{e.full_name} <Text style={{ color: '#64748b', fontWeight: '400' }}>({e.employee_no}) · {e.category_ar} · {e.contract}</Text></Text>
                  <Text style={[p, { color: e.qualification_level ? '#0f766e' : '#b45309' }]}>
                    {e.qualification_level || 'المؤهل غير مسجَّل'}{e.category === 'academic' ? ` · ${e.academic_title || 'اللقب غير مسجَّل'} · ${e.affiliation || 'الانتماء غير مسجَّل'} · ${e.job_status || 'الحالة غير مسجَّلة'}` : ''}
                  </Text>
                </TouchableOpacity>
              ))}
            </View>}
          </View>
        );
      })}
    </View>
  );
};
