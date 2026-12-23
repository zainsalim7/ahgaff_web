import React, { useCallback, useEffect, useState } from 'react';
import { View, Text, ScrollView, TouchableOpacity, ActivityIndicator } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { Ionicons } from '@expo/vector-icons';
import api, { facultiesAPI, departmentsAPI } from '../src/services/api';
import { PickerField, Opt, downloadBlob } from '../src/components/results/resultsUi';
import { UploadBatch } from '../src/components/schedule/UploadBatch';

type Item = { id: string; filename: string; status: string; created_at: string; by: string; created: number };
const STATUS: Record<string, string> = { draft: 'مسودة', committing: 'جارٍ الاعتماد', committed: 'معتمدة', rolling_back: 'جارٍ التراجع', rolled_back: 'تم التراجع عنها' };
const card = { backgroundColor: '#fff', borderRadius: 14, padding: 16, marginBottom: 14, borderWidth: 1, borderColor: '#e2e8f0' } as const;
const pill = { borderRadius: 999, paddingVertical: 10, paddingHorizontal: 18, flexDirection: 'row-reverse', gap: 8, alignItems: 'center' } as const;

export default function ScheduleUpload() {
  const [facs, setFacs] = useState<Opt[]>([]); const [deps, setDeps] = useState<any[]>([]);
  const [fac, setFac] = useState(''); const [dep, setDep] = useState(''); const [file, setFile] = useState<any>(null);
  const [list, setList] = useState<Item[]>([]); const [open, setOpen] = useState(''); const [busy, setBusy] = useState(false); const [err, setErr] = useState('');
  useEffect(() => {
    facultiesAPI.getAll().then((r) => { const f = (r.data || []).map((x: any) => ({ id: x.id || x._id, name: x.name })); setFacs(f); if (f.length === 1) setFac(f[0].id); }).catch(() => {});
    departmentsAPI.getAll().then((r) => setDeps(r.data || [])).catch(() => {});
  }, []);
  const loadList = useCallback(() => { if (fac) api.get('/schedule-upload/batches', { params: { faculty_id: fac } }).then((r) => setList(r.data)).catch(() => setList([])); else setList([]); }, [fac]);
  useEffect(() => { loadList(); }, [loadList]);
  const fail = (e: any, m: string) => setErr(typeof e?.response?.data?.detail === 'string' ? e.response.data.detail : m);
  const template = () => {
    setBusy(true); setErr('');
    api.get('/schedule-upload/template', { params: { faculty_id: fac, department_id: dep }, responseType: 'blob' }).then((r) => downloadBlob(r.data, 'نموذج البرنامج الأسبوعي.xlsx'))
      .catch((e) => fail(e, 'تعذر تحميل النموذج')).finally(() => setBusy(false));
  };
  const pick = () => { const i = document.createElement('input'); i.type = 'file'; i.accept = '.xlsx'; i.onchange = (ev: any) => setFile(ev.target.files?.[0] || null); i.click(); };
  const upload = () => {
    const fd = new FormData(); fd.append('file', file); fd.append('faculty_id', fac);
    setBusy(true); setErr('');
    api.post('/schedule-upload/batches', fd, { headers: { 'Content-Type': 'multipart/form-data' } }).then((r) => { setFile(null); setOpen(r.data.id); })
      .catch((e) => fail(e, 'تعذر رفع الملف')).finally(() => setBusy(false));
  };
  const depOpts: Opt[] = deps.filter((x) => x.faculty_id === fac).map((x) => ({ id: x.id || x._id, name: x.name }));
  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: '#f4f6fb' }} edges={['bottom']}>
      <ScrollView style={{ flex: 1 }} contentContainerStyle={{ padding: 20, paddingBottom: 60, maxWidth: 1100, width: '100%', alignSelf: 'center' }}>
        {open ? <UploadBatch id={open} onClose={() => { setOpen(''); loadList(); }} /> : (
          <>
            <View style={card} testID="su-upload-card">
              <Text style={{ textAlign: 'right', fontWeight: '800', color: '#1a2540', fontSize: 16, marginBottom: 6 }}>رفع البرنامج الأسبوعي</Text>
              <Text style={{ textAlign: 'right', color: '#64748b', fontSize: 12.5, lineHeight: 20, marginBottom: 10 }}>
                ارفع ملف Excel فيه ورقة لكل شعبة (الأيام صفوف والفترات أعمدة، وكل خانة: المقرر ثم المدرس ثم القاعة). تُعرض عليك معاينة كاملة، ولا يُكتب شيء في الجدول قبل اعتمادك. لا تُولَّد محاضرات.
              </Text>
              <View style={{ flexDirection: 'row-reverse', gap: 10, flexWrap: 'wrap' }}>
                <PickerField label="الكلية" options={facs} value={fac} onChange={(v) => { setFac(v); setDep(''); }} testID="su-faculty" maxWidth={300} />
                <PickerField label="قسم النموذج (اختياري)" options={depOpts} value={dep} onChange={setDep} testID="su-department" allLabel="كل أقسام الكلية" maxWidth={300} />
              </View>
              <View style={{ flexDirection: 'row-reverse', gap: 10, flexWrap: 'wrap', marginTop: 12, alignItems: 'center' }}>
                <TouchableOpacity onPress={template} disabled={!fac || busy} style={[pill, { borderWidth: 1, borderColor: '#1565c0', opacity: fac ? 1 : 0.45 }]} testID="su-template-btn">
                  <Ionicons name="download-outline" size={16} color="#1565c0" /><Text style={{ color: '#1565c0', fontWeight: '800' }}>حمّل النموذج الفارغ</Text>
                </TouchableOpacity>
                <TouchableOpacity onPress={pick} disabled={busy} style={[pill, { borderWidth: 1, borderStyle: 'dashed', borderColor: '#6d28d9' }]} testID="su-pick-btn">
                  <Ionicons name="attach" size={16} color="#6d28d9" /><Text style={{ color: '#6d28d9', fontWeight: '800' }}>{file ? file.name : 'اختر ملف Excel'}</Text>
                </TouchableOpacity>
                <TouchableOpacity onPress={upload} disabled={!fac || !file || busy} style={[pill, { backgroundColor: '#1a2540', opacity: fac && file ? 1 : 0.45 }]} testID="su-upload-btn">
                  {busy ? <ActivityIndicator color="#fff" size="small" /> : <Ionicons name="cloud-upload-outline" size={16} color="#fff" />}
                  <Text style={{ color: '#fff', fontWeight: '800' }}>ارفع واعرض المعاينة</Text>
                </TouchableOpacity>
              </View>
              {!!err && <Text style={{ color: '#b91c1c', textAlign: 'right', marginTop: 10 }} testID="su-error">{err}</Text>}
            </View>
            {!!fac && (
              <View style={card} testID="su-list-card">
                <Text style={{ textAlign: 'right', fontWeight: '800', color: '#1a2540', fontSize: 15, marginBottom: 6 }}>آخر الملفات المرفوعة</Text>
                {!list.length && <Text style={{ textAlign: 'right', color: '#64748b', fontSize: 12.5 }}>لم يُرفع ملف لهذه الكلية بعد.</Text>}
                {list.map((b) => (
                  <TouchableOpacity key={b.id} onPress={() => setOpen(b.id)} style={{ borderTopWidth: 1, borderTopColor: '#eef2f7', paddingVertical: 10, flexDirection: 'row-reverse', justifyContent: 'space-between', gap: 10 }} testID={`su-list-${b.id}`}>
                    <Text style={{ textAlign: 'right', color: '#1565c0', fontWeight: '700', flex: 1 }}>{b.filename}</Text>
                    <Text style={{ color: '#475569', fontSize: 12.5 }}>{STATUS[b.status] || b.status}{b.created ? ` · ${b.created} خانة` : ''} · {b.by} · {String(b.created_at || '').slice(0, 10)}</Text>
                  </TouchableOpacity>
                ))}
              </View>
            )}
          </>
        )}
      </ScrollView>
    </SafeAreaView>
  );
}
