import React, { useCallback, useEffect, useRef, useState } from 'react';
import { View, Text, TouchableOpacity, ActivityIndicator, Platform } from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import api from '../../services/api';
import { ModalShell, downloadBlob } from '../results/resultsUi';
import { Btn, Msg, Badge, rc, resultColor } from './rcUi';
import { RcPriorImport, RcExcludedCourses } from './RcLevelExtras';
import { ScrollBox } from '../ScrollBox';
import { RcApprovalBar } from './RcWorkflow';
import { RcLevelCheck } from './RcLevelCheck';

type F = 'coursework' | 'first_exam' | 'second_exam' | 'exceptional_exam';
const FIELDS: F[] = ['coursework', 'first_exam', 'second_exam', 'exceptional_exam'];
const SUB: Record<F, string> = { coursework: 'سعي', first_exam: 'دور أول', second_exam: 'دور ثان', exceptional_exam: 'تصفية' };
type Cell = Record<F, any> & { course_id: string; final: any; result: string; eligibility: string; att: string; blocks: Record<F, string | null>; hard?: Record<F, boolean> };
type Row = { student_db_id: string; name: string; reg_no: string; section: string; guest: boolean; home: string; cells: Record<string, Cell> };
type Course = { key: string; name: string; code: string; course_ids: string[]; sections: string[]; locked: boolean; max: Record<F, number>; stages?: Record<string, boolean> };
type Data = { courses: Course[]; rows: Row[]; sections: string[] };

const T: Record<string, any> = {
  table: { borderCollapse: 'separate', borderSpacing: 0, direction: 'rtl', fontFamily: 'inherit', minWidth: '100%' },
  g: { fontSize: 12, fontWeight: 800, color: '#1a2540', padding: '6px 4px', background: '#eef4ff', borderLeft: '2px solid #7c8aa0', borderBottom: '1px solid #e3e7ee', whiteSpace: 'nowrap', textAlign: 'center', position: 'sticky', top: 0, zIndex: 3 },
  h: { fontSize: 11, fontWeight: 800, color: '#475569', padding: '5px 2px', background: '#f8fafc', borderLeft: '1px solid #eef1f6', borderBottom: '1px solid #e3e7ee', textAlign: 'center', position: 'sticky', top: 29, zIndex: 3 },
  c: { fontSize: 12.5, color: '#1a2540', padding: '2px', borderLeft: '1px solid #e9edf3', borderBottom: '1px solid #cfd6e0', textAlign: 'center' },
  inp: { width: 46, padding: '5px 2px', textAlign: 'center', fontSize: 12.5, fontWeight: 700, borderRadius: 6, border: '1px solid #dbe2ea', outline: 'none', fontFamily: 'inherit' },
};
const PRIOR_BG = '#ccfbf1';
// حالة الطالب في المقرر، وعند «كل المقررات» أشد حالاته (نفس ترتيب كشوف الأدوار)
const ST: [string, string, string][] = [['pending', 'غير مكتمل', '#64748b'], ['second', 'دور ثانٍ', '#ef6c00'], ['exc', 'تصفية', '#7c3aed'], ['failed', 'راسب', '#c62828'], ['pass', 'ناجح', '#2e7d32']];
const cellSt = (c?: Cell): string => !c ? '' : c.result === 'ناجح' ? 'pass' : c.result === 'راسب' ? 'failed' : c.result === 'بانتظار الدور الثاني' ? 'second' : c.result === 'بانتظار الدور الاستثنائي' ? 'exc' : 'pending';
const rowSt = (r: Row, keys: string[]) => { const s = new Set(keys.map((k) => cellSt(r.cells[k])).filter(Boolean)); return ST.find(([k]) => s.has(k))?.[0] || ''; };
const R1_COLOR: Record<string, string> = { repeat: '#b45309', dismiss: '#991b1b' };
const Chip = ({ on, label, n, color, onClick, id }: { on: boolean; label: string; n: number; color: string; onClick: () => void; id: string }) => (
  <button onClick={onClick} data-testid={id} style={{ padding: '4px 10px', borderRadius: 999, border: `1px solid ${on ? color : '#dbe2ea'}`, background: on ? color : '#fff', color: on ? '#fff' : color, fontFamily: 'inherit', fontSize: 12.5, fontWeight: 800, cursor: 'pointer' }}>{label} {n}</button>);
const show = (v: any) => (v === null || v === undefined ? '' : String(v));

const MarkInput = ({ cell, sid, f, can, id, onSave, tint = '#fff' }: { cell: Cell; sid: string; f: F; can: boolean; id: string; tint?: string; onSave: (cid: string, sid: string, f: F, v: string) => Promise<string | null> }) => {
  const [v, setV] = useState(show(cell[f]));
  const [state, setState] = useState<'' | 'saving' | 'ok' | 'err'>('');
  const [err, setErr] = useState('');
  useEffect(() => { setV(show(cell[f])); }, [cell, f]);
  const block = cell.blocks[f];
  const off = !can || !!cell.hard?.[f] || (!!block && cell[f] === null);
  const commit = async () => {
    if (v.trim() === show(cell[f])) return;
    setState('saving');
    const e = await onSave(cell.course_id, sid, f, v.trim());
    setErr(e || ''); setState(e ? 'err' : 'ok');
    if (e) setV(show(cell[f]));
    else setTimeout(() => setState(''), 1200);
  };
  const border = state === 'err' ? '#dc2626' : state === 'ok' ? '#16a34a' : state === 'saving' ? '#f59e0b' : '#dbe2ea';
  return (
    <input id={id} value={v} disabled={off} title={err || (off ? block || 'لا تملك صلاحية الرصد' : '')} data-testid={`rc-es-${id}`}
      onChange={(e) => setV(e.target.value)} onBlur={commit}
      onKeyDown={(e) => {
        if (e.key !== 'Enter' && e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return;
        e.preventDefault();
        const [, r, c] = id.split('-'); const step = e.key === 'ArrowUp' ? -1 : 1;
        let nx: HTMLInputElement | null = null;
        for (let k = +r + step; k >= 0; k += step) { const el = document.getElementById(`e-${k}-${c}`) as HTMLInputElement | null; if (!el) break; if (!el.disabled) { nx = el; break; } }
        if (nx) { nx.focus(); nx.select(); } else (e.target as HTMLInputElement).blur();
      }}
      style={{ ...T.inp, borderColor: border, background: off ? '#f1f5f9' : state === 'ok' ? '#f0fdf4' : tint, color: off ? '#94a3b8' : '#1a2540', cursor: off ? 'not-allowed' : 'text' }} />
  );
};

const ImportModal = ({ params, onClose, onDone }: { params: any; onClose: () => void; onDone: () => void }) => {
  const [file, setFile] = useState<File | null>(null);
  const [prev, setPrev] = useState<any>(null);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [treg, setTreg] = useState('');
  const send = async (commit: boolean) => {
    if (!file) return;
    const fd = new FormData(); fd.append('file', file); Object.entries(params).forEach(([k, v]) => fd.append(k, String(v))); fd.append('commit', commit ? 'true' : 'false');
    if (!commit && treg.trim()) fd.append('trace_reg', treg.trim());
    setBusy(true);
    try { const r = await api.post('/rc/entry-sheet/import', fd, { headers: { 'Content-Type': 'multipart/form-data' } }); if (commit) { setMsg({ ok: true, text: r.data.message }); setPrev(null); onDone(); } else setPrev(r.data); }
    catch (e: any) { setMsg({ ok: false, text: e?.response?.data?.detail || 'فشل الرفع' }); } finally { setBusy(false); }
  };
  const s = prev?.stats;
  return (
    <ModalShell title="استيراد كشف الرصد من Excel" icon="cloud-upload-outline" onClose={onClose} testID="rc-es-import-modal">
      <Text style={[rc.td, { color: '#475569', marginBottom: 8 }]}>نفس شكل ملف «تصدير Excel»: صف أسماء المقررات ثم صف (سعي · دور أول · دور ثان · دور تصفية · مجموع)، وعمود رقم القيد. تُقرأ ورقة «السعي والأدوار» إن وُجدت. الخانات الفارغة وعمود المجموع لا تُقرأ ولا تمسح شيئاً. درجات الطالب غير المسجّل في المقرر هذا الفصل تُحفظ كدرجات سابقة (تظهر بالأخضر). الدرجة المختلفة عن المرصود سابقاً تُكتب فوقه بعد أن تراجع قائمة الاختلافات وتؤكد.</Text>
      {Platform.OS === 'web' && (
        <label style={{ display: 'block', margin: '6px 0 10px', padding: 10, border: '1.5px dashed #90caf9', borderRadius: 10, textAlign: 'center', cursor: 'pointer', color: '#1565c0', fontWeight: 700 }} data-testid="rc-es-file-label">
          {file ? `الملف: ${file.name}` : 'اختر ملف الإكسل'}
          <input type="file" accept=".xlsx,.xls" style={{ display: 'none' }} data-testid="rc-es-file-input" onChange={(e: any) => { setFile(e.target.files?.[0] || null); setPrev(null); setMsg(null); }} />
        </label>
      )}
      <Msg m={msg} testID="rc-es-import-msg" />
      {!prev ? <Btn icon="eye-outline" label={busy ? 'جارٍ القراءة…' : 'معاينة'} color="#1565c0" onPress={() => send(false)} disabled={!file || busy} testID="rc-es-preview-btn" /> : (
        <View>
          <Text style={[rc.td, { fontWeight: '800', marginBottom: 6 }]} testID="rc-es-import-counts">
            مقررات مطابقة: {prev.matched_courses} · خانات جديدة: {s.ok} · تُكتب فوق درجة سابقة: {s.changed} · بلا تغيير: {s.unchanged} · مرفوض: {s.rejected}{s.skipped ? ` · تم تجاوز ${s.skipped} خانة (غير مسجلين في المقرر ولا يمكن رصد سابق لهم)` : ''}
          </Text>
          {(prev.warnings || []).map((w: any, i: number) => (
            <Text key={`w${i}`} style={[rc.td, { color: '#c62828', fontWeight: '800', backgroundColor: '#fdecea', padding: 8, borderRadius: 8, marginBottom: 6 }]} testID={`rc-es-warning-${i}`}>⚠ {w.text}</Text>
          ))}
          {!!prev.unknown_courses.length && <Text style={[rc.td, { color: '#c2410c' }]} testID="rc-es-unknown-courses">مقررات في الملف غير موجودة في هذا المستوى: {prev.unknown_courses.join('، ')}</Text>}
          {!!prev.unknown_regs_count && <Text style={[rc.td, { color: '#c2410c' }]} testID="rc-es-unknown-regs">{prev.unknown_regs_count} رقم قيد غير موجود: {prev.unknown_regs.slice(0, 15).join('، ')}</Text>}
          <Btn icon="checkmark-done" label={busy ? 'جارٍ الحفظ…' : s.changed ? `تأكيد: حفظ ${s.ok + s.changed} درجة (منها ${s.changed} فوق درجة سابقة)` : `حفظ ${s.ok} درجة`} color={s.changed ? '#b45309' : '#2e7d32'} disabled={!(s.ok + s.changed) || busy} testID="rc-es-commit-btn"
            onPress={() => { if (!s.changed || Platform.OS !== 'web' || window.confirm(`سيُكتب فوق ${s.changed} درجة مرصودة سابقاً. متابعة؟`)) send(true); }} />
          <View style={{ borderWidth: 1, borderColor: '#ddd6fe', backgroundColor: '#faf5ff', borderRadius: 10, padding: 10, marginTop: 10 }} testID="rc-es-trace-box">
            <Text style={[rc.td, { fontWeight: '800', color: '#6d28d9' }]}>لماذا لم تُحفظ درجات طالب؟ اكتب رقم قيده لتتبّعه في الملف</Text>
            <View style={{ flexDirection: 'row-reverse', gap: 8, alignItems: 'center', marginTop: 6 }}>
              <input value={treg} onChange={(e) => setTreg(e.target.value)} placeholder="رقم القيد" style={{ flex: 1, padding: '7px 10px', border: '1px solid #cbd5e1', borderRadius: 8, textAlign: 'right' }} data-testid="rc-es-trace-input" />
              <Btn icon="search" label={busy ? '…' : 'تتبّع'} color="#6d28d9" onPress={() => send(false)} disabled={!treg.trim() || busy} testID="rc-es-trace-btn" />
            </View>
            {prev.trace && (
              <View style={{ marginTop: 8 }} testID="rc-es-trace-result">
                <Text style={[rc.td, { fontWeight: '800' }]}>{prev.trace.reg_no}{prev.trace.name ? ` — ${prev.trace.name}` : ''} · صفوفه في الملف: {prev.trace.file_rows}</Text>
                {prev.trace.notes.map((n: string, i: number) => <Text key={`n${i}`} style={[rc.td, { color: '#b45309', marginTop: 3 }]}>• {n}</Text>)}
                {prev.trace.courses.map((c: any, i: number) => (
                  <View key={`c${i}`} style={{ marginTop: 6, borderTopWidth: 1, borderColor: '#ede9fe', paddingTop: 5 }}>
                    <Text style={[rc.td, { fontWeight: '800' }]}>{c.course} <Text style={{ color: '#64748b', fontWeight: '600' }}>· {c.state} · في الملف: {c.file}</Text></Text>
                    {c.result.map((x: string, k: number) => <Text key={k} style={[rc.td, { color: x.includes('مرفوض') || x.includes('تجاوز') || x.includes('لن يُحفظ') ? '#c62828' : x.includes('يُحفظ') ? '#2e7d32' : '#475569' }]}>– {x}</Text>)}
                  </View>
                ))}
              </View>
            )}
          </View>
          {!!prev.diffs?.length && <Text style={[rc.td, { fontWeight: '800', marginTop: 10 }]}>الاختلافات التي ستُحفظ ({prev.diffs.length}):</Text>}
          {(prev.diffs || []).map((p: any, i: number) => (
            <View key={`d${i}`} style={rc.tr} testID={`rc-es-diff-${i}`}>
              <Text style={[rc.td, { flex: 1 }]}>{p.reg_no}</Text><Text style={[rc.td, { flex: 2 }]} numberOfLines={1}>{p.name}</Text>
              <Text style={[rc.td, { flex: 2 }]} numberOfLines={1}>{p.course} · {p.field}</Text>
              <View style={{ flex: 2 }}><Badge text={p.old === null ? `فارغة ← ${p.new}` : `${p.old} ← ${p.new}`} color={p.old === null ? '#2e7d32' : '#b45309'} /></View>
            </View>
          ))}
          {!!prev.skipped_list?.length && <Text style={[rc.td, { fontWeight: '800', marginTop: 10, color: '#b45309' }]}>تم تجاوزها ولن تُحفظ ({prev.skipped_list.length}):</Text>}
          {(prev.skipped_list || []).map((p: any, i: number) => (
            <View key={`s${i}`} style={rc.tr} testID={`rc-es-skipped-${i}`}>
              <Text style={[rc.td, { flex: 1 }]}>{p.reg_no}</Text><Text style={[rc.td, { flex: 2 }]} numberOfLines={1}>{p.name}</Text>
              <Text style={[rc.td, { flex: 2 }]} numberOfLines={1}>{p.course}{p.field ? ` · ${p.field}` : ''}</Text>
              <Text style={[rc.td, { flex: 3, color: '#b45309' }]}>{p.reason}</Text>
            </View>
          ))}
          {!!prev.problems.length && <Text style={[rc.td, { fontWeight: '800', marginTop: 10, color: '#c62828' }]}>مرفوضة ولن تُحفظ ({prev.problems.length}):</Text>}
          {prev.problems.map((p: any, i: number) => (
            <View key={i} style={rc.tr}>
              <Text style={[rc.td, { flex: 1 }]}>{p.reg_no}</Text><Text style={[rc.td, { flex: 2 }]} numberOfLines={1}>{p.name}</Text>
              <Text style={[rc.td, { flex: 2 }]} numberOfLines={1}>{p.course}{p.field ? ` · ${p.field}` : ''}</Text>
              <View style={{ flex: 2 }}><Badge text={p.reason} color="#c62828" /></View>
            </View>
          ))}
        </View>
      )}
    </ModalShell>
  );
};

const WipeModal = ({ params, onClose, onDone }: { params: any; onClose: () => void; onDone: () => void }) => {
  const [info, setInfo] = useState<any>(null);
  const [word, setWord] = useState('');
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const load = useCallback(() => api.get('/rc/entry-sheet/wipe', { params }).then((r) => setInfo(r.data)).catch((e) => setMsg({ ok: false, text: e?.response?.data?.detail || 'تعذر الجلب' })), [params]);
  useEffect(() => { load(); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const run = async (fn: () => Promise<any>) => {
    setBusy(true); setMsg(null);
    try { const r = await fn(); setMsg({ ok: true, text: r.data.message }); setWord(''); await load(); onDone(); }
    catch (e: any) { setMsg({ ok: false, text: e?.response?.data?.detail || 'فشلت العملية' }); } finally { setBusy(false); }
  };
  return (
    <ModalShell title="مسح كل درجات المستوى" icon="trash-outline" onClose={onClose} testID="rc-es-wipe-modal">
      {!info ? <ActivityIndicator style={{ margin: 16 }} /> : (
        <View>
          <View style={{ backgroundColor: '#ffebee', borderWidth: 1, borderColor: '#ffcdd2', borderRadius: 10, padding: 12, marginBottom: 10 }}>
            <Text style={{ color: '#c62828', fontWeight: '800', textAlign: 'right' }} testID="rc-es-wipe-warning">تحذير: سيُمسح السعي وكل درجات الأدوار، ومعها الدرجات السابقة المدخلة لغير المسجّلين، لجميع مقررات هذا المستوى ({info.courses} مقرر · {info.students} طالب · {info.filled} درجة مرصودة).</Text>
            <Text style={{ color: '#7f1d1d', textAlign: 'right', fontSize: 12.5, marginTop: 4 }}>الكشوف المعتمدة أو المقفلة لا تُمسح. كل درجة ممسوحة تُسجَّل، ويمكن التراجع عن المسح كاملاً من هذه النافذة.</Text>
          </View>
          <Msg m={msg} testID="rc-es-wipe-msg" />
          {!info.can ? <Text style={[rc.td, { color: '#c62828' }]}>المسح يحتاج صلاحيات: تعديل الدرجات + رصد السعي + رصد الأدوار.</Text> : (
            <View>
              <Text style={[rc.td, { marginBottom: 6 }]}>للتأكيد اكتب كلمة «{info.word}»:</Text>
              <input value={word} onChange={(e) => setWord(e.target.value)} data-testid="rc-es-wipe-word" style={{ ...T.inp, width: 160, height: 36, marginBottom: 10, direction: 'rtl' }} />
              <Btn icon="trash-outline" label={busy ? 'جارٍ المسح…' : `مسح ${info.filled} درجة`} color="#b91c1c" disabled={busy || word.trim() !== info.word || !info.filled} testID="rc-es-wipe-confirm-btn"
                onPress={() => run(() => api.post('/rc/entry-sheet/wipe', { ...params, confirm: word.trim() }))} />
            </View>
          )}
          {info.last && <View style={{ borderTopWidth: 1, borderColor: '#eef1f6', marginTop: 14, paddingTop: 10 }}>
            <Text style={rc.td} testID="rc-es-wipe-last">آخر مسح: {info.last.cleared} درجة · {info.last.by_name} · {new Date(info.last.at).toLocaleString('ar-EG')}{info.last.undone ? ' · تم التراجع عنه' : ''}</Text>
            {!info.last.undone && info.can && <View style={{ marginTop: 8 }}><Btn icon="arrow-undo-outline" label={busy ? '…' : 'تراجع عن المسح وإعادة الدرجات'} color="#1565c0" disabled={busy} testID="rc-es-wipe-undo-btn"
              onPress={() => run(() => api.post(`/rc/entry-sheet/wipe/${info.last.id}/undo`))} /></View>}
          </View>}
        </View>
      )}
    </ModalShell>
  );
};

const ROUND_AR: Record<string, string> = { coursework: 'السعي', first: 'الدور الأول', second: 'الدور الثاني', exc: 'التصفية' };

export const RcEntrySheet = ({ departmentId, departmentName, level, semesterId, perms, onBack, onWorkflow, onAbsence, canPrior = false }: {
  canPrior?: boolean;
  departmentId: string; departmentName: string; level: string; semesterId: string; perms: { cw: boolean; exams: boolean }; onBack: () => void;
  onWorkflow: () => void; onAbsence: () => void;
}) => {
  const [tick, setTick] = useState(0);
  const [d, setD] = useState<Data | null>(null);
  const [err, setErr] = useState('');
  const [section, setSection] = useState('');
  const [course, setCourse] = useState('');
  const [q, setQ] = useState('');
  const [stf, setStf] = useState(''); const [r1f, setR1f] = useState('');
  const [r1, setR1] = useState<{ rule?: any; items: Record<string, { decision: string; label: string; pct: number; reason?: string }> }>({ items: {} });
  const [imp, setImp] = useState(false);
  const [wipe, setWipe] = useState(false);
  const [showGuests, setShowGuests] = useState(false);
  const [guestsOpen, setGuestsOpen] = useState(true);
  const params = { department_id: departmentId, level, semester_id: semesterId };
  const load = useCallback(async () => {
    setErr('');
    try { setD((await api.get('/rc/entry-sheet', { params })).data); } catch (e: any) { setErr(e?.response?.data?.detail || 'تعذر جلب الكشف'); }
  }, [departmentId, level, semesterId]);
  useEffect(() => { load(); }, [load]);
  useEffect(() => { api.get('/rc/entry-sheet/r1', { params }).then((x) => setR1(x.data)).catch(() => {}); }, [departmentId, level, semesterId, tick]); // eslint-disable-line react-hooks/exhaustive-deps
  const [priors, setPriors] = useState<any[]>([]); const [pimp, setPimp] = useState(false); const [excl, setExcl] = useState(false); const [chk, setChk] = useState(false);
  const loadPriors = useCallback(() => api.get('/rc/prior-results', { params }).then((x) => setPriors(x.data.items)).catch(() => {}), [departmentId, level, semesterId]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { loadPriors(); }, [loadPriors]);
  const priorDone = () => { loadPriors(); setTick((x) => x + 1); };
  const priorOf = (sid: string, c: any) => priors.find((p) => p.student_db_id === sid && (c.course_ids || []).includes(p.course_id));
  const blank = useRef<Record<string, Cell>>({});
  const priorCell = (pr: any, key: string): Cell => pr ? (pr._cell ||= { ...pr, course_id: key, blocks: {}, final: pr.total }) : (blank.current[key] ||= { course_id: key, coursework: null, first_exam: null, second_exam: null, exceptional_exam: null, blocks: {} } as any);
  const savePrior = async (key: string, sid: string, f: F, v: string): Promise<string | null> => {
    try { await api.put('/rc/prior-results/cell', { ...params, student_db_id: sid, course_key: key, field: f, value: v }); await loadPriors(); setTick((x) => x + 1); return null; }
    catch (e: any) { return e?.response?.data?.detail || 'تعذر الحفظ'; }
  };
  const refreshCourse = async (cid: string) => {
    const r = (await api.get(`/rc/entry-sheet/course/${cid}`)).data;
    setD((p) => p && ({ ...p, rows: p.rows.map((row) => (r.cells[row.student_db_id] ? { ...row, cells: { ...row.cells, [r.key]: r.cells[row.student_db_id] } } : row)) }));
  };
  const save = async (cid: string, sid: string, f: F, v: string): Promise<string | null> => {
    try {
      const r = await api.put(`/rc/courses/${cid}/marks`, { field: f, marks: [{ student_db_id: sid, value: v }] });
      await refreshCourse(cid);
      if (!r.data.errors?.length) setTick((x) => x + 1);
      return r.data.errors?.length ? r.data.errors[0].error : null;
    } catch (e: any) { return e?.response?.data?.detail || 'تعذر الحفظ'; }
  };
  const courses = d ? d.courses.filter((c) => !course || c.key === course) : [];
  const t = q.trim();
  const keys = courses.map((c) => c.key);
  const base = d ? d.rows.filter((r) => (!section || r.section === section) && courses.some((c) => r.cells[c.key]) && (!t || r.name.includes(t) || r.reg_no.startsWith(t))) : [];
  const visible = base.filter((r) => !r.guest || !!course || showGuests);
  // على مستوى الكشف كله: من قراره إعادة/فصل يُعدّ هناك فقط (كما في الملخص) · داخل مقرر واحد: حالته في المقرر
  const stOf = (r: any) => (!course && r1.items[r.student_db_id]?.decision ? 'r1' : rowSt(r, keys));
  const stCount = (k: string) => visible.filter((r) => stOf(r) === k).length;
  const r1Count = (k: string) => visible.filter((r) => r1.items[r.student_db_id]?.decision === k).length;
  const all = base.filter((r) => (!stf || stOf(r) === stf) && (!r1f || r1.items[r.student_db_id]?.decision === r1f));
  const home = all.filter((r) => !r.guest);
  const guests = all.filter((r) => r.guest);
  const withGuests = !!course || showGuests;
  const rows = [...home, ...(withGuests && (course || guestsOpen) ? guests : [])];
  const guestHeader = (<tr><td colSpan={4 + courses.length * 5} style={{ background: '#fff7ed', padding: 0, borderBottom: '1px solid #fed7aa' }}>
    <div onClick={() => setGuestsOpen(!guestsOpen)} style={{ position: 'sticky', right: 0, display: 'inline-block', padding: '8px 10px', fontWeight: 800, color: '#9a3412', cursor: 'pointer', fontSize: 12.5 }} data-testid="rc-es-guests-header">
      {guestsOpen ? '▼' : '◀'} طلاب من أقسام/مستويات أخرى — مقررات مشتركة ({guests.length})</div></td></tr>);
  const canF = (f: F) => (f === 'coursework' ? perms.cw : perms.exams);
  const exportX = async () => {
    try { downloadBlob((await api.get('/rc/entry-sheet/export', { params: { ...params, section, course_key: course, guests: withGuests }, responseType: 'blob' })).data, `كشف رصد السعي والأدوار - ${departmentName.trim()} م${level}.xlsx`); } catch { setErr('فشل التصدير'); }
  };
  const exportRound = async (round: string, fmt: 'xlsx' | 'pdf') => {
    try { downloadBlob((await api.get('/rc/entry-sheet/export', { params: { ...params, section, course_key: course, guests: withGuests, round, fmt }, responseType: 'blob' })).data, `كشف ${ROUND_AR[round]} - ${departmentName.trim()} م${level}.${fmt}`); } catch { setErr('فشل التصدير'); }
  };
  const sel = { padding: '7px 10px', borderRadius: 8, border: '1px solid #dbe2ea', fontFamily: 'inherit', fontSize: 13, background: '#fff', direction: 'rtl' } as any;
  return (
    <View testID="rc-entry-sheet">
      <View style={[rc.card, { padding: 14, flexDirection: 'row-reverse', alignItems: 'center', gap: 10, flexWrap: 'wrap' }]}>
        <TouchableOpacity onPress={onBack} testID="rc-es-back-btn"><Ionicons name="arrow-forward" size={22} color="#2962ff" /></TouchableOpacity>
        <Text style={{ fontSize: 18, fontWeight: '800', color: '#1a2540' }}>كشف رصد السعي والأدوار · {departmentName} · المستوى {level}</Text>
        <View style={{ flex: 1 }} />
        {(perms.cw || perms.exams) && <Btn icon="cloud-upload-outline" label="استيراد من Excel" color="#0f766e" onPress={() => setImp(true)} testID="rc-es-import-open-btn" />}
        <Btn icon="download-outline" label="تصدير Excel" color="#475569" outline onPress={exportX} testID="rc-es-export-btn" />
        {(perms.cw || perms.exams) && <Btn icon="trash-outline" label="مسح الكل" color="#b91c1c" outline onPress={() => setWipe(true)} testID="rc-es-wipe-open-btn" />}
        <Btn icon="medkit-outline" label="فحص المستوى" color="#6d28d9" outline onPress={() => setChk(true)} testID="rc-es-check-open-btn" />
        {canPrior && <Btn icon="remove-circle-outline" label="المقررات المستثناة" color="#b91c1c" outline onPress={() => setExcl(true)} testID="rc-es-excl-open-btn" />}
        {canPrior && <Btn icon="time-outline" label="النتائج السابقة" color="#0f766e" outline onPress={() => setPimp(true)} testID="rc-prior-open-btn" />}
      </View>
      <RcApprovalBar tab="entry" departmentId={departmentId} level={level} semesterId={semesterId} tick={tick} onChanged={() => { load(); onWorkflow(); }} onExport={exportRound} onAbsence={onAbsence} />
      {!!d && (
        <View style={[rc.card, { padding: 10, flexDirection: 'row-reverse', alignItems: 'center', gap: 10, flexWrap: 'wrap' }]}>
          <select style={sel} value={course} onChange={(e) => setCourse(e.target.value)} data-testid="rc-es-course-filter">
            <option value="">كل المقررات ({d.courses.length})</option>{d.courses.map((c) => <option key={c.key} value={c.key}>{c.name}{(c as any).excluded ? ' (مستثنى)' : ''}</option>)}
          </select>
          <select style={sel} value={section} onChange={(e) => setSection(e.target.value)} data-testid="rc-es-section-filter">
            <option value="">كل الشعب</option>{d.sections.map((s) => <option key={s} value={s}>شعبة {s}</option>)}
          </select>
          <input style={{ ...sel, width: 220 }} placeholder="بحث بالاسم أو رقم القيد" value={q} onChange={(e) => setQ(e.target.value)} data-testid="rc-es-search" />
          {!course && <label style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 12.5, color: '#334155', cursor: 'pointer', fontWeight: 700 }} data-testid="rc-es-guests-toggle-label">
            <input type="checkbox" checked={showGuests} onChange={(e) => setShowGuests(e.target.checked)} data-testid="rc-es-guests-toggle" />إظهار الطلاب من أقسام/مستويات أخرى</label>}
          <Text style={{ color: '#64748b', fontSize: 12.5 }} testID="rc-es-count">{home.length + guests.length} طالب: {home.length} من القسم{guests.length ? ` + ${guests.length} من أقسام/مستويات أخرى${withGuests ? '' : ' (مخفيون)'}` : ''} · {courses.length} مقرر</Text>
          <View style={{ flex: 1 }} />
          <Text style={{ color: '#64748b', fontSize: 11.5, textAlign: 'right' }}>تُحفظ الخانة عند الخروج منها (Enter/↓ للطالب التالي) · الرمادي = غير متاح (مرّر الفأرة لمعرفة السبب) · «غ» = غائب عن الامتحان · الأخضر = درجات سابقة لطالب غير مسجّل في المقرر هذا الفصل</Text>
        </View>
      )}
      {!!d && (
        <View style={[rc.card, { padding: 10, flexDirection: 'row-reverse', alignItems: 'center', gap: 8, flexWrap: 'wrap' }]} testID="rc-es-status-bar">
          <Text style={{ fontSize: 12.5, fontWeight: '800', color: '#334155' }}>الحالة{course ? ' في المقرر' : ''}:</Text>
          <Chip on={!stf} label="الكل" n={visible.length} color="#1a2540" onClick={() => setStf('')} id="rc-es-st-all" />
          {[...ST].reverse().map(([k, l, col]) => <Chip key={k} on={stf === k} label={l} n={stCount(k)} color={col} onClick={() => setStf(stf === k ? '' : k)} id={`rc-es-st-${k}`} />)}
          <View style={{ width: 1, height: 22, backgroundColor: '#dbe2ea', marginHorizontal: 4 }} />
          <Text style={{ fontSize: 12.5, fontWeight: '800', color: '#334155' }} testID="rc-es-r1-rule">نسبة الرسوب{r1.rule ? ` (إعادة فوق ${r1.rule.repeat_pct}% · فصل فوق ${r1.rule.dismiss_pct}%)` : ''}:</Text>
          <Chip on={r1f === 'repeat'} label="إعادة" n={r1Count('repeat')} color={R1_COLOR.repeat} onClick={() => setR1f(r1f === 'repeat' ? '' : 'repeat')} id="rc-es-r1-repeat" />
          <Chip on={r1f === 'dismiss'} label="فصل" n={r1Count('dismiss')} color={R1_COLOR.dismiss} onClick={() => setR1f(r1f === 'dismiss' ? '' : 'dismiss')} id="rc-es-r1-dismiss" />
          {(!!stf || !!r1f) && <Text style={{ color: '#64748b', fontSize: 12 }} testID="rc-es-filtered-count">المعروض: {all.length}</Text>}
        </View>
      )}
      {!!err && <Text style={{ color: '#c62828', textAlign: 'right', marginBottom: 8 }} testID="rc-es-error">{err}</Text>}
      {!d ? <ActivityIndicator style={{ marginTop: 20 }} /> : (
        <View style={[rc.card, { overflow: 'hidden' }]}>
          <ScrollBox testID="rc-es-table">
            <table style={T.table}>
              <style>{`tr.rcz:hover > td { background: #fff6d6 !important; }`}</style>
              <thead>
                <tr>
                  <th style={{ ...T.g, background: '#fff', right: 0, zIndex: 4 }} colSpan={4}></th>
                  {courses.map((c) => <th key={c.key} colSpan={5} style={T.g} data-testid={`rc-es-course-${c.key}`}>{c.name}{(c as any).excluded ? ' · مستثنى من النتيجة' : ''}{c.locked ? ' 🔒' : ''}{c.stages?.first ? ' · أول✓' : ''}{c.stages?.second ? ' · ثانٍ✓' : ''}{c.stages?.exc ? ' · تصفية✓' : ''}</th>)}
                </tr>
                <tr>
                  <th style={{ ...T.h, width: 30 }}>#</th>
                  <th style={{ ...T.h, minWidth: 70 }}>رقم القيد</th>
                  <th style={{ ...T.h, minWidth: 190, right: 0, zIndex: 4, borderLeft: '2px solid #7c8aa0' }}>الاسم</th>
                  <th style={{ ...T.h, minWidth: 90, borderLeft: '2px solid #7c8aa0' }}>الحالة</th>
                  {courses.map((c) => <React.Fragment key={c.key}>{FIELDS.map((f) => <th key={f} style={T.h}>{SUB[f]}<div style={{ fontWeight: 600, color: '#94a3b8' }}>/{c.max[f]}</div></th>)}<th style={{ ...T.h, borderLeft: '2px solid #7c8aa0' }}>مجموع</th></React.Fragment>)}
                </tr>
              </thead>
              <tbody>
                {rows.map((r, i) => {
                  const bg = r.guest ? (i % 2 ? '#fffaf0' : '#fffcf5') : i % 2 ? '#f1f5fa' : '#fff';
                  const sep = !course && r.guest && i === home.length;
                  return (
                    <React.Fragment key={r.student_db_id}>
                    {sep && guestHeader}
                    <tr className="rcz" style={{ background: bg }} data-testid={`rc-es-row-${r.student_db_id}`}>
                      <td style={{ ...T.c, color: '#94a3b8' }}>{i + 1}</td>
                      <td style={T.c}>{r.reg_no}</td>
                      <td style={{ ...T.c, textAlign: 'right', fontWeight: 700, whiteSpace: 'nowrap', position: 'sticky', right: 0, background: bg, zIndex: 1, padding: '4px 6px', borderLeft: '2px solid #7c8aa0' }}>
                        {r.name}{(r as any).repeat ? <span style={{ color: '#b45309', fontSize: 10.5, fontWeight: 800 }} data-testid={`rc-repeat-${r.student_db_id}`}> · معيد</span> : null}{r.section ? <span style={{ color: '#94a3b8', fontWeight: 600 }}> · {r.section}</span> : null}{r.guest ? <span style={{ color: '#c2410c', fontSize: 10.5, fontWeight: 700 }} data-testid={`rc-es-home-${r.student_db_id}`}> ({r.home})</span> : null}
                      </td>
                      {(() => { const k = stOf(r); const s = ST.find((x) => x[0] === k); const x = r1.items[r.student_db_id]; return (
                        <td style={{ ...T.c, whiteSpace: 'nowrap', padding: '2px 6px', borderLeft: '2px solid #7c8aa0' }} data-testid={`rc-es-status-${r.student_db_id}`}>
                          {!!s && <span style={{ color: s[2], background: `${s[2]}18`, borderRadius: 999, padding: '2px 8px', fontSize: 11.5, fontWeight: 800 }}>{s[1]}</span>}
                          {!!x && <span title={`${x.reason ? `${x.reason} — ` : ''}نسبة الساعات الراسبة ${x.pct}% من مقررات المستوى`} style={{ color: R1_COLOR[x.decision], background: `${R1_COLOR[x.decision]}18`, borderRadius: 999, padding: '2px 8px', fontSize: 11.5, fontWeight: 800, marginRight: 4 }}>{x.label} · {x.reason ? 'إعادة ثانية' : `${x.pct}%`}</span>}
                        </td>); })()}
                      {courses.map((c, ci) => {
                        const cell = r.cells[c.key];
                        if (!cell) {
                          const pr = !r.guest ? priorOf(r.student_db_id, c) : null; const can = canPrior && !r.guest && !(c as any).excluded;
                          if (!pr && !can) return <td key={c.key} colSpan={5} title="غير مسجّل في هذا المقرر" style={{ ...T.c, background: '#f1f5f9', borderLeft: '2px solid #7c8aa0' }} />;
                          const pc = priorCell(pr, c.key);
                          return (
                            <React.Fragment key={c.key}>
                              {FIELDS.map((f, fi) => <td key={f} style={{ ...T.c, background: PRIOR_BG }} title="درجة سابقة — الطالب غير مسجّل في المقرر هذا الفصل"><MarkInput cell={pc} sid={r.student_db_id} f={f} can={can} tint="#f0fdfa" id={`e-${i}-${ci * 4 + fi}`} onSave={savePrior} /></td>)}
                              <td style={{ ...T.c, fontWeight: 800, background: PRIOR_BG, color: !pr ? '#94a3b8' : pr.ok ? '#047857' : '#c62828', borderLeft: '2px solid #7c8aa0' }} data-testid={`rc-es-prior-${r.student_db_id}-${c.key}`}
                                title={!pr ? 'درجات سابقة: لم تُرصد' : pr.ok ? `نتيجة سابقة · ناجح${pr.note ? ` · ${pr.note}` : ''}` : `نتيجة سابقة · ${pr.result} — لا تُحتسب في النتيجة حتى تكتمل بنجاح`}>{pr ? (pr.ok ? show(pr.total) : pr.total != null ? show(pr.total) : '…') : '—'}</td>
                            </React.Fragment>
                          );
                        }
                        return (
                          <React.Fragment key={c.key}>
                            {FIELDS.map((f, fi) => <td key={f} style={T.c}><MarkInput cell={cell} sid={r.student_db_id} f={f} can={canF(f)} id={`e-${i}-${ci * 4 + fi}`} onSave={save} /></td>)}
                            <td style={{ ...T.c, fontWeight: 800, color: resultColor(cell.result), borderLeft: '2px solid #7c8aa0' }} title={`${cell.result} · الأهلية: ${cell.eligibility} · الغياب: ${cell.att || '—'}`} data-testid={`rc-es-final-${r.student_db_id}-${c.key}`}>{show(cell.final) || '—'}</td>
                          </React.Fragment>
                        );
                      })}
                    </tr>
                    </React.Fragment>
                  );
                })}
                {!course && showGuests && !guestsOpen && guests.length > 0 && guestHeader}
              </tbody>
            </table>
          </ScrollBox>
        </View>
      )}
      {chk && <RcLevelCheck params={params} onClose={() => setChk(false)} />}
      {excl && <RcExcludedCourses params={params} onClose={() => setExcl(false)} onDone={() => { load(); setTick((x) => x + 1); onWorkflow?.(); }} />}
      {pimp && <RcPriorImport params={params} onClose={() => setPimp(false)} onDone={priorDone} />}
      {wipe && <WipeModal params={params} onClose={() => setWipe(false)} onDone={() => { load(); loadPriors(); setTick((x) => x + 1); }} />}
      {imp && <ImportModal params={params} onClose={() => setImp(false)} onDone={() => { load(); loadPriors(); setTick((x) => x + 1); }} />}
    </View>
  );
};
