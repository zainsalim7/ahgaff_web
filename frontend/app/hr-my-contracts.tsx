import React, { useCallback, useEffect, useState } from 'react';
import api from '../src/services/api';
import { CorrPage, Badge, Empty, Modal, card } from '../src/components/corr/CorrUI';
import { HC_COLOR, hc, money } from '../src/components/hr/contracts/hcUi';
import { HcContractDetail } from '../src/components/hr/contracts/HcContractDetail';

export default function HrMyContracts() {
  const [d, setD] = useState<any>(null); const [open, setOpen] = useState('');
  const load = useCallback(() => api.get(hc('/my')).then((r) => setD(r.data)).catch(() => setD({ items: [] })), []);
  useEffect(() => { load(); }, [load]);
  return (
    <CorrPage title="📝 عقودي ومستحقاتي" subtitle="عقود العمل المرسلة إليك للموافقة، وكشف حسابك، وتأكيد استلام الدفعات" testID="hc-my-page" hideNav loading={!d}>
      {d && (d.items.length === 0 ? <Empty text={d.has_profile === false ? 'لا يوجد ملف إداري مرتبط بحسابك' : 'لا توجد عقود عمل لك حالياً'} /> : d.items.map((c: any) => {
        const pendingPays = (c.ledger || []).filter((x: any) => x.status === 'pending').length;
        return (
          <div key={c.id} onClick={() => setOpen(c.id)} style={{ ...card, cursor: 'pointer', display: 'flex', gap: 12, alignItems: 'center', flexWrap: 'wrap', borderColor: c.status === 'sent' || c.amendment?.status === 'sent' || pendingPays ? '#f59e0b' : '#e6eaf0' }} data-testid={`hc-my-${c.id}`}>
            <div style={{ flex: 1 }}><b>{c.text?.title || 'عقد عمل'} — {c.ref_no}</b><div style={{ fontSize: 12, color: '#64748b' }}>{c.fields?.job_title} · {c.fields?.unit_name}</div>
              {c.status === 'sent' && <div style={{ fontSize: 12, color: '#b45309', fontWeight: 800 }}>بانتظار موافقتك — افتح العقد للمراجعة</div>}
              {c.amendment?.status === 'sent' && <div style={{ fontSize: 12, color: '#b45309', fontWeight: 800 }} data-testid={`hc-my-am-${c.id}`}>ملحق تعديل رقم ({c.amendment.no}) بانتظار توقيعك</div>}
              {pendingPays > 0 && <div style={{ fontSize: 12, color: '#b45309', fontWeight: 800 }}>{pendingPays} مبلغ بانتظار تأكيد استلامك</div>}</div>
            {['issued', 'ended'].includes(c.status) && <div style={{ fontSize: 12.5 }}>الرصيد: <b>{money(c.balance.balance)}</b></div>}
            <Badge text={c.status_ar} color={HC_COLOR[c.status]} />
          </div>);
      }))}
      {open && <Modal title="عقد العمل" onClose={() => { setOpen(''); load(); }} width={960} testID="hc-my-modal"><HcContractDetail id={open} admin={false} onChanged={load} /></Modal>}
    </CorrPage>
  );
}
