import React, { useCallback, useEffect, useState } from 'react';
import { View, Text, TextInput, TouchableOpacity, ActivityIndicator } from 'react-native';
import api from '../../services/api';
import { rs } from './resultsUi';

type Item = { student_db_id: string; name: string; reg_no: string; department: string; level: any; in_list: boolean; synced_at: string | null; exempt: boolean; exempt_note: string; exempt_by_name: string };
type Data = { enabled: boolean; months: number; message: string; items: Item[]; blocked_now: number; stale: boolean; stale_hours: number; secret_configured: boolean; can_manage: boolean; can_settings: boolean;
  last_sync: { at: string; hours_ago: number; received: number; blocked: number; unmatched: string[]; unmatched_count: number } | null };

const inp: any = { borderWidth: 1, borderColor: '#d7dce5', borderRadius: 8, paddingHorizontal: 10, paddingVertical: 8, fontSize: 13, textAlign: 'right', backgroundColor: '#fff' };
const warn = { backgroundColor: '#fff7ed', borderColor: '#fed7aa' };

export const ResultBlocksPanel = () => {
  const [d, setD] = useState<Data | null>(null);
  const [form, setForm] = useState({ enabled: true, months: '3', message: '' });
  const [note, setNote] = useState<Record<string, string>>({});
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const load = useCallback(() => api.get('/results/blocks').then((r) => { setD(r.data); setForm({ enabled: r.data.enabled, months: String(r.data.months), message: r.data.message }); })
    .catch((e) => setMsg({ ok: false, text: e?.response?.data?.detail || 'تعذر الجلب' })), []);
  useEffect(() => { load(); }, [load]);
  const call = async (fn: () => Promise<any>) => {
    setMsg(null);
    try { const r = await fn(); setMsg({ ok: true, text: r.data?.message || 'تم' }); load(); } catch (e: any) { setMsg({ ok: false, text: e?.response?.data?.detail || 'فشلت العملية' }); }
  };
  if (!d) return msg ? <Text style={{ color: '#c62828', textAlign: 'right' }} testID="blocks-msg">{msg.text}</Text> : <ActivityIndicator style={{ margin: 20 }} />;
  const ls = d.last_sync;
  return (
    <View testID="result-blocks-panel">
      <View style={[rs.card, warn]}>
        <Text style={rs.hint}>تُحجب نتيجة الطالب الوافد الذي عليه متأخرات تغذية في التطبيق فقط. القائمة تصل تلقائياً من نظام الوافدين وتُستبدل كاملة في كل مزامنة، فيرتفع الحجب عمن سدّد. لا تُحذف ولا تتغير أي نتيجة.</Text>
      </View>
      {!d.secret_configured && <View style={[rs.card, { backgroundColor: '#ffebee', borderColor: '#ffcdd2' }]} testID="blocks-no-secret"><Text style={{ color: '#c62828', textAlign: 'right', fontWeight: '700' }}>مفتاح الربط مع نظام الوافدين غير مضبوط — لن تُقبل أي مزامنة حتى يُضاف.</Text></View>}
      {d.stale && <View style={[rs.card, { backgroundColor: '#ffebee', borderColor: '#ffcdd2' }]} testID="blocks-stale"><Text style={{ color: '#c62828', textAlign: 'right', fontWeight: '700' }}>تنبيه: لم تصل مزامنة منذ أكثر من {d.stale_hours} ساعة — قد يبقى من سدّد محجوباً. راجع نظام الوافدين.</Text></View>}
      <View style={rs.card}>
        <Text style={rs.title} testID="blocks-last-sync">{ls ? `آخر مزامنة: ${new Date(ls.at).toLocaleString('ar-EG')} (قبل ${ls.hours_ago} ساعة) — وصل ${ls.received} · طُبّق ${ls.blocked}` : 'لم تصل أي مزامنة من نظام الوافدين بعد'}</Text>
        {!!ls?.unmatched_count && <Text style={{ color: '#c2410c', textAlign: 'right', fontSize: 12.5, marginTop: 4 }} testID="blocks-unmatched">أرقام قيد لم تطابق أي طالب ({ls.unmatched_count}): {ls.unmatched.join('، ')}</Text>}
        <Text style={{ textAlign: 'right', marginTop: 6, fontWeight: '800', color: d.enabled ? '#c62828' : '#64748b' }} testID="blocks-count">{d.enabled ? `المحجوبون حالياً: ${d.blocked_now}` : 'القاعدة معطّلة — لا أحد محجوب'}</Text>
      </View>
      {d.can_settings && <View style={rs.card}>
        <Text style={[rs.title, { marginBottom: 8 }]}>الإعدادات</Text>
        <View style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 10, flexWrap: 'wrap', marginBottom: 8 }}>
          <TouchableOpacity onPress={() => setForm({ ...form, enabled: !form.enabled })} testID="blocks-enabled-toggle"
            style={{ paddingHorizontal: 14, paddingVertical: 8, borderRadius: 8, backgroundColor: form.enabled ? '#2e7d32' : '#e2e8f0' }}>
            <Text style={{ fontWeight: '800', fontSize: 12.5, color: form.enabled ? '#fff' : '#475569' }}>{form.enabled ? 'الحجب مفعّل' : 'الحجب معطّل'}</Text>
          </TouchableOpacity>
          <Text style={{ fontSize: 12.5, color: '#475569' }}>عدد الأشهر:</Text>
          <TextInput style={[inp, { width: 60, textAlign: 'center' }]} value={form.months} onChangeText={(x) => setForm({ ...form, months: x })} testID="blocks-months" />
        </View>
        <Text style={{ fontSize: 11.5, color: '#64748b', textAlign: 'right', marginBottom: 4 }}>نص الرسالة للطالب — «{'{n}'}» يُستبدل بعدد الأشهر. نظام الوافدين يقرأ عدد الأشهر من هنا عند حساب المتعثرين.</Text>
        <TextInput style={[inp, { minHeight: 56 }]} multiline value={form.message} onChangeText={(x) => setForm({ ...form, message: x })} testID="blocks-message" />
        <TouchableOpacity style={[rs.btn, { backgroundColor: '#2962ff', alignSelf: 'flex-end', marginTop: 10 }]} testID="blocks-save-btn"
          onPress={() => call(() => api.put('/results/blocks/settings', { ...form, months: Number(form.months) }))}>
          <Text style={rs.btnTxt}>حفظ الإعدادات</Text>
        </TouchableOpacity>
      </View>}
      {msg && <View style={[rs.card, { backgroundColor: msg.ok ? '#e8f5e9' : '#ffebee' }]} testID="blocks-msg"><Text style={{ color: msg.ok ? '#2e7d32' : '#c62828', textAlign: 'right' }}>{msg.text}</Text></View>}
      <Text style={[rs.title, { marginVertical: 8 }]}>قائمة الطلاب ({d.items.length})</Text>
      {!d.items.length ? <Text style={{ color: '#94a3b8', textAlign: 'right' }} testID="blocks-none">لا يوجد طلاب في قائمة الحجب</Text> : d.items.map((i) => (
        <View key={i.student_db_id} style={[rs.card, { flexDirection: 'row-reverse', alignItems: 'center', gap: 10, flexWrap: 'wrap' }]} testID={`blocks-item-${i.student_db_id}`}>
          <View style={{ flex: 1, minWidth: 220 }}>
            <Text style={rs.title}>{i.name || '—'} · {i.reg_no}</Text>
            <Text style={{ color: '#94a3b8', fontSize: 11.5, textAlign: 'right' }}>{i.department}{i.level ? ` · المستوى ${i.level}` : ''}{i.in_list ? '' : ' · ليس في قائمة المتعثرين حالياً'}</Text>
            {i.exempt && <Text style={{ color: '#2e7d32', fontSize: 12, textAlign: 'right', fontWeight: '700' }}>مستثنى: {i.exempt_note} — {i.exempt_by_name}</Text>}
          </View>
          {d.can_manage && (i.exempt ? (
            <TouchableOpacity style={[rs.btn, { backgroundColor: '#b91c1c' }]} testID={`blocks-unexempt-${i.student_db_id}`}
              onPress={() => call(() => api.post('/results/blocks/exempt', { student_db_id: i.student_db_id, exempt: false }))}><Text style={rs.btnTxt}>إلغاء الاستثناء</Text></TouchableOpacity>
          ) : (
            <>
              <TextInput style={[inp, { width: 200 }]} placeholder="سبب الاستثناء" value={note[i.student_db_id] || ''} onChangeText={(x) => setNote({ ...note, [i.student_db_id]: x })} testID={`blocks-note-${i.student_db_id}`} />
              <TouchableOpacity style={[rs.btn, { backgroundColor: '#16a34a' }]} testID={`blocks-exempt-${i.student_db_id}`}
                onPress={() => call(() => api.post('/results/blocks/exempt', { student_db_id: i.student_db_id, exempt: true, note: note[i.student_db_id] || '' }))}><Text style={rs.btnTxt}>استثناء</Text></TouchableOpacity>
            </>
          ))}
        </View>
      ))}
    </View>
  );
};
