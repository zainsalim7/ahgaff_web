import React, { useRef } from 'react';
import { View, Text, ScrollView, TouchableOpacity } from 'react-native';
import { Ionicons } from '@expo/vector-icons';

export type Brand = { id: string; name: string; org_name: string; org_name_en: string; office_name: string; logo: string; header: string; footer: string; contact: string };
export type Tbl = { key: string; title: string; head: { t: string; cs: number; rs: number }[][]; rows: any[][]; labels: number; total: any[] | null; note: string };
const th: React.CSSProperties = { border: '1px solid #64748b', padding: '6px 9px', background: '#475569', color: '#fff', fontWeight: 800, fontSize: 12.5, textAlign: 'center' };
const td: React.CSSProperties = { border: '1px solid #94a3b8', padding: '5px 9px', fontSize: 12.5, textAlign: 'center', color: '#1a2540' };
const val = (c: any) => (c && typeof c === 'object' ? c.v : c);

const span = (rows: any[][], i: number, col: number) => {
  const same = (a: any[], b: any[]) => a.slice(0, col + 1).every((x, k) => x === b[k]);
  if (i > 0 && same(rows[i - 1], rows[i])) return 0;
  let n = 1; while (i + n < rows.length && same(rows[i], rows[i + n])) n++;
  return n;
};

export const brandHtml = (b?: Brand | null) => {
  if (!b) return { head: '', foot: '' };
  const head = b.header ? `<img src="${b.header}" style="width:100%;display:block;margin-bottom:10px"/>`
    : `<div style="display:flex;align-items:center;justify-content:space-between;border-bottom:3px double #1a2540;padding-bottom:8px;margin-bottom:12px"><div style="text-align:right"><div style="font-size:19px;font-weight:800">${b.org_name}</div><div style="font-size:13px">${b.office_name || ''}</div></div>${b.logo ? `<img src="${b.logo}" style="height:78px"/>` : ''}<div style="text-align:left;direction:ltr;font-size:14px;font-weight:700">${b.org_name_en || ''}</div></div>`;
  const foot = b.footer ? `<img src="${b.footer}" style="width:100%;display:block"/>` : b.contact ? `<div style="border-top:1px solid #64748b;padding-top:4px;font-size:11px;text-align:center">${b.contact}</div>` : '';
  return { head, foot };
};

export const SIGN_HTML = `<table style="width:100%;margin-top:34px;border:0"><tr>${['أعدّه', 'راجعه', 'اعتمده'].map((s) => `<td style="border:0;text-align:center;font-size:13px;line-height:2"><b>${s}</b><br/>الاسم: ............................<br/>التوقيع: ............................<br/>التاريخ: ..... / ..... / ..........</td>`).join('')}</tr></table>`;

export const StatTable = ({ t, onExcel, onPdf, onCell, brand, hideTitle, sign }: { t: Tbl; onExcel?: () => void; onPdf?: () => void; onCell?: (f: any, label: string) => void; brand?: Brand | null; hideTitle?: boolean; sign?: boolean }) => {
  const box = useRef<any>(null);
  const merge = Math.max(t.labels - 1, 0);
  const print = () => {
    const w = window.open('', '_blank'); if (!w || !box.current) return;
    const { head, foot } = brandHtml(brand);
    const date = new Date().toLocaleDateString('ar-EG-u-nu-latn', { year: 'numeric', month: 'long', day: 'numeric' });
    w.document.write(`<html dir="rtl"><head><title>${t.title}</title><style>@page{size:A4 landscape;margin:10mm}body{font-family:Tahoma,Arial;margin:0;-webkit-print-color-adjust:exact;print-color-adjust:exact}h3{text-align:center;margin:8px 0 12px}table{border-collapse:collapse;width:100%}button{all:unset}thead{display:table-header-group}tr{page-break-inside:avoid}.foot{margin-top:18px}</style></head><body>${head}<h3>${t.title}</h3>${box.current.innerHTML}<p style="font-size:11.5px">${t.note}</p><p style="font-size:11px;color:#475569">تاريخ الإصدار: ${date}</p>${sign ? SIGN_HTML : ''}<div class="foot">${foot}</div></body></html>`);
    w.document.close(); w.focus(); setTimeout(() => w.print(), 400);
  };
  return (
    <View style={hideTitle ? { paddingTop: 12 } : { backgroundColor: '#fff', borderRadius: 14, padding: 16, marginBottom: 14, borderWidth: 1, borderColor: '#e2e8f0' }} testID={`stc-table-${t.key}`}>
      <View style={{ flexDirection: 'row-reverse', justifyContent: 'space-between', alignItems: 'center', gap: 10, flexWrap: 'wrap', marginBottom: 10 }}>
        <Text style={{ textAlign: 'right', fontWeight: '800', color: '#1a2540', fontSize: 15, flex: 1 }}>{hideTitle ? '' : t.title}</Text>
        {onExcel && (
          <TouchableOpacity onPress={onExcel} testID={`stc-excel-${t.key}`} style={{ flexDirection: 'row-reverse', gap: 5, alignItems: 'center', borderWidth: 1, borderColor: '#0f766e', borderRadius: 999, paddingVertical: 6, paddingHorizontal: 12 }}>
          <Ionicons name="download-outline" size={14} color="#0f766e" /><Text style={{ color: '#0f766e', fontWeight: '800', fontSize: 12.5 }}>Excel</Text>
        </TouchableOpacity>
        )}
        {onPdf && (
          <TouchableOpacity onPress={onPdf} testID={`stc-pdf-${t.key}`} style={{ flexDirection: 'row-reverse', gap: 5, alignItems: 'center', borderWidth: 1, borderColor: '#b91c1c', borderRadius: 999, paddingVertical: 6, paddingHorizontal: 12 }}>
            <Ionicons name="document-text-outline" size={14} color="#b91c1c" /><Text style={{ color: '#b91c1c', fontWeight: '800', fontSize: 12.5 }}>PDF</Text>
          </TouchableOpacity>
        )}
        <TouchableOpacity onPress={print} testID={`stc-print-${t.key}`} style={{ flexDirection: 'row-reverse', gap: 5, alignItems: 'center', backgroundColor: '#1a2540', borderRadius: 999, paddingVertical: 6, paddingHorizontal: 12 }}>
          <Ionicons name="print-outline" size={14} color="#fff" /><Text style={{ color: '#fff', fontWeight: '800', fontSize: 12.5 }}>طباعة</Text>
        </TouchableOpacity>
      </View>
      {!t.rows.length ? <Text style={{ textAlign: 'right', color: '#64748b', fontSize: 12.5 }}>لا بيانات لهذا الجدول.</Text> : (
        <ScrollView horizontal contentContainerStyle={{ minWidth: '100%' }}>
          <div ref={box} style={{ width: '100%' }}>
            <table style={{ borderCollapse: 'collapse', direction: 'rtl', width: '100%' }}>
              <thead>{t.head.map((hr, i) => <tr key={i}>{hr.map((h, k) => <th key={k} style={th} colSpan={h.cs} rowSpan={h.rs}>{h.t}</th>)}</tr>)}</thead>
              <tbody>
                {t.rows.map((r, i) => (
                  <tr key={i} data-testid={`stc-row-${t.key}-${i}`}>
                    {r.map((c, k) => {
                      if (k < merge) { const s = span(t.rows, i, k); return s ? <td key={k} style={{ ...td, fontWeight: 800 }} rowSpan={s}>{c}</td> : null; }
                      if (c && typeof c === 'object' && onCell) return (
                        <td key={k} style={td}><button onClick={() => onCell(c.f, `${r.slice(0, t.labels).join(' · ')} · ${t.head[t.head.length - 1][k]?.t || t.head[0][k]?.t || ''}`)} data-testid={`stc-cell-${t.key}-${i}-${k}`}
                          style={{ all: 'unset', cursor: 'pointer', color: '#1565c0', fontWeight: 800, textDecoration: 'underline' }}>{c.v}</button></td>);
                      return <td key={k} style={td}>{val(c)}</td>;
                    })}
                  </tr>
                ))}
                {t.total && <tr data-testid={`stc-total-${t.key}`}><td style={th} colSpan={t.labels}>الإجمالي</td>{t.total.slice(t.labels).map((c, k) => <td key={k} style={th}>{c}</td>)}</tr>}
              </tbody>
            </table>
          </div>
        </ScrollView>
      )}
      {!!t.note && <Text style={{ textAlign: 'right', color: '#64748b', fontSize: 12, marginTop: 8 }}>{t.note}</Text>}
    </View>
  );
};
