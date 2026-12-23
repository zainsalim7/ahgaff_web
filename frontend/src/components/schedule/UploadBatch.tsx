import React, { useCallback, useEffect, useState } from 'react';
import { View, Text, TouchableOpacity, ActivityIndicator } from 'react-native';
import api from '../../services/api';
import { PickerField, ChipRow, Opt } from '../results/resultsUi';

type Row = { i: number; label: string; course: string; teacher: string; room: string; time: string; group: string; status: string; issues: string[]; notes: string[]; moved: boolean };
type NameIt = { kind: string; raw: string; ctx: string; status: string; count: number; suggestion: Opt | null; candidates: Opt[] };
type Conflict = { i: number; label: string; course: string; teacher: string; room: string; messages: string[]; rooms: Opt[]; cells: { day: string; slot_number: number; label: string }[] };
type Batch = {
  id: string; filename: string; status: string; semester_name: string; can_commit: boolean; parse_errors: string[];
  progress?: { done: number; total: number; ok: number; stage: string }; results?: { created: number; failed: { i: number; error: string }[]; notes: { i: number; error: string }[] };
  counts: Record<string, number>; rows: Row[]; names: NameIt[]; conflicts: Conflict[]; cases: { key: string; text: string; acked: boolean; rows: number }[];
  missing: { cc_id: string; name: string; where: string }[]; sheets: { index: number; name: string; department_raw: string; department_id: string; level: number | null; section: string; rows: number; error: string }[];
  options: { departments: Opt[]; teachers: Opt[]; rooms: Opt[] };
};
const KIND: Record<string, string> = { course: 'مقرر', teacher: 'مدرس', room: 'قاعة' };
const ST: Record<string, [string, string]> = { ok: ['جاهزة', '#0f766e'], exists: ['موجودة مسبقاً', '#64748b'], blocked: ['بها مشكلة', '#b91c1c'], warn: ['تنتظر موافقة', '#b45309'], skipped: ['متخطّاة', '#94a3b8'] };
const STATUS: Record<string, string> = { draft: 'مسودة', committing: 'جارٍ الاعتماد', committed: 'معتمدة', rolling_back: 'جارٍ التراجع', rolled_back: 'تم التراجع عنها' };
const FILTERS: Opt[] = Object.entries(ST).map(([id, v]) => ({ id, name: v[0] }));
const card = { backgroundColor: '#fff', borderRadius: 14, padding: 16, marginBottom: 14, borderWidth: 1, borderColor: '#e2e8f0' } as const;
const h = { textAlign: 'right', fontWeight: '800', color: '#1a2540', fontSize: 15, marginBottom: 8 } as const;
const p = { textAlign: 'right', color: '#475569', fontSize: 12.5, lineHeight: 20 } as const;
const line = { borderTopWidth: 1, borderTopColor: '#eef2f7', paddingVertical: 10 } as const;

const Btn = ({ label, onPress, color = '#1a2540', outline, disabled, testID }: { label: string; onPress: () => void; color?: string; outline?: boolean; disabled?: boolean; testID: string }) => (
  <TouchableOpacity onPress={onPress} disabled={disabled} testID={testID}
    style={{ backgroundColor: outline ? '#fff' : color, borderWidth: 1, borderColor: color, borderRadius: 999, paddingVertical: 7, paddingHorizontal: 14, opacity: disabled ? 0.45 : 1 }}>
    <Text style={{ color: outline ? color : '#fff', fontWeight: '800', fontSize: 12.5 }}>{label}</Text>
  </TouchableOpacity>
);

const NameRow = ({ n, opts, onSave }: { n: NameIt; opts: Opt[]; onSave: (target: string) => void }) => {
  const [v, setV] = useState(n.suggestion?.id || '');
  const key = `${n.kind}-${n.raw}`;
  return (
    <View style={[line, { flexDirection: 'row-reverse', alignItems: 'flex-end', gap: 10, flexWrap: 'wrap' }]} testID={`su-name-${key}`}>
      <View style={{ flex: 1, minWidth: 220 }}>
        <Text style={{ textAlign: 'right', fontWeight: '800', color: '#1a2540', fontSize: 13.5 }}>{KIND[n.kind]}: {n.raw}</Text>
        <Text style={p}>{n.count} خانة · {n.status === 'suggest' ? 'يوجد مطابق مقترح' : 'لا مطابق واضح — اختر من القائمة'}</Text>
      </View>
      <PickerField label="المطابق في النظام" options={n.candidates.length ? n.candidates : opts} value={v} onChange={setV} testID={`su-name-pick-${key}`} maxWidth={340} />
      <Btn label="تأكيد" onPress={() => onSave(v)} disabled={!v} testID={`su-name-save-${key}`} />
    </View>
  );
};

export const UploadBatch = ({ id, onClose }: { id: string; onClose: () => void }) => {
  const [d, setD] = useState<Batch | null>(null); const [busy, setBusy] = useState(false); const [err, setErr] = useState(''); const [flt, setFlt] = useState('');
  const load = useCallback(() => api.get(`/schedule-upload/batches/${id}`).then((r) => setD(r.data)).catch((e) => setErr(e?.response?.data?.detail || 'تعذر التحميل')), [id]);
  useEffect(() => { load(); }, [load]);
  const running = d?.status === 'committing' || d?.status === 'rolling_back';
  useEffect(() => { if (!running) return; const t = setInterval(load, 2000); return () => clearInterval(t); }, [running, load]);
  const act = (fn: () => Promise<any>) => { setBusy(true); setErr(''); fn().then(load).catch((e) => setErr(typeof e?.response?.data?.detail === 'string' ? e.response.data.detail : 'تعذر التنفيذ')).finally(() => setBusy(false)); };
  if (!d) return <View style={card}>{err ? <Text style={{ color: '#b91c1c', textAlign: 'right' }}>{err}</Text> : <ActivityIndicator />}</View>;
  const base = `/schedule-upload/batches/${id}`;
  const draft = d.status === 'draft';
  const saveNames = (items: { kind: string; raw: string; ctx: string; target: string }[]) => act(() => api.post(`${base}/names`, { items }));
  const sug = d.names.filter((n) => n.suggestion);
  const badSheets = d.sheets.filter((s) => !s.error && (!s.department_id || !s.level));
  const rows = d.rows.filter((r) => !flt || r.status === flt);
  const lab = (i: number) => d.rows.find((r) => r.i === i)?.label || '';
  return (
    <View testID="su-batch">
      <View style={card}>
        <View style={{ flexDirection: 'row-reverse', justifyContent: 'space-between', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
          <Text style={[h, { marginBottom: 0 }]} testID="su-batch-title">{d.filename} — {STATUS[d.status] || d.status}</Text>
          <Btn label="رجوع للقائمة" onPress={onClose} outline testID="su-batch-back" />
        </View>
        <Text style={p}>{d.semester_name} · {d.counts.total} خانة في {d.sheets.length} ورقة</Text>
        <View style={{ flexDirection: 'row-reverse', gap: 14, flexWrap: 'wrap', marginTop: 8 }} testID="su-counts">
          {Object.entries(ST).map(([k, [t, c]]) => <Text key={k} style={{ color: c, fontWeight: '800', fontSize: 13 }} testID={`su-count-${k}`}>{t} {d.counts[k] || 0}</Text>)}
        </View>
        {!!err && <Text style={{ color: '#b91c1c', textAlign: 'right', marginTop: 8 }} testID="su-batch-error">{err}</Text>}
        {d.parse_errors.map((x, i) => <Text key={i} style={[p, { color: '#b45309' }]}>• {x}</Text>)}
        {running && d.progress && (
          <View style={{ flexDirection: 'row-reverse', gap: 8, alignItems: 'center', marginTop: 10 }} testID="su-progress">
            <ActivityIndicator size="small" /><Text style={p}>{d.progress.stage}: {d.progress.done} من {d.progress.total}</Text>
          </View>
        )}
      </View>

      {draft && badSheets.length > 0 && (
        <View style={card} testID="su-sheets-card">
          <Text style={h}>أوراق لم يُعرف قسمها أو مستواها ({badSheets.length})</Text>
          {badSheets.map((s) => (
            <View key={s.index} style={[line, { flexDirection: 'row-reverse', gap: 10, flexWrap: 'wrap', alignItems: 'flex-end' }]}>
              <Text style={[p, { flex: 1, minWidth: 200 }]}>ورقة «{s.name}» — القسم في الملف: {s.department_raw || 'غير مكتوب'} — المستوى: {s.level || 'غير مكتوب'} — {s.rows} خانة</Text>
              <PickerField label="القسم" options={d.options.departments} value={s.department_id} testID={`su-sheet-dep-${s.index}`} maxWidth={260}
                onChange={(v) => v && act(() => api.put(`${base}/sheets/${s.index}`, { department_id: v }))} />
              <PickerField label="المستوى" options={[1, 2, 3, 4, 5, 6, 7, 8].map((n) => ({ id: String(n), name: `المستوى ${n}` }))} value={s.level ? String(s.level) : ''} testID={`su-sheet-level-${s.index}`} maxWidth={170}
                onChange={(v) => v && act(() => api.put(`${base}/sheets/${s.index}`, { level: Number(v) }))} />
            </View>
          ))}
        </View>
      )}

      {draft && d.names.length > 0 && (
        <View style={card} testID="su-names-card">
          <View style={{ flexDirection: 'row-reverse', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
            <Text style={[h, { marginBottom: 0 }]}>أسماء تخالف النظام ({d.names.length})</Text>
            {sug.length > 0 && <Btn label={`اعتماد كل المقترحات (${sug.length})`} color="#0f766e" disabled={busy} testID="su-names-accept-all"
              onPress={() => saveNames(sug.map((n) => ({ kind: n.kind, raw: n.raw, ctx: n.ctx, target: n.suggestion!.id })))} />}
          </View>
          <Text style={p}>ما تؤكده يُحفظ للكلية فلا تُسأل عنه في الرفع القادم.</Text>
          {d.names.map((n) => <NameRow key={`${n.kind}|${n.raw}|${n.ctx}`} n={n} opts={n.kind === 'teacher' ? d.options.teachers : n.kind === 'room' ? d.options.rooms : []}
            onSave={(t) => saveNames([{ kind: n.kind, raw: n.raw, ctx: n.ctx, target: t }])} />)}
        </View>
      )}

      {draft && d.missing.length > 0 && (
        <View style={card} testID="su-missing-card">
          <Text style={h}>مقررات في الخطة غير مولَّدة لهذا الفصل ({d.missing.length})</Text>
          {d.missing.map((m) => <Text key={m.cc_id + m.where} style={p}>• {m.name} — {m.where}</Text>)}
          <View style={{ alignItems: 'flex-end', marginTop: 10 }}>
            <Btn label="ولّدها من الخطة" color="#1565c0" disabled={busy} onPress={() => act(() => api.post(`${base}/generate-offerings`))} testID="su-generate-btn" />
          </View>
        </View>
      )}

      {draft && d.conflicts.length > 0 && (
        <View style={card} testID="su-conflicts-card">
          <Text style={h}>تعارضات ({d.conflicts.length})</Text>
          <Text style={p}>اختر بديلاً مقترحاً، أو تخطَّ الخانة، أو صحّح الملف وارفعه من جديد.</Text>
          {d.conflicts.map((c) => (
            <View key={c.i} style={line} testID={`su-conflict-${c.i}`}>
              <Text style={{ textAlign: 'right', fontWeight: '800', color: '#1a2540', fontSize: 13.5 }}>{c.label}</Text>
              <Text style={p}>{c.course} · {c.teacher} · {c.room}</Text>
              {c.messages.map((m, k) => <Text key={k} style={[p, { color: '#b91c1c' }]}>• {m}</Text>)}
              {c.rooms.length > 0 && <Text style={[p, { marginTop: 6 }]}>قاعات فارغة في الموعد نفسه:</Text>}
              <View style={{ flexDirection: 'row-reverse', gap: 6, flexWrap: 'wrap', marginTop: 4 }}>
                {c.rooms.map((r) => <Btn key={r.id} label={r.name} outline color="#1565c0" disabled={busy} onPress={() => act(() => api.put(`${base}/rows/${c.i}`, { room_id: r.id }))} testID={`su-conflict-${c.i}-room-${r.id}`} />)}
              </View>
              {c.cells.length > 0 && <Text style={[p, { marginTop: 6 }]}>مواعيد خالية للمدرس والشعبة والقاعة:</Text>}
              <View style={{ flexDirection: 'row-reverse', gap: 6, flexWrap: 'wrap', marginTop: 4 }}>
                {c.cells.map((x) => <Btn key={x.label} label={x.label} outline color="#6d28d9" disabled={busy} onPress={() => act(() => api.put(`${base}/rows/${c.i}`, { day: x.day, slot_number: x.slot_number }))} testID={`su-conflict-${c.i}-cell-${x.day}-${x.slot_number}`} />)}
                <Btn label="تخطَّ هذه الخانة" outline color="#64748b" disabled={busy} onPress={() => act(() => api.put(`${base}/rows/${c.i}`, { skip: true }))} testID={`su-conflict-${c.i}-skip`} />
              </View>
            </View>
          ))}
        </View>
      )}

      {draft && d.cases.length > 0 && (
        <View style={card} testID="su-cases-card">
          <Text style={h}>تنبيهات تحتاج موافقتك ({d.cases.filter((c) => !c.acked).length} من {d.cases.length})</Text>
          {d.cases.map((c) => (
            <View key={c.key} style={[line, { flexDirection: 'row-reverse', alignItems: 'center', gap: 10 }]} testID={`su-case-${c.key}`}>
              <Text style={[p, { flex: 1, color: c.acked ? '#0f766e' : '#b45309' }]}>{c.acked ? '✓ ' : ''}{c.text}</Text>
              <Btn label={c.acked ? 'تراجع عن الموافقة' : 'أوافق'} outline={c.acked} color={c.acked ? '#64748b' : '#b45309'} disabled={busy}
                onPress={() => act(() => api.post(`${base}/ack`, { key: c.key, on: !c.acked }))} testID={`su-case-ack-${c.key}`} />
            </View>
          ))}
        </View>
      )}

      {d.results && (
        <View style={card} testID="su-results-card">
          <Text style={h}>نتيجة الاعتماد: أُضيفت {d.results.created} خانة{d.results.failed.length ? ` — تعذّرت ${d.results.failed.length}` : ''}</Text>
          {d.results.failed.map((f) => <Text key={f.i} style={[p, { color: '#b91c1c' }]}>• {lab(f.i)}: {f.error}</Text>)}
          {d.results.notes.map((f) => <Text key={f.i} style={[p, { color: '#b45309' }]}>• {lab(f.i)}: {f.error}</Text>)}
        </View>
      )}

      <View style={card} testID="su-rows-card">
        <Text style={h}>الخانات</Text>
        <ChipRow label="" options={FILTERS} value={flt} onChange={setFlt} testPrefix="su-filter" allLabel="الكل" />
        {rows.slice(0, 400).map((r) => (
          <View key={r.i} style={line} testID={`su-row-${r.i}`}>
            <View style={{ flexDirection: 'row-reverse', justifyContent: 'space-between', gap: 8, flexWrap: 'wrap' }}>
              <Text style={{ textAlign: 'right', fontWeight: '700', color: '#1a2540', fontSize: 13, flex: 1 }}>{r.label}{r.time ? ` (${r.time})` : ''}</Text>
              <Text style={{ color: ST[r.status]?.[1], fontWeight: '800', fontSize: 12 }} testID={`su-row-status-${r.i}`}>{ST[r.status]?.[0]}</Text>
            </View>
            <Text style={p}>{r.course}{r.group ? ` (مجموعة ${r.group})` : ''} · {r.teacher || 'بلا مدرس'} · {r.room || 'بلا قاعة'}</Text>
            {r.issues.map((x, k) => <Text key={k} style={[p, { color: '#b91c1c' }]}>• {x}</Text>)}
            {r.notes.map((x, k) => <Text key={k} style={[p, { color: '#64748b' }]}>• {x}</Text>)}
            {draft && (r.status === 'blocked' || r.status === 'skipped' || r.moved) && (
              <View style={{ flexDirection: 'row-reverse', gap: 6, marginTop: 4 }}>
                {r.status === 'blocked' && <Btn label="تخطَّ" outline color="#64748b" disabled={busy} onPress={() => act(() => api.put(`${base}/rows/${r.i}`, { skip: true }))} testID={`su-row-skip-${r.i}`} />}
                {(r.status === 'skipped' || r.moved) && <Btn label="أعدها كما في الملف" outline color="#1565c0" disabled={busy} onPress={() => act(() => api.put(`${base}/rows/${r.i}`, { reset: true }))} testID={`su-row-reset-${r.i}`} />}
              </View>
            )}
          </View>
        ))}
        {rows.length > 400 && <Text style={p}>تُعرض أول 400 خانة — استخدم التصفية.</Text>}
      </View>

      <View style={[card, { flexDirection: 'row-reverse', gap: 10, flexWrap: 'wrap', alignItems: 'center' }]}>
        {draft && <Btn label={`اعتمد وأضف ${d.counts.ok} خانة إلى الجدول`} color="#0f766e" disabled={!d.can_commit || busy} testID="su-commit-btn"
          onPress={() => window.confirm(`ستُضاف ${d.counts.ok} خانة إلى الجدول الأسبوعي (${d.semester_name}). لن تُولَّد محاضرات. متابعة؟`) && act(() => api.post(`${base}/commit`))} />}
        {draft && !d.can_commit && <Text style={[p, { flex: 1 }]} testID="su-commit-hint">{d.counts.blocked + d.counts.warn > 0 ? `بقي ${d.counts.blocked} خانة بها مشكلة و${d.counts.warn} تنتظر موافقة.` : 'لا خانات جديدة للإضافة.'}</Text>}
        {draft && <Btn label="احذف المسودة" outline color="#b91c1c" disabled={busy} testID="su-discard-btn" onPress={() => window.confirm('حذف هذه المسودة؟ لن يتغير شيء في الجدول.') && api.delete(base).then(onClose)} />}
        {d.status === 'committed' && <Btn label="تراجع عن هذه الدفعة" outline color="#b91c1c" disabled={busy} testID="su-rollback-btn"
          onPress={() => window.confirm('ستُحذف من الجدول كل الخانات التي أضافتها هذه الدفعة، ومعها أي محاضرات قادمة وُلّدت منها. إسناد المدرسين للمقررات يبقى. متابعة؟') && act(() => api.post(`${base}/rollback`))} />}
      </View>
    </View>
  );
};
