import React, { useEffect, useRef, useState } from 'react';
import { btn } from '../corr/CorrUI';

/** لوحة توقيع بالإصبع/الفأرة — تعيد PNG بخلفية شفافة */
export const SignaturePad = ({ onChange, testID = 'sig-pad' }: { onChange: (png: string) => void; testID?: string }) => {
  const ref = useRef<HTMLCanvasElement | null>(null); const drawing = useRef(false); const inked = useRef(0);
  useEffect(() => {
    const cv = ref.current; if (!cv) return;
    const r = window.devicePixelRatio || 1; cv.width = cv.clientWidth * r; cv.height = cv.clientHeight * r;
    const g = cv.getContext('2d')!; g.scale(r, r); g.lineWidth = 2.6; g.lineCap = 'round'; g.lineJoin = 'round'; g.strokeStyle = '#0b1f4d';
  }, []);
  const pos = (e: React.PointerEvent) => { const b = ref.current!.getBoundingClientRect(); return [e.clientX - b.left, e.clientY - b.top]; };
  const down = (e: React.PointerEvent) => { e.preventDefault(); ref.current!.setPointerCapture(e.pointerId); drawing.current = true; const [x, y] = pos(e); const g = ref.current!.getContext('2d')!; g.beginPath(); g.moveTo(x, y); };
  const move = (e: React.PointerEvent) => { if (!drawing.current) return; const [x, y] = pos(e); const g = ref.current!.getContext('2d')!; g.lineTo(x, y); g.stroke(); inked.current += 1; };
  const up = () => { if (!drawing.current) return; drawing.current = false; onChange(inked.current > 12 ? ref.current!.toDataURL('image/png') : ''); };
  const clear = () => { const cv = ref.current!; cv.getContext('2d')!.clearRect(0, 0, cv.width, cv.height); inked.current = 0; onChange(''); };
  return (
    <div data-testid={testID}>
      <canvas ref={ref} onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerLeave={up}
        style={{ width: '100%', height: 190, border: '2px dashed #94a3b8', borderRadius: 12, background: '#fff', touchAction: 'none', cursor: 'crosshair' }} data-testid={`${testID}-canvas`} />
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginTop: 6 }}>
        <span style={{ fontSize: 11.5, color: '#64748b' }}>وقّع داخل المربع بإصبعك أو بالفأرة</span>
        <button type="button" onClick={clear} style={btn('#f1f5f9', { color: '#0f2440', padding: '4px 12px' })} data-testid={`${testID}-clear`}>مسح</button>
      </div>
    </div>
  );
};

/** تأكيد هوية صاحب الجهاز بالبصمة/الوجه (لا تُرسل ولا تُحفظ أي بيانات حيوية) */
export const deviceBiometric = async (): Promise<'verified' | 'unavailable' | 'cancelled'> => {
  const PK: any = (window as any).PublicKeyCredential;
  try { if (!PK || !window.isSecureContext || !(await PK.isUserVerifyingPlatformAuthenticatorAvailable())) return 'unavailable'; } catch { return 'unavailable'; }
  try {
    const rnd = (n: number) => crypto.getRandomValues(new Uint8Array(n));
    await navigator.credentials.create({ publicKey: { challenge: rnd(32), rp: { name: 'توقيع العقود' }, user: { id: rnd(16), name: 'signer', displayName: 'signer' },
      pubKeyCredParams: [{ type: 'public-key', alg: -7 }, { type: 'public-key', alg: -257 }], timeout: 60000,
      authenticatorSelection: { authenticatorAttachment: 'platform', userVerification: 'required', residentKey: 'discouraged' }, attestation: 'none' } } as any);
    return 'verified';
  } catch (e: any) { return e?.name === 'NotAllowedError' ? 'cancelled' : 'unavailable'; }
};

export const deviceName = () => { const ua = navigator.userAgent; const os = /Android[^;)]*/.exec(ua)?.[0] || /iPhone OS [\d_]+/.exec(ua)?.[0]?.replace(/_/g, '.') || /Windows NT [\d.]+/.exec(ua)?.[0] || /Mac OS X [\d_]+/.exec(ua)?.[0]?.replace(/_/g, '.') || 'متصفح';
  const br = /Edg\//.test(ua) ? 'Edge' : /Chrome\//.test(ua) ? 'Chrome' : /Safari\//.test(ua) ? 'Safari' : /Firefox\//.test(ua) ? 'Firefox' : ''; return `${os}${br ? ` · ${br}` : ''}`.slice(0, 120); };
