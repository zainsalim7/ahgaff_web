import React, { useCallback, useEffect, useState } from 'react';
import { View, Text, ActivityIndicator } from 'react-native';
import api from '../../services/api';
import { downloadBlob } from '../results/resultsUi';
import { ScrollBox } from '../ScrollBox';
import { Btn, rc } from './rcUi';

const KINDS: [string, string][] = [['first', 'ملخص الدور الأول'], ['second', 'ملخص الدور الثاني'], ['final', 'الملخص النهائي العام']];
const POS: [string, string, string][] = [['pass', 'ناجح', '#2e7d32'], ['second', 'دور ثانٍ', '#ef6c00'], ['exc', 'تصفية', '#7c3aed'], ['failed', 'راسب', '#c62828'], ['repeat', 'إعادة', '#b45309'], ['dismiss', 'فصل', '#991b1b'], ['pending', 'غير مكتمل', '#64748b']];
const COLOR: Record<string, string> = Object.fromEntries(POS.map(([k, , c]) => [k, c]));
const S: Record<string, any> = {
  th: { fontSize: 11.5, fontWeight: 800, color: '#1a2540', padding: '5px 4px', background: '#eef4ff', border: '1px solid #94a3b8', textAlign: 'center', whiteSpace: 'nowrap' },
  td: { fontSize: 12.5, fontWeight: 700, color: '#1a2540', padding: '4px', border: '1px solid #94a3b8', textAlign: 'center', whiteSpace: 'nowrap' },
};
const chip = (on: boolean, color: string) => ({ padding: '4px 10px', borderRadius: 999, border: `1px solid ${on ? color : '#dbe2ea'}`, background: on ? color : '#fff', color: on ? '#fff' : color, fontFamily: 'inherit', fontSize: 12.5, fontWeight: 800, cursor: 'pointer' } as any);

/** ملخصات المستوى بنموذج الكلية: الدور الأول · الدور الثاني · النهائي العام */
export const RcSummarySheets = ({ departmentId, level, semesterId }: { departmentId: string; level: string; semesterId: string }) => {
  const [kind, setKind] = useState('first'); const [d, setD] = useState<any>(null); const [err, setErr] = useState(''); const [pos, setPos] = useState<string[]>([]); const [q, setQ] = useState('');
  const params = { department_id: departmentId, level, semester_id: semesterId, kind };
  const load = useCallback(async () => {
    setErr(''); setD(null);
    try { setD((await api.get('/rc/summaries/sheet', { params })).data); } catch (e: any) { setErr(e?.response?.data?.detail || 'تعذر جلب الملخص'); }
  }, [departmentId, level, semesterId, kind]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { load(); }, [load]);
  const exportX = async () => {
    try { downloadBlob((await api.get('/rc/summaries/sheet', { params: { ...params, fmt: 'xlsx', pos: pos.join(',') }, responseType: 'blob' })).data, `${KINDS.find((k) => k[0] === kind)![1]} - م${level}.xlsx`); } catch { setErr('فشل التصدير'); }
  };
  const rows = (d?.rows || []).filter((r: any) => (!pos.length || pos.includes(r.pos_key)) && (!q.trim() || r.name.includes(q.trim()) || String(r.reg_no).startsWith(q.trim())));
  const w = d?.subs?.length || 1;
  return (
    <View testID="rc-summary-sheets">
      <View style={[rc.card, { padding: 10, flexDirection: 'row-reverse', alignItems: 'center', gap: 8, flexWrap: 'wrap' }]}>
        {KINDS.map(([k, l]) => <button key={k} onClick={() => { setKind(k); setPos([]); }} data-testid={`rc-ss-kind-${k}`} style={{ ...chip(kind === k, '#1a2540'), borderRadius: 10, padding: '7px 14px', fontSize: 13 }}>{l}</button>)}
        <View style={{ flex: 1 }} />
        <input placeholder="بحث بالاسم أو القيد" value={q} onChange={(e) => setQ(e.target.value)} data-testid="rc-ss-search" style={{ padding: '7px 10px', borderRadius: 8, border: '1px solid #dbe2ea', fontFamily: 'inherit', fontSize: 13, direction: 'rtl', width: 190 }} />
        <Btn icon="download-outline" label="تصدير Excel" color="#9a3412" onPress={exportX} testID="rc-ss-export" />
      </View>
      {!!err && <Text style={{ color: '#c62828', textAlign: 'right', marginBottom: 8 }} testID="rc-ss-error">{err}</Text>}
      {!d ? (!err && <ActivityIndicator style={{ marginTop: 20 }} />) : (<>
        <View style={[rc.card, { padding: 10, flexDirection: 'row-reverse', alignItems: 'center', gap: 8, flexWrap: 'wrap' }]} testID="rc-ss-counts">
          <Text style={{ fontSize: 12.5, fontWeight: '800', color: '#334155' }}>الموقف:</Text>
          <button onClick={() => setPos([])} style={chip(!pos.length, '#1a2540')} data-testid="rc-ss-pos-all">الكل {d.rows.length}</button>
          {POS.filter(([k]) => d.counts[k] > 0).map(([k, l, c]) => <button key={k} onClick={() => setPos(pos.includes(k) ? pos.filter((x) => x !== k) : [...pos, k])} style={chip(pos.includes(k), c)} data-testid={`rc-ss-pos-${k}`}>{l} {d.counts[k]}</button>)}
          {!!d.rule?.repeat_pct && <Text style={{ fontSize: 11.5, color: '#64748b' }}>نسبة الرسوب بالساعات: إعادة فوق {d.rule.repeat_pct}% · فصل فوق {d.rule.dismiss_pct}%{kind !== 'final' ? ' · تظهر درجات المقررات غير الناجحة فقط' : ''}</Text>}
        </View>
        <View style={[rc.card, { overflow: 'hidden' }]}>
          <ScrollBox testID="rc-ss-table">
            <table style={{ borderCollapse: 'collapse', direction: 'rtl', fontFamily: 'inherit', minWidth: '100%' }}>
              <thead>
                <tr>
                  <th style={S.th} rowSpan={2}>م</th><th style={{ ...S.th, minWidth: 200 }} rowSpan={2}>الاسم</th>
                  {d.courses.map((c: any) => <th key={c.key} style={S.th} colSpan={w} rowSpan={w > 1 ? 1 : 2}>{c.name} ({c.units})</th>)}
                  <th style={S.th} rowSpan={2}>الساعات</th><th style={S.th} rowSpan={2}>نسبة الرسوب</th><th style={S.th} rowSpan={2}>موقف الطالب</th>
                </tr>
                {w > 1 && <tr>{d.courses.map((c: any) => d.subs.map((s: string) => <th key={c.key + s} style={{ ...S.th, background: '#f8fafc', fontWeight: 700 }}>{s}</th>))}</tr>}
              </thead>
              <tbody>
                {rows.map((r: any, i: number) => (
                  <tr key={r.student_db_id} data-testid={`rc-ss-row-${r.student_db_id}`}>
                    <td style={{ ...S.td, color: '#94a3b8' }}>{i + 1}</td>
                    <td style={{ ...S.td, textAlign: 'right' }}>{r.name}{r.grace ? <span title="طُبّقت له درجات رأفة" style={{ color: '#7c3aed', fontSize: 11 }}> ✦</span> : null}</td>
                    {r.cells.map((c: any, ci: number) => (c
                      ? c.v.map((v: any, k: number) => <td key={`${ci}-${k}`} style={{ ...S.td, background: c.fail ? '#f8cbad' : undefined }}>{v ?? ''}</td>)
                      : <td key={ci} colSpan={w} style={S.td} />))}
                    <td style={S.td}>{r.units}</td>
                    <td style={S.td}>{r.pct ?? '-'}</td>
                    <td style={{ ...S.td, color: COLOR[r.pos_key], fontWeight: 800 }} data-testid={`rc-ss-pos-cell-${r.student_db_id}`}>{r.position}{r.reason ? <div style={{ fontSize: 10.5, fontWeight: 700 }}>{r.reason}</div> : null}</td>
                  </tr>))}
                {!rows.length && <tr><td colSpan={5 + d.courses.length * w} style={{ ...S.td, color: '#94a3b8', padding: 18 }} data-testid="rc-ss-empty">لا يوجد طلاب في هذا النطاق</td></tr>}
              </tbody>
            </table>
          </ScrollBox>
        </View>
      </>)}
    </View>
  );
};
