import React, { useCallback, useEffect, useState } from 'react';
import api from '../src/services/api';
import { useAuth } from '../src/contexts/AuthContext';
import { CorrPage, Badge, Empty, Modal, btn, card, inp, td, th } from '../src/components/corr/CorrUI';
import { HC_COLOR, errOf, hc, money } from '../src/components/hr/contracts/hcUi';
import { HcContractForm } from '../src/components/hr/contracts/HcContractForm';
import { HcContractDetail } from '../src/components/hr/contracts/HcContractDetail';
import { HcTemplates } from '../src/components/hr/contracts/HcTemplates';
import { HcSettings } from '../src/components/hr/contracts/HcSettings';
import { HcPayReport } from '../src/components/hr/contracts/HcPayReport';
import { BulkBar, BulkAction, SelBox, useSelection } from '../src/components/corr/BulkBar';

const ContractsTab = ({ meta }: { meta: any }) => {
  const [f, setF] = useState({ status: '', q: '' }); const [data, setData] = useState<any>({ items: [], counts: {} });
  const [edit, setEdit] = useState<any>(null); const [open, setOpen] = useState(''); const [err, setErr] = useState('');
  const load = useCallback(() => api.get(hc(''), { params: f }).then((r) => { setData(r.data); setErr(''); }).catch((e) => setErr(errOf(e))), [f]);
  useEffect(() => { const t = setTimeout(load, 250); return () => clearTimeout(t); }, [load]);
  const S = useSelection();
  useEffect(() => S.clear(), [f]); // eslint-disable-line react-hooks/exhaustive-deps
  const BA: BulkAction[] = [
    { key: 'send', label: 'إرسال للموظف للموافقة', color: '#d97706', ok: (c) => ['draft', 'returned'].includes(c.status), run: (c) => api.post(hc(`/${c.id}/send`)) },
    { key: 'issue', label: 'تعميد العقد', color: '#16a34a', ok: (c) => c.status === 'employee_accepted', run: (c) => api.post(hc(`/${c.id}/issue`)), confirm: 'تعميد العقود (تصبح ملزمة للطرفين)' }];
  const selItems = data.items.filter((c: any) => S.sel.has(c.id)); const allSel = data.items.length > 0 && data.items.every((c: any) => S.sel.has(c.id));
  return (
    <div data-testid="hc-contracts-tab">
      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginBottom: 12 }}>
        {Object.entries(meta.statuses).map(([k, l]: any) => (
          <div key={k} onClick={() => setF({ ...f, status: f.status === k ? '' : k })} style={{ ...card, flex: 1, minWidth: 120, marginBottom: 0, cursor: 'pointer', textAlign: 'center', borderWidth: 2, borderColor: f.status === k ? HC_COLOR[k] : '#e6eaf0' }} data-testid={`hc-kpi-${k}`}>
            <div style={{ fontSize: 11.5, color: '#64748b' }}>{l}</div><div style={{ fontSize: 22, fontWeight: 900, color: HC_COLOR[k] }}>{data.counts[k] || 0}</div></div>))}
      </div>
      <div style={card}>
        <div style={{ display: 'flex', gap: 8, marginBottom: 10 }}>
          <input style={{ ...inp, width: 280 }} placeholder="بحث بالموظف / الرقم الوظيفي / رقم العقد" value={f.q} onChange={(e) => setF({ ...f, q: e.target.value })} data-testid="hc-search" />
          <span style={{ flex: 1 }} />
          <button onClick={() => setEdit({})} style={btn('#16a34a')} data-testid="hc-new">+ عقد جديد</button>
        </div>
        {!!err && <div style={{ color: '#b91c1c' }} data-testid="hc-error">{err}</div>}
        <BulkBar items={selItems} actions={BA} onClear={S.clear} onDone={load} prefix="hc" />
        {data.items.length === 0 ? <Empty text="لا توجد عقود" /> : (
          <div style={{ overflowX: 'auto' }}><table style={{ width: '100%', borderCollapse: 'collapse' }}>
            <thead><tr><th style={{ ...th, width: 30 }}><SelBox checked={allSel} onChange={(v) => S.setMany(data.items.map((c: any) => c.id), v)} testID="hc-sel-all" /></th>{['رقم العقد', 'الموظف', 'المسمى / الوحدة', 'المباشرة', 'الراتب', 'له / عليه / الرصيد', 'الحالة'].map((h) => <th key={h} style={th}>{h}</th>)}</tr></thead>
            <tbody>{data.items.map((c: any) => (
              <tr key={c.id} onClick={() => setOpen(c.id)} style={{ cursor: 'pointer', background: S.sel.has(c.id) ? '#f0f9ff' : undefined }} data-testid={`hc-row-${c.id}`}>
                <td style={td}><SelBox checked={S.sel.has(c.id)} onChange={() => S.toggle(c.id)} testID={`hc-sel-${c.id}`} /></td>
                <td style={{ ...td, fontWeight: 800 }}>{c.ref_no}</td><td style={td}>{c.employee_name}<div style={{ fontSize: 10.5, color: '#64748b' }}>{c.employee_no}</div></td>
                <td style={td}>{c.fields?.job_title}<div style={{ fontSize: 10.5, color: '#64748b' }}>{c.fields?.unit_name}</div></td>
                <td style={td}>{c.fields?.start_date || '—'}</td><td style={td}>{money(+c.fields?.salary || 0)}</td>
                <td style={td}>{money(c.balance.credit)} / {money(c.balance.debit)}<div style={{ fontWeight: 800 }}>{money(c.balance.balance)}{c.balance.pending ? <span style={{ color: '#d97706', fontSize: 10.5 }}> · معلّق {money(c.balance.pending)}</span> : null}</div></td>
                <td style={td}><Badge text={c.status_ar} color={HC_COLOR[c.status]} /></td>
              </tr>))}</tbody>
          </table></div>)}
      </div>
      {edit && <Modal title={edit._amend ? `ملحق تعديل على العقد ${edit.ref_no}` : edit.id ? `تعديل العقد ${edit.ref_no}` : 'عقد عمل جديد'} onClose={() => setEdit(null)} width={960} testID="hc-form-modal" closeOnOverlay={false}>
        <HcContractForm initial={edit.id ? edit : undefined} meta={meta} onDone={() => { setEdit(null); load(); }} /></Modal>}
      {open && !edit && <Modal title="تفاصيل عقد العمل" onClose={() => setOpen('')} width={980} testID="hc-detail-modal">
        <HcContractDetail id={open} meta={meta} admin onEdit={(c) => setEdit(c)} onChanged={() => { load(); }} onDeleted={() => setOpen('')} /></Modal>}
    </div>
  );
};

export default function HrContractsPage() {
  const { hasPermission } = useAuth();
  const allowed = hasPermission('hr_manage_contracts');
  const [tab, setTab] = useState<'contracts' | 'pay' | 'templates' | 'settings'>('contracts'); const [meta, setMeta] = useState<any>(null);
  const loadMeta = useCallback(() => api.get(hc('/settings')).then((r) => setMeta(r.data)).catch(() => {}), []);
  useEffect(() => { if (allowed) loadMeta(); }, [allowed, loadMeta]);
  const tabs: [typeof tab, string][] = [['contracts', 'العقود'], ['pay', 'المستلم والمدفوع'], ['templates', 'نماذج العقود'], ['settings', 'الإعدادات']];
  return (
    <CorrPage title="📝 عقود الموظفين" subtitle="إعداد عقود العمل من نماذج قابلة للتعديل، موافقة الموظف ثم التعميد، والمستحقات والدفعات وكشف الحساب والسندات" testID="hc-page" hideNav loading={allowed && !meta}>
      {!allowed ? <Empty text="ليس لديك صلاحية إدارة عقود الموظفين" /> : meta && (<>
        <div style={{ display: 'flex', gap: 6, marginBottom: 12, direction: 'rtl' }}>
          {tabs.map(([k, l]) => <button key={k} onClick={() => setTab(k)} style={btn(tab === k ? '#0f2440' : '#e2e8f0', { color: tab === k ? '#fff' : '#0f2440' })} data-testid={`hc-tab-${k}`}>{l}</button>)}
        </div>
        {tab === 'contracts' && <ContractsTab meta={meta} />}
        {tab === 'pay' && <HcPayReport />}
        {tab === 'templates' && <HcTemplates vars={meta.vars} />}
        {tab === 'settings' && <HcSettings meta={meta} onSaved={loadMeta} />}
      </>)}
    </CorrPage>
  );
}
