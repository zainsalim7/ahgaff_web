import React, { useEffect, useState } from 'react';
import { View, Text, TextInput, TouchableOpacity, Platform, ActivityIndicator } from 'react-native';
import api from '../../services/api';
import { ModalShell, downloadBlob } from '../results/resultsUi';
import { Btn, Msg, Badge, rc } from './rcUi';

type P = { department_id: string; level: string; semester_id: string };
const errOf = (e: any, d: string) => e?.response?.data?.detail || d;

/** 🚫 اختيار المقررات المستثناة من النتيجة كلياً (كل الأدوار والمعدل والملخصات والاعتماد) */
export const RcExcludedCourses = ({ params, onClose, onDone }: { params: P; onClose: () => void; onDone: () => void }) => {
  const [d, setD] = useState<any>(null); const [sel, setSel] = useState<string[]>([]); const [msg, setMsg] = useState<any>(null); const [busy, setBusy] = useState(false);
  useEffect(() => { api.get('/rc/level-excluded', { params }).then((r) => { setD(r.data); setSel(r.data.courses.filter((c: any) => c.excluded).flatMap((c: any) => c.ids)); })
    .catch((e) => setMsg({ ok: false, text: errOf(e, 'تعذر الجلب') })); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const save = async () => {
    setBusy(true);
    try { const r = await api.put('/rc/level-excluded', { ...params, course_ids: sel }); setMsg({ ok: true, text: r.data.message }); onDone(); } catch (e) { setMsg({ ok: false, text: errOf(e, 'فشل الحفظ') }); }
    setBusy(false);
  };
  return (
    <ModalShell title="المقررات المستثناة من النتيجة" icon="remove-circle-outline" onClose={onClose} testID="rc-excl-modal">
      <Text style={[rc.td, { color: '#475569', marginBottom: 8 }]}>المقرر المستثنى لا يظهر في كشف المستوى بكل أدواره، ولا يُحسب في الساعات أو المعدل أو قرار الإعادة والفصل أو الملخصات أو الاعتماد. تبقى درجاته محفوظة في كشف المقرر نفسه، ويمكن إعادته في أي وقت.</Text>
      <Msg m={msg} testID="rc-excl-msg" />
      {!d ? <ActivityIndicator /> : d.courses.map((c: any) => { const on = c.ids.some((x: string) => sel.includes(x)); return (
        <TouchableOpacity key={c.id} onPress={() => setSel(on ? sel.filter((x) => !c.ids.includes(x)) : [...sel, ...c.ids])} style={[rc.tr, { backgroundColor: on ? '#fef2f2' : undefined }]} testID={`rc-excl-course-${c.id}`}>
          <Text style={{ width: 26, fontSize: 16 }}>{on ? '☑' : '☐'}</Text>
          <Text style={[rc.td, { flex: 1, fontWeight: '700', color: on ? '#b91c1c' : '#1a2540' }]}>{c.name}{c.sections.length > 1 ? ` · ${c.sections.length} شُعب: ${c.sections.join('، ')}` : c.sections[0] ? ` · شعبة ${c.sections[0]}` : ''} <Text style={{ color: '#94a3b8', fontWeight: '400' }}>{c.code}</Text></Text>
          {on && <Badge text="مستثنى" color="#b91c1c" />}
        </TouchableOpacity>); })}
      {!!d && <View style={{ marginTop: 10 }}><Btn icon="save-outline" label={busy ? 'جارٍ الحفظ…' : `حفظ (${d.courses.filter((c: any) => c.ids.some((x: string) => sel.includes(x))).length} مستثنى)`} color="#b91c1c" onPress={save} disabled={busy} testID="rc-excl-save-btn" /></View>}
    </ModalShell>
  );
};

/** 📜 نتيجة سابقة لمقرر غير مسجّل فيه الطالب هذا الفصل (نجح فيه سابقاً) */
export const RcPriorEdit = ({ params, ctx, onClose, onDone }: { params: P; ctx: { student_db_id: string; name: string; course_id: string; course: string; cur?: any }; onClose: () => void; onDone: () => void }) => {
  const [cw, setCw] = useState(String(ctx.cur?.coursework ?? '')); const [ex, setEx] = useState(String(ctx.cur?.exam ?? '')); const [note, setNote] = useState(ctx.cur?.note || '');
  const [msg, setMsg] = useState<any>(null);
  const body = { ...params, student_db_id: ctx.student_db_id, course_id: ctx.course_id };
  const save = async () => { try { await api.put('/rc/prior-results', { ...body, coursework: cw, exam: ex, note }); onDone(); onClose(); } catch (e) { setMsg({ ok: false, text: errOf(e, 'فشل الحفظ') }); } };
  const del = async () => { if (!window.confirm('حذف النتيجة السابقة؟')) return; try { await api.delete('/rc/prior-results', { params: body }); onDone(); onClose(); } catch (e) { setMsg({ ok: false, text: errOf(e, 'فشل الحذف') }); } };
  const F = (l: string, v: string, set: (x: string) => void, id: string, w = 90) => (
    <View style={{ marginBottom: 8 }}><Text style={rc.th}>{l}</Text><TextInput value={v} onChangeText={set} style={[rc.input, { width: w, textAlign: 'center' }]} testID={id} /></View>);
  return (
    <ModalShell title="نتيجة سابقة" icon="time-outline" onClose={onClose} testID="rc-prior-modal">
      <Text style={[rc.td, { fontWeight: '800', marginBottom: 6 }]}>{ctx.name} · {ctx.course}</Text>
      <Text style={[rc.td, { color: '#475569', marginBottom: 10 }]}>للطالب غير المسجّل في المقرر هذا الفصل وقد نجح فيه سابقاً. تُحسب في ساعات ومعدل هذا الفصل وتظهر بعلامة «س».</Text>
      <View style={{ flexDirection: 'row-reverse', gap: 12, flexWrap: 'wrap' }}>
        {F('السعي', cw, setCw, 'rc-prior-cw')}{F('الامتحان', ex, setEx, 'rc-prior-exam')}{F('ملاحظة (مثلاً: الفصل الأول 2024/2025)', note, setNote, 'rc-prior-note', 240)}
      </View>
      <Msg m={msg} testID="rc-prior-msg" />
      <View style={{ flexDirection: 'row-reverse', gap: 8 }}>
        <Btn icon="save-outline" label="حفظ" color="#0f766e" onPress={save} testID="rc-prior-save-btn" />
        {!!ctx.cur && <Btn icon="trash-outline" label="حذف" color="#b91c1c" outline onPress={del} testID="rc-prior-del-btn" />}
      </View>
    </ModalShell>
  );
};

const PriorAuto = ({ params, onDone }: { params: P; onDone: () => void }) => {
  const [d, setD] = useState<any>(null); const [msg, setMsg] = useState<any>(null); const [busy, setBusy] = useState(false);
  const run = async (commit: boolean) => {
    setBusy(true); setMsg(null);
    try { const r = await api.post('/rc/prior-results/auto', { ...params, commit }); if (commit) { setMsg({ ok: true, text: r.data.message }); setD(null); onDone(); } else setD(r.data); }
    catch (e) { setMsg({ ok: false, text: errOf(e, 'فشل البحث') }); }
    setBusy(false);
  };
  const C: Record<string, string> = { ok: '#2e7d32', exists: '#64748b', rejected: '#c62828' };
  return (
    <View style={{ borderWidth: 1, borderColor: '#bbf7d0', backgroundColor: '#f0fdf4', borderRadius: 10, padding: 10, marginBottom: 12 }} testID="rc-prior-auto">
      <Text style={[rc.td, { fontWeight: '800', marginBottom: 4 }]}>🔎 بحث تلقائي في الفصول السابقة المعتمدة والمنشورة</Text>
      <Text style={[rc.td, { color: '#475569', marginBottom: 8 }]}>لكل خانة غير مسجّل فيها: يبحث عن نفس المقرر (نفس مقرر الخطة أو الرمز) في فصل سابق منشور نجح فيه الطالب، ويأخذ السعي والامتحان من كشفه. لا يستبدل ما أُدخل يدوياً.</Text>
      <Msg m={msg} testID="rc-prior-auto-msg" />
      {!d ? <Btn icon="search-outline" label={busy ? 'جارٍ البحث…' : 'ابحث'} color="#15803d" onPress={() => run(false)} disabled={busy} testID="rc-prior-auto-btn" /> : (
        <View>
          <Text style={[rc.td, { fontWeight: '800', marginBottom: 6 }]} testID="rc-prior-auto-counts">وُجد: {d.counts.ok} · مُدخلة سابقاً: {d.counts.exists} · مرفوض: {d.counts.rejected} · لم يُعثر على نتيجة لـ {d.not_found} خانة</Text>
          <Btn icon="checkmark-done" label={`حفظ ${d.counts.ok} نتيجة`} color="#2e7d32" onPress={() => run(true)} disabled={!d.counts.ok || busy} testID="rc-prior-auto-commit-btn" />
          {d.rows.map((x: any, i: number) => (
            <View key={i} style={rc.tr}>
              <Text style={[rc.td, { flex: 2 }]} numberOfLines={1}>{x.name}</Text><Text style={[rc.td, { flex: 2 }]} numberOfLines={1}>{x.course}</Text>
              <Text style={[rc.td, { flex: 1 }]}>{x.coursework} + {x.exam} = {x.total}</Text><Text style={[rc.td, { flex: 2, color: '#64748b' }]} numberOfLines={1}>{x.from}</Text>
              <View style={{ flex: 2 }}><Badge text={x.reason || 'يُحفظ'} color={C[x.status]} /></View>
            </View>))}
        </View>)}
    </View>
  );
};

export const RcPriorImport = ({ params, onClose, onDone }: { params: P; onClose: () => void; onDone: () => void }) => {
  const [file, setFile] = useState<File | null>(null); const [prev, setPrev] = useState<any>(null); const [msg, setMsg] = useState<any>(null);
  const send = async (commit: boolean) => {
    if (!file) return;
    const fd = new FormData(); fd.append('file', file); Object.entries(params).forEach(([k, v]) => fd.append(k, String(v))); fd.append('commit', commit ? 'true' : 'false');
    try { const r = await api.post('/rc/prior-results/import', fd, { headers: { 'Content-Type': 'multipart/form-data' } }); if (commit) { setMsg({ ok: true, text: r.data.message }); setPrev(null); onDone(); } else setPrev(r.data); }
    catch (e) { setMsg({ ok: false, text: errOf(e, 'فشل الرفع') }); }
  };
  const list = async (fmt: 'xlsx' | 'pdf') => { try { downloadBlob((await api.get('/rc/prior-results/export', { params: { ...params, fmt }, responseType: 'blob' })).data, `قائمة النتائج السابقة م${params.level}.${fmt}`); } catch { setMsg({ ok: false, text: 'فشل التصدير' }); } };
  const tpl = async () => { try { downloadBlob((await api.get('/rc/prior-results/template', { params, responseType: 'blob' })).data, 'نموذج النتائج السابقة.xlsx'); } catch { setMsg({ ok: false, text: 'فشل تنزيل النموذج' }); } };
  return (
    <ModalShell title="رفع النتائج السابقة (مقررات غير مسجّل فيها)" icon="cloud-upload-outline" onClose={onClose} testID="rc-prior-import-modal">
      <Text style={[rc.td, { color: '#475569', marginBottom: 8 }]}>الأعمدة: رقم القيد | المقرر (الرمز أو الاسم) | السعي | الامتحان | ملاحظة. النموذج يُنزَّل جاهزاً بكل خانة غير مسجّل فيها.</Text>
      <View style={{ flexDirection: 'row-reverse', gap: 8, flexWrap: 'wrap', marginBottom: 10 }}>
        <Text style={[rc.th, { alignSelf: 'center' }]}>قائمة كل النتائج السابقة المدخلة (مع من أدخلها):</Text>
        <Btn icon="document-outline" label="PDF" color="#b91c1c" outline onPress={() => list('pdf')} testID="rc-prior-list-pdf" />
        <Btn icon="download-outline" label="Excel" color="#475569" outline onPress={() => list('xlsx')} testID="rc-prior-list-xlsx" />
      </View>
      <PriorAuto params={params} onDone={onDone} />
      <Text style={[rc.td, { fontWeight: '800', marginBottom: 4 }]}>أو الرفع من ملف</Text>
      <Btn icon="download-outline" label="تنزيل النموذج" color="#475569" outline onPress={tpl} testID="rc-prior-template-btn" />
      {Platform.OS === 'web' && (
        <label style={{ display: 'block', margin: '10px 0', padding: 10, border: '1.5px dashed #90caf9', borderRadius: 10, textAlign: 'center', cursor: 'pointer', color: '#1565c0', fontWeight: 700 }} data-testid="rc-prior-file-label">
          {file ? `الملف: ${file.name}` : 'اختر ملف الإكسل'}
          <input type="file" accept=".xlsx,.xls,.csv" style={{ display: 'none' }} data-testid="rc-prior-file-input" onChange={(e: any) => { setFile(e.target.files?.[0] || null); setPrev(null); }} />
        </label>)}
      <Msg m={msg} testID="rc-prior-import-msg" />
      {!prev ? <Btn icon="eye-outline" label="معاينة" color="#1565c0" onPress={() => send(false)} disabled={!file} testID="rc-prior-preview-btn" /> : (
        <View>
          <Text style={[rc.td, { fontWeight: '800', marginBottom: 6 }]} testID="rc-prior-counts">يُحفظ: {prev.counts.ok} · مرفوض: {prev.counts.rejected}</Text>
          <Btn icon="checkmark-done" label="حفظ" color="#2e7d32" onPress={() => send(true)} disabled={!prev.counts.ok} testID="rc-prior-commit-btn" />
          {prev.rows.map((r: any, i: number) => (
            <View key={i} style={rc.tr}>
              <Text style={[rc.td, { flex: 1 }]}>{r.reg_no}</Text><Text style={[rc.td, { flex: 2 }]} numberOfLines={1}>{r.name || '—'}</Text>
              <Text style={[rc.td, { flex: 2 }]} numberOfLines={1}>{r.course}</Text><Text style={[rc.td, { flex: 1 }]}>{r.total || `${r.coursework}+${r.exam}`}</Text>
              <View style={{ flex: 2 }}><Badge text={r.reason || 'يُحفظ'} color={r.status === 'ok' ? '#2e7d32' : '#c62828'} /></View>
            </View>))}
        </View>)}
    </ModalShell>
  );
};
