import React, { useCallback, useEffect, useState } from 'react';
import api from '../../../services/api';
import { btn, card, inp, lbl } from '../../corr/CorrUI';
import { errOf, hc } from './hcUi';
import { VpFirstParty } from '../../vp/VpFirstParty';

export const HcSettings = ({ meta, onSaved }: { meta: any; onSaved: () => void }) => {
  const [f, setF] = useState<any>({ ...meta.settings }); const [msg, setMsg] = useState('');
  const [unit, setUnit] = useState<string>(meta.owner || ''); const [own, setOwn] = useState<boolean>(meta.own !== false);
  const owners: any[] = meta.owners || [];
  const q = unit ? `?unit_id=${unit}` : '';
  const load = useCallback((id: string) => api.get(hc('/settings'), { params: id ? { unit_id: id } : {} }).then((r) => { setF({ ...r.data.settings }); setOwn(r.data.own); }).catch((e) => setMsg(errOf(e))), []);
  useEffect(() => { if (unit !== (meta.owner || '')) load(unit); }, [unit]); // eslint-disable-line react-hooks/exhaustive-deps
  const pre = (p: string) => hc(p) + (p.startsWith('/settings/first-party') ? q : '');
  const txt = (k: string, l: string) => <div style={{ flex: 1, minWidth: 220 }}><span style={lbl}>{l}</span><input style={inp} value={f[k] || ''} onChange={(e) => setF({ ...f, [k]: e.target.value })} data-testid={`hc-set-${k}`} /></div>;
  const save = async () => { try { await api.put(hc('/settings') + q, f); setMsg('تم الحفظ'); await load(unit); onSaved(); } catch (e) { setMsg(errOf(e)); } };
  return (<>
    <div style={card} data-testid="hc-settings">
      {owners.length > 0 && <div style={{ marginBottom: 12 }}><span style={lbl}>الجهة صاحبة هذه الإعدادات (كل جهة لها ممثلها وتوقيعها وختمها)</span>
        <select style={inp} value={unit} onChange={(e) => { setMsg(''); setUnit(e.target.value); }} data-testid="hc-set-owner">
          {owners.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}</select>
        {!own && <div style={{ marginTop: 6, color: '#b45309', fontWeight: 700, fontSize: 12.5 }} data-testid="hc-set-inherited">هذه الجهة ليس لها إعدادات خاصة بعد وتُطبَّق على عقودها إعدادات الجهة الأعلى. عند الحفظ أو رفع التوقيع تصبح لها إعداداتها الخاصة، ويلزم إدخال ممثلها ورفع توقيعها وختمها قبل إرسال أي عقد.</div>}
      </div>}
      <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
        {txt('first_party_org', 'جهة العمل (الطرف الأول)')}{txt('first_party_name', 'ممثل جهة العمل (افتراضي)')}{txt('first_party_title', 'صفته (افتراضي)')}
        {txt('currency', 'العملة')}{txt('default_pay_method', 'طريقة صرف الراتب الافتراضية')}
        <div style={{ flex: 1, minWidth: 220 }}><span style={lbl}>الكليشة (من سجل الخطابات) للعقد وكشف الحساب والسندات</span>
          <select style={inp} value={f.letterhead_id || ''} onChange={(e) => setF({ ...f, letterhead_id: e.target.value })} data-testid="hc-set-letterhead">
            <option value="">الكليشة الافتراضية</option>{meta.letterheads.map((l: any) => <option key={l.id} value={l.id}>{l.name}</option>)}</select></div>
      </div>
      <div style={{ display: 'flex', gap: 10, alignItems: 'center', marginTop: 12 }}><button onClick={save} style={btn('#0f2440')} data-testid="hc-set-save">حفظ الإعدادات</button><span style={{ fontWeight: 700 }} data-testid="hc-set-msg">{msg}</span></div>
    </div>
    <VpFirstParty settings={f} onChanged={() => { load(unit); onSaved(); }} pre={pre} title="توقيع الطرف الأول وختم شؤون الموظفين" stampLabel="ختم شؤون الموظفين"
      desc="يُطبعان في PDF عقد العمل وملاحق التعديل من لحظة إرسالها للموظف (مع اسم ممثل جهة العمل وصفته وتاريخ الإرسال)، وفي ذيل كشف «له وما عليه». لا يُرسل عقد أو ملحق قبل رفعهما، وتغييرهما لاحقاً لا يغيّر ما أُرسل سابقاً." />
  </>);
};
