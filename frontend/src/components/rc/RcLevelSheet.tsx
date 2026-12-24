import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { View, Text, ScrollView, TouchableOpacity, ActivityIndicator, Platform, TextInput } from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import api from '../../services/api';
import { ModalShell, downloadBlob } from '../results/resultsUi';
import { Btn, Msg, Badge, rc } from './rcUi';
import { ScrollBox } from '../ScrollBox';
import { RcExcludedCourses } from './RcLevelExtras';

type Cell = { points: number | null; letter: string | null; weighted: number | null; state: 'pass' | 'second' | 'pending' | 'blocked' | 'exc' | 'failed'; grace?: boolean; zero?: boolean; prior?: boolean; prior_total?: number; prior_note?: string } | null;
type Tot = { points: number | null; units: number; gpa: number | null; label?: string | null; source?: string };
type Row = { student_db_id: string; name: string; reg_no: string; cells: Cell[]; sem: Tot; prev: Tot; cum: Tot };
type R1 = { failed_units: number; units: number; pct: number; decision: 'repeat' | 'dismiss' | null; label: string | null } | null;
type Data = { blank_as_zero?: boolean; pending_courses?: string[]; unmarked_zero_courses?: string[]; zero_cells?: number; r1_counts?: { repeat: number; dismiss: number }; r1_rule?: { repeat_pct: number; dismiss_pct: number }; courses: { id: string; name: string; credits: any }[]; rows: Row[]; missing_credits: string[]; excluded?: { name: string; reg_no: string; level: any; courses: string[] }[] };

const T: Record<string, any> = {
  table: { borderCollapse: 'separate', borderSpacing: 0, direction: 'rtl', fontFamily: 'inherit', minWidth: '100%' },
  g: { fontSize: 12, fontWeight: 800, color: '#1a2540', padding: '6px 4px', borderLeft: '1px solid #e3e7ee', borderBottom: '1px solid #e3e7ee', whiteSpace: 'nowrap', textAlign: 'center' },
  h: { fontSize: 11, fontWeight: 800, color: '#475569', padding: '6px 4px', background: '#f8fafc', borderLeft: '1px solid #eef1f6', borderBottom: '1px solid #e3e7ee', minWidth: 64, textAlign: 'center' },
  c: { fontSize: 12.5, color: '#1a2540', padding: '7px 4px', borderLeft: '1px solid #e9edf3', borderBottom: '1px solid #cfd6e0', textAlign: 'center' },
  stick0: { position: 'sticky', top: 0, zIndex: 3 },
  stick1: { position: 'sticky', top: 30, zIndex: 3 },
};
const SEP = '2px solid #7c8aa0';  // فاصل بين مقرر وآخر
const ZEBRA = '#f1f5fa';
const n = (v: any) => (v === null || v === undefined ? '-' : String(v));
const PrevImport = ({ params, onClose, onDone }: { params: any; onClose: () => void; onDone: () => void }) => {
  const [file, setFile] = useState<File | null>(null);
  const [prev, setPrev] = useState<any>(null);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const send = async (commit: boolean) => {
    if (!file) return;
    const fd = new FormData(); fd.append('file', file); Object.entries(params).forEach(([k, v]) => fd.append(k, String(v))); fd.append('commit', commit ? 'true' : 'false');
    try { const r = await api.post('/rc/prev-totals/import', fd, { headers: { 'Content-Type': 'multipart/form-data' } }); commit ? (setMsg({ ok: true, text: r.data.message }), setPrev(null), onDone()) : setPrev(r.data); }
    catch (e: any) { setMsg({ ok: false, text: e?.response?.data?.detail || 'فشل الرفع' }); }
  };
  return (
    <ModalShell title="رفع التحصيل التراكمي السابق" icon="cloud-upload-outline" onClose={onClose} testID="rc-prev-modal">
      <Text style={[rc.td, { color: '#475569', marginBottom: 8 }]}>نزّل القالب (فيه أرقام قيد وأسماء طلاب المستوى)، عبّئ عمودي النقاط والوحدات ثم ارفعه. السطر الذي تتركه فارغاً لا يُغيَّر. يُقبل أيضاً ملف بثلاثة أعمدة: رقم القيد | النقاط | الوحدات.</Text>
      <View style={{ marginBottom: 8 }}><Btn icon="download-outline" label="تنزيل قالب التعبئة" color="#0f766e" outline testID="rc-prev-template-btn"
        onPress={async () => { try { downloadBlob((await api.get('/rc/prev-totals/template', { params, responseType: 'blob' })).data, `قالب التراكمي السابق م${params.level}.xlsx`); } catch { setMsg({ ok: false, text: 'فشل تنزيل القالب' }); } }} /></View>
      {Platform.OS === 'web' && (
        <label style={{ display: 'block', margin: '6px 0 10px', padding: 10, border: '1.5px dashed #90caf9', borderRadius: 10, textAlign: 'center', cursor: 'pointer', color: '#1565c0', fontWeight: 700 }} data-testid="rc-prev-file-label">
          {file ? `الملف: ${file.name}` : 'اختر ملف الإكسل'}
          <input type="file" accept=".xlsx,.xls,.csv" style={{ display: 'none' }} data-testid="rc-prev-file-input" onChange={(e: any) => { setFile(e.target.files?.[0] || null); setPrev(null); }} />
        </label>
      )}
      <Msg m={msg} testID="rc-prev-msg" />
      {!prev ? <Btn icon="eye-outline" label="معاينة" color="#1565c0" onPress={() => send(false)} disabled={!file} testID="rc-prev-preview-btn" /> : (
        <View>
          <Text style={[rc.td, { fontWeight: '800', marginBottom: 6 }]} testID="rc-prev-counts">يُحفظ: {prev.counts.ok} · مرفوض: {prev.counts.rejected}</Text>
          <Btn icon="checkmark-done" label="اعتماد وحفظ" color="#2e7d32" onPress={() => send(true)} disabled={!prev.counts.ok} testID="rc-prev-commit-btn" />
          {prev.rows.map((r: any, i: number) => (
            <View key={i} style={rc.tr}>
              <Text style={[rc.td, { flex: 1 }]}>{r.reg_no}</Text><Text style={[rc.td, { flex: 2 }]} numberOfLines={1}>{r.name || '—'}</Text>
              <Text style={[rc.td, { flex: 1 }]}>{r.points} / {r.units}</Text>
              <View style={{ flex: 2 }}><Badge text={r.reason || 'يُحفظ'} color={r.status === 'ok' ? '#2e7d32' : '#c62828'} /></View>
            </View>
          ))}
        </View>
      )}
    </ModalShell>
  );
};

const Excluded = ({ items }: { items: NonNullable<Data['excluded']> }) => {
  const [open, setOpen] = useState(false);
  return (
    <View style={{ backgroundColor: '#f8fafc', borderWidth: 1, borderColor: '#e2e8f0', borderRadius: 10, padding: 10, marginBottom: 8 }} testID="rc-level-excluded">
      <TouchableOpacity onPress={() => setOpen(!open)} style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 6 }} testID="rc-level-excluded-toggle">
        <Ionicons name={open ? 'chevron-up' : 'chevron-down'} size={14} color="#475569" />
        <Text style={{ color: '#475569', fontSize: 12.5, fontWeight: '700', textAlign: 'right' }}>{items.length} طالب من مستويات أخرى مسجلون لإعادة مقررات من هذا المستوى — لا يظهرون في كشف المستوى (نتائجهم في كشف كل مقرر)</Text>
      </TouchableOpacity>
      {open && items.map((x, i) => <Text key={i} style={{ fontSize: 12, color: '#64748b', textAlign: 'right', marginTop: 4 }}>{x.name} ({x.reg_no}) — المستوى {x.level ?? '؟'}: {x.courses.join('، ')}</Text>)}
    </View>
  );
};

const ST_ORDER = ['ناجح', 'دور ثانٍ', 'تصفية', 'راسب', 'إعادة', 'فصل', 'غير مكتمل'];
const ST_COL: Record<string, string> = { 'ناجح': '#2e7d32', 'دور ثانٍ': '#ef6c00', 'تصفية': '#b45309', 'راسب': '#c62828', 'إعادة': '#9f1239', 'فصل': '#7f1d1d', 'غير مكتمل': '#64748b' };
const FILLS = ['#FCE4D6', '#DDEBF7', '#E4DFEC', '#E2EFDA', '#FBE2E6', '#D9F2F2', '#FFF2CC', '#EDEDED'];
const ROUND_AR: Record<string, string> = { first: 'الدور الأول', second: 'الدور الثاني', exc: 'التصفية' };
const EMPTY: Record<string, string> = { first: 'لا يوجد مؤهلون للدور الأول في هذا المستوى', second: 'لا يوجد طلاب دور ثانٍ في هذا المستوى', exc: 'لا يوجد طلاب تصفية في هذا المستوى' };

export const RcLevelSheet = ({ departmentId, departmentName, level, semesterId, canImport, onBack, round = 'first', children, tick = 0, onScope }: {
  tick?: number; onScope?: (ids: string[] | null) => void;
  departmentId: string; departmentName: string; level: string; semesterId: string; canImport: boolean; onBack: () => void; round?: 'first' | 'second' | 'exc'; children?: React.ReactNode;
}) => {
  const [d, setD] = useState<Data | null>(null);
  const [err, setErr] = useState('');
  const [imp, setImp] = useState(false);
  const [modal, setModal] = useState<'' | 'excl'>(''); const [q, setQ] = useState('');
  const nq = (x: string) => String(x || '').replace(/[إأآ]/g, 'ا').replace(/ة/g, 'ه').replace(/ى/g, 'ي').toLowerCase().trim();
  const [sts, setSts] = useState<string[]>([]); const [picked, setPicked] = useState<string[]>([]);
  const stOf = (r: any) => r.sem?.label || 'ناجح';
  const counts = useMemo(() => { const m: Record<string, number> = {}; (d?.rows || []).forEach((r) => { const k = stOf(r); m[k] = (m[k] || 0) + 1; }); return m; }, [d]);
  const shown = !d ? [] : d.rows.filter((r) => (!sts.length || sts.includes(stOf(r))) && (!q.trim() || nq(r.name).includes(nq(q)) || String(r.reg_no || '').toLowerCase().includes(q.trim().toLowerCase())));
  const scopeIds = picked.length ? picked : (sts.length || q.trim()) && d ? shown.map((r) => r.student_db_id) : null;
  const scopeKey = scopeIds ? scopeIds.join(',') : '';
  useEffect(() => { onScope?.(scopeIds); return () => onScope?.(null); }, [scopeKey]);
  const allOn = shown.length > 0 && shown.every((r) => picked.includes(r.student_db_id));
  const pick = (id: string) => setPicked(picked.includes(id) ? picked.filter((x) => x !== id) : [...picked, id]);
  const pickAll = () => { const ids = shown.map((r) => r.student_db_id); setPicked(allOn ? picked.filter((x) => !ids.includes(x)) : Array.from(new Set([...picked, ...ids]))); };
  const params = { department_id: departmentId, level, semester_id: semesterId };
  const rp = { ...params, round };
  const load = useCallback(async () => {
    setD(null); setErr(''); try { setD((await api.get('/rc/level-sheet', { params: rp })).data); } catch (e: any) { setErr(e?.response?.data?.detail || 'تعذر جلب الكشف'); }
  }, [departmentId, level, semesterId, round]);
  useEffect(() => { load(); }, [load, tick]);
  const reload = load;
  const exportX = async (fmt: 'xlsx' | 'pdf') => {
    if (scopeIds && !scopeIds.length) { setErr('لا يوجد طلاب في النطاق المحدد للتصدير'); return; }
    try { downloadBlob((scopeIds ? await api.post('/rc/level-sheet/export', { ...rp, fmt, student_ids: scopeIds }, { responseType: 'blob' }) : await api.get('/rc/level-sheet/export', { params: { ...rp, fmt }, responseType: 'blob' })).data, `كشف ${ROUND_AR[round]}${scopeIds ? ` (${scopeIds.length} طالب)` : ''} - ${departmentName.trim()} م${level}.${fmt}`); } catch { setErr('فشل التصدير'); }
  };
  return (
    <View testID="rc-level-sheet">
      <View style={[rc.card, { padding: 14, flexDirection: 'row-reverse', alignItems: 'center', gap: 10, flexWrap: 'wrap' }]}>
        <TouchableOpacity onPress={onBack} testID="rc-level-back-btn"><Ionicons name="arrow-forward" size={22} color="#2962ff" /></TouchableOpacity>
        <Text style={{ fontSize: 18, fontWeight: '800', color: '#1a2540' }}>كشف نتيجة {ROUND_AR[round]}{departmentName.trim() ? ` · ${departmentName.trim()}` : ''} · المستوى {level}</Text>
        <View style={{ flex: 1 }} />
        {canImport && round === 'first' && <Btn icon="cloud-upload-outline" label="رفع التراكمي السابق" color="#0f766e" onPress={() => setImp(true)} testID="rc-prev-open-btn" />}
        {canImport && round === 'first' && <Btn icon="remove-circle-outline" label="المقررات المستثناة" color="#b91c1c" outline onPress={() => setModal('excl')} testID="rc-excl-open-btn" />}
        <Btn icon="download-outline" label="تصدير النتيجة Excel" color="#475569" outline onPress={() => exportX('xlsx')} testID="rc-level-export-btn" />
        <Btn icon="document-outline" label="تصدير النتيجة PDF" color="#b91c1c" outline onPress={() => exportX('pdf')} testID="rc-level-export-pdf-btn" />
      </View>
      {children}
      {!!err && <Text style={{ color: '#c62828', textAlign: 'right', marginBottom: 8 }} testID="rc-level-error">{err}</Text>}
      {round === 'first' && !!d?.excluded?.length && <Excluded items={d.excluded} />}
      {!!d?.r1_rule && <Text style={{ textAlign: 'right', marginBottom: 8, fontSize: 12.5, color: '#334155' }} testID="rc-level-r1-summary">
        قرار ما بعد الدور الأول (بنسبة الساعات الراسبة شاملة المحروم بالغياب): أكثر من {d.r1_rule.repeat_pct}% = إعادة · أكثر من {d.r1_rule.dismiss_pct}% = فصل —
        <Text style={{ fontWeight: '800', color: '#e65100' }}> إعادة: {d.r1_counts?.repeat || 0}</Text> · <Text style={{ fontWeight: '800', color: '#b71c1c' }}>فصل: {d.r1_counts?.dismiss || 0}</Text></Text>}
      {!!(d as any)?.excluded_courses?.length && <Text style={{ color: '#b91c1c', textAlign: 'right', marginBottom: 8, fontSize: 12.5, fontWeight: '700' }} testID="rc-level-excl-note">المقررات المستثناة من هذه النتيجة: {(d as any).excluded_courses.join('، ')}</Text>}
      {!!d?.pending_courses?.length && <Text style={{ color: '#c62828', textAlign: 'right', marginBottom: 8, fontSize: 12.5, fontWeight: '700' }} testID="rc-level-pending-note">«غير مكتمل» بسبب خانات لم تُرصد في: {d.pending_courses.join('، ')}{d.blank_as_zero ? ' — لطلاب لم تُرصد لهم أي درجة في هذا الدور' : ' — يمكن تفعيل «احتساب غير المرصود صفراً» من إعدادات اللائحة'}</Text>}
      {!!d?.unmarked_zero_courses?.length && <Text style={{ color: '#b45309', textAlign: 'right', marginBottom: 8, fontSize: 12.5, fontWeight: '700' }} testID="rc-level-unmarked-note">تنبيه: مقررات لم يُرصد امتحانها لأي طالب واحتُسبت صفراً للجميع — تأكد أنها ليست مكررة أو بانتظار الرصد: {d.unmarked_zero_courses.join('، ')}</Text>}
      {!!d?.zero_cells && <Text style={{ color: '#475569', textAlign: 'right', marginBottom: 8, fontSize: 12.5 }} testID="rc-level-zero-note">خانات لم تُرصد واحتُسبت صفراً (علامة «ص»): {d.zero_cells}</Text>}
      {!!d?.missing_credits.length && <Text style={{ color: '#ef6c00', textAlign: 'right', marginBottom: 8 }} testID="rc-level-credits-warn">مقررات بلا وحدات دراسية مسجلة (تُحسب 0): {d.missing_credits.join('، ')}</Text>}
      {!!d?.rows.length && <View style={{ flexDirection: 'row-reverse', flexWrap: 'wrap', gap: 8, marginBottom: 8 }} testID="rc-level-status-cards">
        {ST_ORDER.filter((k) => counts[k]).concat(Object.keys(counts).filter((k) => !ST_ORDER.includes(k))).map((k) => { const on = sts.includes(k), col = ST_COL[k] || '#475569'; return (
          <TouchableOpacity key={k} onPress={() => setSts(on ? sts.filter((x) => x !== k) : [...sts, k])} testID={`rc-level-st-${k}`}
            style={{ minWidth: 110, flexGrow: 1, paddingVertical: 8, paddingHorizontal: 12, borderRadius: 12, borderWidth: 2, borderColor: on ? col : '#eef1f6', backgroundColor: on ? `${col}12` : '#fff' }}>
            <Text style={{ fontSize: 22, fontWeight: '900', color: col, textAlign: 'right' }}>{counts[k]}</Text>
            <Text style={{ fontSize: 12.5, fontWeight: '800', color: '#1a2540', textAlign: 'right' }}>{k}</Text>
          </TouchableOpacity>); })}
      </View>}
      {!!d?.rows.length && <View style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 8, marginBottom: 8, flexWrap: 'wrap' }}>
        <TextInput value={q} onChangeText={setQ} placeholder="بحث باسم الطالب أو رقم القيد" style={[rc.input, { width: 280, textAlign: 'right' }]} testID="rc-level-search" />
        <Text style={{ fontSize: 12.5, color: '#334155', fontWeight: '700' }} testID="rc-level-search-count">المعروض: {shown.length} من {d.rows.length}{sts.length ? ` · ${sts.join(' · ')}` : ''}</Text>
        <Text style={{ fontSize: 12.5, fontWeight: '800', color: scopeIds ? '#1565c0' : '#64748b' }} testID="rc-level-scope">
          التصدير: {picked.length ? `المحدد (${picked.length} طالب)` : scopeIds ? `المعروض (${scopeIds.length} طالب)` : 'كل الطلاب'}</Text>
        {!!picked.length && <TouchableOpacity onPress={() => setPicked([])} testID="rc-level-pick-clear"><Text style={{ fontSize: 12.5, color: '#c62828', fontWeight: '700' }}>إلغاء التحديد</Text></TouchableOpacity>}
        {!!sts.length && <TouchableOpacity onPress={() => setSts([])} testID="rc-level-st-clear"><Text style={{ fontSize: 12.5, color: '#c62828', fontWeight: '700' }}>إلغاء الفلتر</Text></TouchableOpacity>}
      </View>}
      {!d ? <ActivityIndicator style={{ marginTop: 20 }} /> : !d.rows.length ? <Text style={{ textAlign: 'center', color: '#94a3b8', marginVertical: 30 }} testID="rc-level-empty">{EMPTY[round]}</Text> : (
        <View style={[rc.card, { overflow: 'hidden' }]}>
          <ScrollBox testID="rc-level-table">
            <style>{`tr.rcz:hover > td { background: #fff6d6 !important; }`}</style>
            <table style={T.table}>
              <thead>
                <tr>
                  <th style={{ ...T.g, ...T.stick0, background: '#fff', borderLeft: SEP }} colSpan={3} rowSpan={1}></th>
                  {d.courses.map((c, i) => <th key={c.id} colSpan={3} style={{ ...T.g, ...T.stick0, background: FILLS[i % FILLS.length], borderLeft: SEP }}>{c.name} · {c.credits || '-'} و</th>)}
                  {['التحصيل الفصلي الحالي', 'التحصيل التراكمي السابق', 'التحصيل التراكمي الحالي'].map((x) => <th key={x} colSpan={3} style={{ ...T.g, ...T.stick0, background: '#fff7e0', borderLeft: SEP }}>{x}</th>)}
                </tr>
                <tr>
                  <th style={{ ...T.h, ...T.stick1, width: 56, whiteSpace: 'nowrap' }}><input type="checkbox" checked={allOn} onChange={pickAll} title="تحديد كل المعروض" data-testid="rc-level-pick-all" style={{ verticalAlign: 'middle', marginLeft: 4 }} />#</th>
                  <th style={{ ...T.h, ...T.stick1, minWidth: 200, right: 0 }}>الاسم</th>
                  <th style={{ ...T.h, ...T.stick1, minWidth: 80, borderLeft: SEP }}>رقم القيد</th>
                  {d.courses.map((c, i) => { const bg = { background: FILLS[i % FILLS.length] }; return <React.Fragment key={c.id}><th style={{ ...T.h, ...T.stick1, ...bg }}>المعدل بالنقاط</th><th style={{ ...T.h, ...T.stick1, ...bg }}>التقدير</th><th style={{ ...T.h, ...T.stick1, ...bg, borderLeft: SEP }}>النقاط المرجحة</th></React.Fragment>; })}
                  {['المعدل الفصلي', 'المعدل السابق', 'المعدل التراكمي'].map((x) => <React.Fragment key={x}><th style={{ ...T.h, ...T.stick1 }}>مجموع النقاط المرجحة</th><th style={{ ...T.h, ...T.stick1 }}>مجموع الوحدات</th><th style={{ ...T.h, ...T.stick1, borderLeft: SEP }}>{x}</th></React.Fragment>)}
                </tr>
              </thead>
              <tbody>
                {shown.map((r, i) => (
                  <tr key={r.student_db_id} className="rcz" style={{ background: i % 2 ? ZEBRA : '#fff' }} data-testid={`rc-level-row-${r.student_db_id}`}>
                    <td style={{ ...T.c, color: '#94a3b8', whiteSpace: 'nowrap' }}><input type="checkbox" checked={picked.includes(r.student_db_id)} onChange={() => pick(r.student_db_id)} data-testid={`rc-level-pick-${r.student_db_id}`} style={{ verticalAlign: 'middle', marginLeft: 4 }} />{i + 1}</td>
                    <td style={{ ...T.c, textAlign: 'right', fontWeight: 700, whiteSpace: 'nowrap', position: 'sticky', right: 0, background: i % 2 ? ZEBRA : '#fff', zIndex: 1 }}>{r.name}{(r as any).repeat ? <span style={{ color: '#b45309', fontSize: 10.5, fontWeight: 800 }} data-testid={`rc-repeat-${r.student_db_id}`}> · معيد</span> : null}</td>
                    <td style={{ ...T.c, color: '#475569', whiteSpace: 'nowrap', borderLeft: SEP }} data-testid={`rc-level-reg-${r.student_db_id}`}>{r.reg_no}</td>
                    {r.cells.map((c, j) => (
                      <React.Fragment key={j}>
                        <td style={{ ...T.c, color: '#c2410c', fontWeight: 800 }}>{!c || c.state === 'pending' ? '' : n(c.points)}</td>
                        <td style={{ ...T.c, fontWeight: 800, color: c && c.state !== 'pass' ? '#c62828' : '#1a2540', background: c?.prior ? '#ecfdf5' : undefined }}
                          title={c?.prior ? `نتيجة سابقة: ${c.prior_total}${c.prior_note ? ` · ${c.prior_note}` : ''}` : c?.zero ? 'لم تُرصد — احتُسبت صفراً' : c?.grace ? 'بدرجات رأفة' : !c ? 'غير مسجّل في المقرر هذا الفصل' : undefined}
                          data-testid={`rc-level-cell-${r.student_db_id}-${j}`}>
                          {c?.letter || ''}{c?.grace ? <sup style={{ color: '#3730a3', fontSize: 9 }}> ر</sup> : null}{c?.prior ? <sup style={{ color: '#047857', fontSize: 9 }}> س</sup> : null}{c?.zero ? <sup style={{ color: '#64748b', fontSize: 9 }}> ص</sup> : null}</td>
                        <td style={{ ...T.c, borderLeft: SEP }}>{!c || c.state === 'pending' ? '' : n(c.weighted)}</td>
                      </React.Fragment>
                    ))}
                    {[r.sem, r.prev, r.cum].map((t, k) => (
                      <React.Fragment key={k}>
                        <td style={T.c}>{n(t.points)}</td><td style={T.c}>{n(t.units)}</td>
                        <td style={{ ...T.c, fontWeight: 800, color: t.label ? '#c62828' : '#1565c0', borderLeft: SEP }}>{t.label || n(t.gpa)}</td>
                      </React.Fragment>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </ScrollBox>
        </View>
      )}
      <Text style={{ fontSize: 11.5, color: '#64748b', textAlign: 'right' }}>المعدل بالنقاط = المجموع ÷ 20 · أ ≥ 4.5 · ب ≥ 4 · ج ≥ 3.25 · د ≥ 2.5 · هـ أقل · {round === 'first' ? 'يظهر هنا المؤهلون للدور الأول (بالغياب والسعي). خانة المقرر تُظهر التقدير فقط («هـ» لغير الناجح)، والقرار (دور ثان · فصل · إعادة) يظهر في عمود النتيجة آخر الكشف.' : round === 'second' ? 'يظهر هنا من له مقرر في الدور الثاني فقط، مع نقاط مقرراته الناجحة من الدور الأول ونتيجة الدور الثاني. خانة المقرر تُظهر التقدير فقط («هـ» لغير الناجح)، والقرار (تصفية · راسب · فصل · إعادة) يظهر في عمود النتيجة آخر الكشف.' : 'يظهر هنا من له مقرر في دور التصفية فقط.'} التراكمي السابق من الملف المرفوع، وإلا من الفصول المعتمدة في النظام. «س» = نتيجة سابقة لمقرر غير مسجّل فيه هذا الفصل (تُحسب في الساعات والمعدل).</Text>
      {imp && <PrevImport params={params} onClose={() => setImp(false)} onDone={load} />}
      {modal === 'excl' && <RcExcludedCourses params={params} onClose={() => setModal('')} onDone={reload} />}

    </View>
  );
};
