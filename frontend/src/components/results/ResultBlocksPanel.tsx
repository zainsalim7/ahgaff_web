import React, { useCallback, useEffect, useState } from 'react';
import { View, Text, TextInput, TouchableOpacity, ActivityIndicator, Platform } from 'react-native';
import api from '../../services/api';
import { rs } from './resultsUi';
import { BlocksSettings } from './ResultBlocksSettings';

export type BItem = { student_db_id: string; name: string; reg_no: string; department: string; level: any; status: string; in_feed: boolean; arrears_months: number | null;
  manual: boolean; lifted: boolean; state: string; blocked: boolean; by_name: string; notified_at: string | null; notified_count: number };
export type BData = { enabled: boolean; feed_enabled: boolean; manual_enabled: boolean; months: number; message: string; manual_message: string; notify_message: string; items: BItem[]; total: number; pages: number; statuses: string[]; options?: { faculties: { id: string; name: string }[]; departments: { id: string; name: string; faculty_id: string }[]; levels: string[] };
  counts: { total: number; blocked: number; lifted: number; feed: number; manual: number }; stale: boolean; stale_hours: number; can_manage: boolean; can_settings: boolean; can_key: boolean; key_configured: boolean; feed_url: string; key_set_at: string | null; key_set_by_name: string;
  last_sync: { at: string; hours_ago: number; received: number; matched: number; over_limit: number; unmatched: string[]; unmatched_count: number; by_name?: string } | null };

export const ST_AR: Record<string, string> = { active: 'مستمر', graduated: 'متخرج', repeat: 'إعادة', expelled: 'مفصول', dismissed: 'مفصول', frozen: 'مجمَّد', inactive: 'غير نشط', suspended: 'موقوف', withdrawn: 'منسحب', transferred: 'منقول' };
const inp: any = { borderWidth: 1, borderColor: '#d7dce5', borderRadius: 8, paddingHorizontal: 10, paddingVertical: 8, fontSize: 13, textAlign: 'right', backgroundColor: '#fff' };
const sel: any = { height: 36, border: '1px solid #d7dce5', borderRadius: 8, padding: '0 8px', fontSize: 13, direction: 'rtl', background: '#fff', fontFamily: 'inherit' };
const red = { backgroundColor: '#ffebee', borderColor: '#ffcdd2' };
const EMPTY = { q: '', state: 'blocked', source: '', status: '', months_min: '', faculty_id: '', department_id: '', level: '' };
const arrears = (i: BItem) => !i.in_feed ? '—' : !i.arrears_months ? 'لا متأخرات' : i.arrears_months === 1 ? 'شهر' : i.arrears_months === 2 ? 'شهران' : `${i.arrears_months} أشهر`;
const stateOf = (i: BItem, on: boolean) => i.lifted ? ['مرفوع عنه', '#2e7d32'] : !on ? ['الحجب معطّل', '#64748b'] : i.state === 'manual' ? ['محجوب — من الإدارة', '#b91c1c']
  : i.state === 'arrears' ? ['محجوب — متأخرات', '#b91c1c'] : i.state === 'arrears_off' ? ['متأخرات — حجب الوافدين مرفوع', '#b45309'] : i.state === 'manual_off' ? ['من الإدارة — الحجب مرفوع', '#b45309'] : i.state === 'exempt' ? ['خريج — لا يُحجب', '#1565c0'] : ['غير محجوب', '#64748b'];

const Act = ({ label, color, onPress, testID, disabled }: { label: string; color: string; onPress: () => void; testID: string; disabled?: boolean }) => (
  <TouchableOpacity style={[rs.btn, { backgroundColor: color, opacity: disabled ? 0.45 : 1, paddingVertical: 7 }]} onPress={onPress} disabled={disabled} testID={testID}><Text style={rs.btnTxt}>{label}</Text></TouchableOpacity>
);

const Row = ({ i, on, picked, onPick, onAct, canManage, prefix }: { i: BItem; on: boolean; picked?: boolean; onPick?: () => void; onAct: (a: string, ids: string[]) => void; canManage: boolean; prefix: string }) => {
  const [txt, color] = stateOf(i, on);
  return (
    <View style={[rs.card, { flexDirection: 'row-reverse', alignItems: 'center', gap: 10, flexWrap: 'wrap', paddingVertical: 10, marginBottom: 6 }]} testID={`${prefix}-item-${i.student_db_id}`}>
      {onPick && canManage && <input type="checkbox" checked={!!picked} onChange={onPick} data-testid={`${prefix}-pick-${i.student_db_id}`} style={{ width: 17, height: 17 }} />}
      <View style={{ flex: 1, minWidth: 220 }}>
        <Text style={rs.title}>{i.name || '—'} · {i.reg_no}</Text>
        <Text style={{ color: '#94a3b8', fontSize: 11.5, textAlign: 'right' }}>{i.department}{i.level ? ` · المستوى ${i.level}` : ''} · {ST_AR[i.status] || i.status} · {i.in_feed ? 'من الوافدين' : 'أُضيف من الموقع'}
          {i.manual && i.in_feed ? ' · مطلوب من الإدارة أيضاً' : ''}{(i.manual || i.lifted) && i.by_name ? ` · ${i.by_name}` : ''}</Text>
        {!!i.notified_at && <Text style={{ color: '#1565c0', fontSize: 11.5, textAlign: 'right' }} testID={`${prefix}-notified-${i.student_db_id}`}>أُشعر {i.notified_count > 1 ? `${i.notified_count} مرات، آخرها ` : ''}{new Date(i.notified_at).toLocaleString('ar-EG')}</Text>}
      </View>
      <Text style={{ fontSize: 12.5, fontWeight: '700', color: '#475569', minWidth: 90, textAlign: 'center' }} testID={`${prefix}-arrears-${i.student_db_id}`}>{arrears(i)}</Text>
      <Text style={{ fontSize: 12.5, fontWeight: '800', color, minWidth: 130, textAlign: 'center' }} testID={`${prefix}-state-${i.student_db_id}`}>{txt}</Text>
      {canManage && <View style={{ flexDirection: 'row-reverse', gap: 6 }}>
        {i.blocked || i.state === 'manual_off' || i.state === 'arrears_off' || (!on && !i.lifted && i.state !== 'clear') ? <Act label="رفع الحجب" color="#16a34a" onPress={() => onAct('lift', [i.student_db_id])} testID={`${prefix}-lift-${i.student_db_id}`} />
          : <Act label="حجب" color="#b91c1c" onPress={() => onAct('block', [i.student_db_id])} testID={`${prefix}-block-${i.student_db_id}`} />}
        {(i.lifted || i.manual) && <Act label="تلقائي" color="#64748b" onPress={() => onAct('auto', [i.student_db_id])} testID={`${prefix}-auto-${i.student_db_id}`} />}
      </View>}
    </View>
  );
};

export const ResultBlocksPanel = () => {
  const [d, setD] = useState<BData | null>(null);
  const [f, setF] = useState(EMPTY);
  const [page, setPage] = useState(1);
  const [picked, setPicked] = useState<string[]>([]);
  const [sq, setSq] = useState(''); const [found, setFound] = useState<BItem[] | null>(null);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [showSet, setShowSet] = useState(false);
  const [busy, setBusy] = useState(false);
  const qp = (flt = f) => Object.fromEntries(Object.entries(flt).filter(([, v]) => v !== ''));
  const load = useCallback((pg = 1, flt = f, keep = false) => api.get('/results/blocks', { params: { page: pg, limit: 50, ...qp(flt) } })
    .then((r) => { setD(r.data); setPage(pg); if (!keep) setPicked([]); }).catch((e) => setMsg({ ok: false, text: e?.response?.data?.detail || 'تعذر الجلب' })), [f]);
  useEffect(() => { load(1); }, [f.state, f.source, f.status, f.months_min, f.faculty_id, f.department_id, f.level]); // eslint-disable-line react-hooks/exhaustive-deps
  const search = (q = sq) => (q.trim().length < 2 ? setFound(null) : api.get('/results/blocks/search', { params: { q } }).then((r) => setFound(r.data.items)).catch(() => setFound([])));
  const act = async (action: string, ids: string[]) => {
    setMsg(null);
    try { const r = await api.post('/results/blocks/action', { action, student_db_ids: ids }); setMsg({ ok: true, text: r.data.message }); await load(page); if (found) search(); }
    catch (e: any) { setMsg({ ok: false, text: e?.response?.data?.detail || 'فشلت العملية' }); }
  };
  const notify = async () => {
    if (Platform.OS === 'web' && !window.confirm(`سيُرسل إشعار إلى ${picked.length} طالب بالنص:\n«${d?.notify_message}»\nمتابعة؟`)) return;
    setMsg(null);
    try { const r = await api.post('/results/blocks/notify', { student_db_ids: picked }); setMsg({ ok: true, text: r.data.message }); await load(page); }
    catch (e: any) { setMsg({ ok: false, text: e?.response?.data?.detail || 'فشل الإرسال' }); }
  };
  const syncNow = async () => {
    setMsg(null); setBusy(true);
    try { const r = await api.post('/results/blocks/sync'); setMsg({ ok: true, text: r.data.message }); await load(1); }
    catch (e: any) { setMsg({ ok: false, text: e?.response?.data?.detail || 'فشلت المزامنة — لم يتغير شيء' }); }
    setBusy(false);
  };
  if (!d) return msg ? <Text style={{ color: '#c62828', textAlign: 'right' }} testID="blocks-msg">{msg.text}</Text> : <ActivityIndicator style={{ margin: 20 }} />;
  const ls = d.last_sync;
  const pickAll = async () => { if (picked.length >= d.total) return setPicked([]); const r = await api.get('/results/blocks', { params: { ids_only: true, ...qp() } }); setPicked(r.data.ids); };
  const pick = (id: string) => setPicked(picked.includes(id) ? picked.filter((x) => x !== id) : [...picked, id]);
  return (
    <View testID="result-blocks-panel">
      {!d.key_configured && <View style={[rs.card, red]} testID="blocks-no-secret"><Text style={{ color: '#c62828', textAlign: 'right', fontWeight: '700' }}>مفتاح المزامنة مع نظام الوافدين غير مُدخل — زر المزامنة لن يعمل حتى يدخله مدير النظام من «الإعدادات».</Text></View>}
      {d.stale && <View style={[rs.card, red]} testID="blocks-stale"><Text style={{ color: '#c62828', textAlign: 'right', fontWeight: '700' }}>تنبيه: لم تصل مزامنة منذ أكثر من {d.stale_hours} ساعة — قد يبقى من سدّد محجوباً. اضغط «مزامنة متأخرات التغذية».</Text></View>}
      <View style={[rs.card, { flexDirection: 'row-reverse', alignItems: 'center', gap: 12, flexWrap: 'wrap' }]}>
        <View style={{ flex: 1, minWidth: 260 }}>
          <Text style={rs.title} testID="blocks-last-sync">{ls ? `آخر مزامنة: ${new Date(ls.at).toLocaleString('ar-EG')} (قبل ${ls.hours_ago} ساعة) — وصل ${ls.received} طالب · طابق ${ls.matched}` : 'لم تُجرَ أي مزامنة مع نظام الوافدين بعد'}</Text>
          {!!ls?.unmatched_count && <Text style={{ color: '#c2410c', textAlign: 'right', fontSize: 12.5, marginTop: 4 }} testID="blocks-unmatched">أرقام قيد لم تطابق أي طالب ({ls.unmatched_count}): {ls.unmatched.join('، ')}</Text>}
          <Text style={{ textAlign: 'right', marginTop: 6, fontWeight: '800', color: d.enabled ? '#c62828' : '#64748b' }} testID="blocks-count">
            {d.enabled ? `المحجوبون حالياً: ${d.counts.blocked}${d.feed_enabled && d.manual_enabled ? '' : !d.feed_enabled && !d.manual_enabled ? ' (حجب الوافدين وحجب الإدارة مرفوعان)' : d.feed_enabled ? ' (حجب الإدارة مرفوع — المحجوبون بالمتأخرات فقط)' : ' (حجب الوافدين مرفوع — المحجوبون من الإدارة فقط)'}` : 'الحجب معطّل — لا أحد محجوب'} · مرفوع عنهم: {d.counts.lifted} · من الوافدين: {d.counts.feed} · من الموقع: {d.counts.manual} · حد الحجب: {d.months} {d.months > 2 ? 'أشهر' : d.months === 2 ? 'شهران' : 'شهر'} فأكثر</Text>
        </View>
        {d.can_settings && <Act label={busy ? 'جارٍ المزامنة…' : 'مزامنة متأخرات التغذية'} color="#2962ff" disabled={busy} onPress={syncNow} testID="blocks-sync-btn" />}
        {(d.can_settings || d.can_key) && <Act label={showSet ? 'إخفاء الإعدادات' : 'الإعدادات'} color="#1a2540" onPress={() => setShowSet(!showSet)} testID="blocks-settings-toggle" />}
      </View>
      {showSet && (d.can_settings || d.can_key) && <BlocksSettings d={d} onSaved={(m) => { setMsg(m); load(page); }} />}
      {d.can_manage && <View style={rs.card}>
        <Text style={[rs.title, { marginBottom: 8 }]}>إضافة طالب للحجب من الموقع</Text>
        <View style={{ flexDirection: 'row-reverse', gap: 8, alignItems: 'center' }}>
          <TextInput style={[inp, { flex: 1 }]} placeholder="ابحث بالاسم أو رقم القيد" value={sq} onChangeText={setSq} onSubmitEditing={() => search()} testID="blocks-search-input" />
          <Act label="بحث" color="#2962ff" onPress={() => search()} testID="blocks-search-btn" />
        </View>
        {found && (found.length ? <View style={{ marginTop: 8 }}>{found.map((i) => <Row key={i.student_db_id} i={i} on={d.enabled} onAct={act} canManage prefix="blocks-found" />)}</View>
          : <Text style={{ color: '#94a3b8', textAlign: 'right', marginTop: 8 }} testID="blocks-found-none">لا يوجد طالب مطابق في نطاقك</Text>)}
      </View>}
      {msg && <View style={[rs.card, { backgroundColor: msg.ok ? '#e8f5e9' : '#ffebee' }]} testID="blocks-msg"><Text style={{ color: msg.ok ? '#2e7d32' : '#c62828', textAlign: 'right' }}>{msg.text}</Text></View>}
      <View style={[rs.card, { flexDirection: 'row-reverse', gap: 8, alignItems: 'center', flexWrap: 'wrap' }]}>
        <TextInput style={[inp, { width: 220 }]} placeholder="تصفية بالاسم أو رقم القيد" value={f.q} onChangeText={(q) => setF({ ...f, q })} onSubmitEditing={() => load(1)} testID="blocks-filter-q" />
        <select style={sel} value={f.faculty_id} onChange={(e) => setF({ ...f, faculty_id: e.target.value, department_id: '' })} data-testid="blocks-filter-faculty">
          <option value="">كل الكليات</option>{(d.options?.faculties || []).map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}</select>
        <select style={sel} value={f.department_id} onChange={(e) => setF({ ...f, department_id: e.target.value })} data-testid="blocks-filter-department">
          <option value="">كل الأقسام</option>{(d.options?.departments || []).filter((x) => !f.faculty_id || x.faculty_id === f.faculty_id).map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}</select>
        <select style={sel} value={f.level} onChange={(e) => setF({ ...f, level: e.target.value })} data-testid="blocks-filter-level">
          <option value="">كل المستويات</option>{(d.options?.levels || []).map((x) => <option key={x} value={x}>المستوى {x}</option>)}</select>
        <select style={sel} value={f.state} onChange={(e) => setF({ ...f, state: e.target.value })} data-testid="blocks-filter-state">
          <option value="">الكل (كل حالات الحجب)</option><option value="blocked">محجوب</option><option value="lifted">مرفوع عنه</option><option value="clear">غير محجوب</option></select>
        <select style={sel} value={f.source} onChange={(e) => setF({ ...f, source: e.target.value })} data-testid="blocks-filter-source">
          <option value="">كل المصادر</option><option value="feed">من الوافدين</option><option value="manual">من الموقع</option></select>
        <select style={sel} value={f.status} onChange={(e) => setF({ ...f, status: e.target.value })} data-testid="blocks-filter-status">
          <option value="">كل الحالات الأكاديمية</option>{d.statuses.map((x) => <option key={x} value={x}>{ST_AR[x] || x}</option>)}</select>
        <select style={sel} value={f.months_min} onChange={(e) => setF({ ...f, months_min: e.target.value })} data-testid="blocks-filter-months">
          <option value="">كل المتأخرات</option>{[1, 2, 3, 4, 6].map((n) => <option key={n} value={n}>{n} {n > 2 ? 'أشهر' : n === 2 ? 'شهران' : 'شهر'} فأكثر</option>)}</select>
        <Act label="تصفية" color="#2962ff" onPress={() => load(1)} testID="blocks-filter-btn" />
        <Text style={{ fontSize: 12.5, color: '#64748b' }} testID="blocks-total">{d.total} طالب</Text>
      </View>
      {d.can_manage && !!d.items.length && <View style={{ flexDirection: 'row-reverse', gap: 8, alignItems: 'center', marginBottom: 8, flexWrap: 'wrap' }}>
        <Act label={picked.length >= d.total ? 'إلغاء التحديد' : `تحديد الكل (${d.total})`} color="#475569" onPress={pickAll} testID="blocks-pick-all" />
        {!!picked.length && <Act label="إلغاء التحديد" color="#94a3b8" onPress={() => setPicked([])} testID="blocks-pick-none" />}
        <Text style={{ fontSize: 12.5, color: '#475569', fontWeight: '700' }} testID="blocks-picked-count">المحدد: {picked.length} من {d.total}</Text>
        <Act label="رفع الحجب عن المحدد" color="#16a34a" disabled={!picked.length} onPress={() => act('lift', picked)} testID="blocks-bulk-lift" />
        <Act label="حجب المحدد" color="#b91c1c" disabled={!picked.length} onPress={() => act('block', picked)} testID="blocks-bulk-block" />
        <Act label="إشعار المحدد" color="#1565c0" disabled={!picked.length} onPress={notify} testID="blocks-bulk-notify" />
        <Act label="إعادة المحدد للتلقائي" color="#64748b" disabled={!picked.length} onPress={() => act('auto', picked)} testID="blocks-bulk-auto" />
      </View>}
      {!d.items.length ? <Text style={{ color: '#94a3b8', textAlign: 'right' }} testID="blocks-none">لا يوجد طلاب مطابقون</Text>
        : d.items.map((i) => <Row key={i.student_db_id} i={i} on={d.enabled} picked={picked.includes(i.student_db_id)} onPick={() => pick(i.student_db_id)} onAct={act} canManage={d.can_manage} prefix="blocks" />)}
      {d.pages > 1 && <View style={{ flexDirection: 'row-reverse', gap: 8, justifyContent: 'center', alignItems: 'center', marginTop: 8 }}>
        <Act label="السابق" color="#475569" disabled={page <= 1} onPress={() => load(page - 1, f, true)} testID="blocks-prev" />
        <Text style={{ fontSize: 12.5 }}>{page} / {d.pages}</Text>
        <Act label="التالي" color="#475569" disabled={page >= d.pages} onPress={() => load(page + 1, f, true)} testID="blocks-next" />
      </View>}
    </View>
  );
};
