import React from 'react';
import { Badge, btn, card } from '../../corr/CorrUI';
import { hcPdf } from './hcUi';

const AM_COLOR: Record<string, string> = { sent: '#d97706', returned: '#b45309', accepted: '#0891b2' };

/** ملحق التعديل الحالي + سجل الملاحق المعمّدة */
export const HcAmendments = ({ c, admin, onAct, onSign, onEdit }: { c: any; admin: boolean; onAct: (path: string, body?: any, confirm?: string) => void; onSign: () => void; onEdit: () => void }) => {
  const a = c.amendment; const done = c.amendments || [];
  if (!a && !done.length) return null;
  const ret = () => { const note = window.prompt('اكتب ملاحظتك على الملحق:'); if (note?.trim()) onAct('/amendment/return', { note }); };
  return (
    <div style={{ ...card, borderColor: a ? '#f59e0b' : '#e6eaf0' }} data-testid="hc-amendments">
      {a && <div data-testid="hc-am-pending">
        <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
          <b>ملحق تعديل رقم ({a.no})</b><Badge text={a.status_ar} color={AM_COLOR[a.status]} testID="hc-am-status" /><span style={{ flex: 1 }} />
          <button onClick={() => hcPdf(`/${c.id}/amendment/pdf`, `ملحق-${a.no}-${c.ref_no}.pdf`)} style={btn('#475569')} data-testid="hc-am-pdf">PDF الملحق</button>
          {admin && ['sent', 'returned'].includes(a.status) && <button onClick={onEdit} style={btn('#f1f5f9', { color: '#0f2440' })} data-testid="hc-am-edit">تعديل الملحق</button>}
          {admin && a.status === 'accepted' && <button onClick={() => onAct('/amendment/issue', undefined, 'تعميد الملحق؟ تُطبَّق التعديلات على العقد فوراً')} style={btn('#16a34a')} data-testid="hc-am-issue">تعميد الملحق</button>}
          {admin && <button onClick={() => onAct('/amendment/cancel', undefined, 'إلغاء ملحق التعديل؟ يبقى العقد ببنوده الحالية')} style={btn('#fee2e2', { color: '#b91c1c' })} data-testid="hc-am-cancel">إلغاء الملحق</button>}
          {!admin && a.status === 'sent' && <><button onClick={onSign} style={btn('#16a34a')} data-testid="hc-am-sign">توقيع الملحق</button>
            <button onClick={ret} style={btn('#fee2e2', { color: '#b91c1c' })} data-testid="hc-am-return">إعادته بملاحظة</button></>}
        </div>
        <div style={{ fontSize: 12.5, marginTop: 6 }}><span style={{ color: '#64748b' }}>السبب: </span>{a.note}</div>
        <ul style={{ fontSize: 12.5, margin: '6px 0', paddingInlineStart: 18 }} data-testid="hc-am-changes">{(a.changes || []).map((x: string, i: number) => <li key={i}>{x}</li>)}</ul>
        {a.employee_note && a.status === 'returned' && <div style={{ fontSize: 12.5, color: '#b45309' }} data-testid="hc-am-note">ملاحظة الموظف: {a.employee_note}</div>}
        {a.employee_signature && <div style={{ fontSize: 12, color: '#0f766e' }}>وقّع الموظف {a.employee_signature.at?.slice(0, 16).replace('T', ' ')} · رمز التحقق {a.employee_signature.code}</div>}
        {!admin && a.status === 'sent' && <div style={{ fontSize: 12, color: '#64748b' }}>العقد سارٍ ببنوده الحالية حتى توقيعك على الملحق وتعميده.</div>}
      </div>}
      {done.length > 0 && <div style={{ marginTop: a ? 10 : 0 }} data-testid="hc-am-history"><b style={{ fontSize: 13 }}>الملاحق المعمّدة</b>
        {done.map((x: any) => <div key={x.no} style={{ display: 'flex', gap: 8, alignItems: 'center', fontSize: 12.5, padding: '5px 0', borderTop: '1px solid #f1f5f9' }}>
          <span style={{ flex: 1 }}>ملحق ({x.no}) — {x.note} · عُمِّد {x.issued_at?.slice(0, 10)}</span>
          <button onClick={() => hcPdf(`/${c.id}/amendment/pdf?no=${x.no}`, `ملحق-${x.no}-${c.ref_no}.pdf`)} style={btn('#f1f5f9', { color: '#0f2440', padding: '3px 10px' })} data-testid={`hc-am-pdf-${x.no}`}>PDF</button></div>)}
      </div>}
    </div>
  );
};
