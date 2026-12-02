import React, { useState } from 'react';
import api from '../../../services/api';
import { Modal, btn } from '../../corr/CorrUI';
import { SignaturePad, deviceBiometric, deviceName } from '../../common/SignaturePad';
import { errOf, hc } from './hcUi';

/** موافقة الموظف = توقيع بالإصبع + تأكيد البصمة إن دعمها الجهاز */
export const HcSignModal = ({ path, title, onClose, onDone }: { path: string; title: string; onClose: () => void; onDone: () => void }) => {
  const [png, setPng] = useState(''); const [ok, setOk] = useState(false); const [busy, setBusy] = useState(false); const [err, setErr] = useState('');
  const submit = async () => {
    setErr(''); setBusy(true);
    try {
      const bio = await deviceBiometric();
      if (bio === 'cancelled') { setErr('لم يتم تأكيد البصمة — أعد المحاولة'); return; }
      await api.post(hc(path), { signature: png, biometric: bio, device: deviceName() });
      onDone();
    } catch (e) { setErr(errOf(e)); } finally { setBusy(false); }
  };
  return (
    <Modal title={title} onClose={onClose} width={560} testID="hc-sign-modal" closeOnOverlay={false}>
      <div style={{ direction: 'rtl' }}>
        <SignaturePad onChange={setPng} testID="hc-sign-pad" />
        <label style={{ display: 'flex', gap: 8, alignItems: 'flex-start', marginTop: 12, fontSize: 13 }}>
          <input type="checkbox" checked={ok} onChange={(e) => setOk(e.target.checked)} data-testid="hc-sign-consent" />
          أقرّ بأنني اطلعت على جميع البنود ووافقت عليها، وأن هذا توقيعي الإلكتروني الملزم.
        </label>
        <div style={{ fontSize: 11.5, color: '#64748b', marginTop: 6 }}>إن كان جهازك يدعم البصمة أو الوجه سيُطلب تأكيدها — لا تُحفظ بيانات البصمة، بل نتيجة التحقق فقط.</div>
        {!!err && <div style={{ color: '#b91c1c', fontWeight: 700, marginTop: 8 }} data-testid="hc-sign-error">{err}</div>}
        <button onClick={submit} disabled={!png || !ok || busy} style={btn('#16a34a', { marginTop: 12, width: '100%', opacity: !png || !ok || busy ? 0.55 : 1 })} data-testid="hc-sign-submit">
          {busy ? 'جارٍ التوقيع…' : 'توقيع وموافقة'}</button>
      </div>
    </Modal>
  );
};
