import api from '../../../services/api';
import { downloadBlob } from '../../../utils/exportName';
import { serverName } from '../../vp/vpUi';

export const hc = (p = '') => `/hr/contracts${p}`;
export const HC_COLOR: Record<string, string> = { draft: '#64748b', sent: '#d97706', returned: '#b45309', employee_accepted: '#0891b2', issued: '#16a34a', ended: '#2563eb' };
export const PAY_COLOR: Record<string, string> = { pending: '#d97706', received: '#16a34a', disputed: '#b91c1c' };
export const PAY_AR: Record<string, string> = { pending: 'بانتظار تأكيد الموظف', received: 'مستلم', disputed: 'اعترض الموظف' };
export const money = (v: number) => (v || 0).toLocaleString('en-US', { maximumFractionDigits: 0 });
export const errOf = (e: any, d = 'تعذر تنفيذ العملية') => e?.response?.data?.detail || d;
export const hcPdf = async (path: string, name: string) => { try { const r = await api.get(hc(path), { responseType: 'blob' }); downloadBlob(r.data, serverName(r, name), 'application/pdf'); } catch { window.alert('تعذر تنزيل الملف'); } };
export const today = () => { const d = new Date(); return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10); };
export type HcText = { title: string; intro: string; clauses: { title: string; body: string }[]; closing: string; signatures: string[] };
