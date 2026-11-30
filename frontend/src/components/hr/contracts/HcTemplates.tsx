import React, { useCallback, useEffect, useState } from 'react';
import api from '../../../services/api';
import { Empty, btn, card, inp, lbl } from '../../corr/CorrUI';
import { HcTextEditor } from './HcTextEditor';
import { errOf, hc, hcPdf } from './hcUi';

export const HcTemplates = ({ vars }: { vars: Record<string, string> }) => {
  const [list, setList] = useState<any[]>([]); const [edit, setEdit] = useState<any>(null); const [msg, setMsg] = useState('');
  const load = useCallback(() => api.get(hc('/templates')).then((r) => setList(r.data)).catch((e) => setMsg(errOf(e))), []);
  useEffect(() => { load(); }, [load]);
  const save = async () => {
    setMsg('');
    try { if (edit.id) await api.put(hc(`/templates/${edit.id}`), edit); else await api.post(hc('/templates'), edit); setEdit(null); load(); setMsg('تم حفظ النموذج'); } catch (e) { setMsg(errOf(e)); }
  };
  const del = async (t: any) => { if (!window.confirm(`حذف النموذج «${t.name}»؟ (العقود القائمة لا تتأثر)`)) return; try { await api.delete(hc(`/templates/${t.id}`)); load(); } catch (e) { setMsg(errOf(e)); } };
  const copy = (t: any) => { const { id, created_at, updated_at, ...rest } = t; setEdit({ ...JSON.parse(JSON.stringify(rest)), name: `${t.name} (نسخة)` }); };
  if (edit) return (
    <div style={card} data-testid="hc-tpl-form">
      <div style={{ display: 'flex', gap: 10 }}>
        <div style={{ flex: 2 }}><span style={lbl}>اسم النموذج</span><input style={inp} value={edit.name} onChange={(e) => setEdit({ ...edit, name: e.target.value })} data-testid="hc-tpl-name" /></div>
        <div style={{ flex: 1 }}><span style={lbl}>نوع التعاقد الافتراضي</span><select style={inp} value={edit.pay_type || 'monthly'} onChange={(e) => setEdit({ ...edit, pay_type: e.target.value })} data-testid="hc-tpl-pay_type">
          <option value="monthly">راتب شهري</option><option value="hourly">بالساعة</option><option value="piece">عمل مقطوع</option></select></div>
      </div>
      <div style={{ marginTop: 8 }}><HcTextEditor value={edit} onChange={(v) => setEdit({ ...edit, ...v })} vars={vars} /></div>
      <div style={{ display: 'flex', gap: 8, marginTop: 12, alignItems: 'center' }}>
        <button onClick={save} style={btn('#0f2440')} data-testid="hc-tpl-save">حفظ النموذج</button>
        <button onClick={() => setEdit(null)} style={btn('#e2e8f0', { color: '#0f2440' })} data-testid="hc-tpl-cancel">إلغاء</button>
        <span style={{ fontWeight: 700, color: '#b91c1c' }} data-testid="hc-tpl-msg">{msg}</span>
      </div>
    </div>);
  return (
    <div style={card} data-testid="hc-templates">
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 10 }}>
        <strong>نماذج العقود</strong><span style={{ fontSize: 11.5, color: '#64748b' }}>يُنسخ نص النموذج إلى العقد عند إنشائه، ويمكن تعديله لكل عقد</span>
        <span style={{ flex: 1 }} />
        <button onClick={() => setEdit({ name: '', title: 'عقد عمل', intro: '', clauses: [{ title: 'المادة (1): ', body: '' }], closing: '', signatures: [] })} style={btn('#16a34a')} data-testid="hc-tpl-new">+ نموذج جديد</button>
      </div>
      {!!msg && <div style={{ fontWeight: 700, marginBottom: 6 }} data-testid="hc-tpl-list-msg">{msg}</div>}
      {list.length === 0 ? <Empty text="لا توجد نماذج" /> : list.map((t) => (
        <div key={t.id} style={{ display: 'flex', gap: 8, alignItems: 'center', padding: '8px 0', borderTop: '1px solid #eef0f3' }} data-testid={`hc-tpl-${t.id}`}>
          <div style={{ flex: 1 }}><b>{t.name}</b><div style={{ fontSize: 11.5, color: '#64748b' }}>{({ monthly: 'راتب شهري', hourly: 'بالساعة', piece: 'عمل مقطوع' } as any)[t.pay_type || 'monthly']} · {t.title} · {t.clauses?.length || 0} مادة · {t.signatures?.length || 0} خانة توقيع</div></div>
          <button onClick={() => hcPdf(`/templates/${t.id}/preview`, `نموذج-${t.name}.pdf`)} style={btn('#e0f2fe', { color: '#075985' })} data-testid={`hc-tpl-preview-${t.id}`}>معاينة PDF</button>
          <button onClick={() => setEdit(JSON.parse(JSON.stringify(t)))} style={btn('#f1f5f9', { color: '#0f2440' })} data-testid={`hc-tpl-edit-${t.id}`}>تعديل</button>
          <button onClick={() => copy(t)} style={btn('#f1f5f9', { color: '#0f2440' })} data-testid={`hc-tpl-copy-${t.id}`}>نسخ</button>
          <button onClick={() => del(t)} style={btn('#fee2e2', { color: '#b91c1c' })} data-testid={`hc-tpl-del-${t.id}`}>حذف</button>
        </div>))}
    </div>
  );
};
