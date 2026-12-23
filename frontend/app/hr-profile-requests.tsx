import React, { useEffect, useState, useCallback } from 'react';
import { View, Text, ScrollView } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { goBack } from '../src/utils/navigation';
import { hrAPI } from '../src/services/api';
import { useAuth } from '../src/contexts/AuthContext';
import { ReportHero, ReportKpis, ReportEmpty, reportPage } from '../src/components/reports/ReportShell';
import { Tabs, Badge, Th, td, table, btn, inp, Field, Modal, alertErr } from '../src/components/hr/ui';

const COLOR: Record<string, string> = { pending: '#f97316', approved: '#16a34a', rejected: '#dc2626', cancelled: '#64748b' };

/** نموذج الموظف: يعرض بياناته الحالية ويكتب الجديدة */
const RequestForm: React.FC<{ meta: any; onClose: () => void; onDone: (m: string) => void }> = ({ meta, onClose, onDone }) => {
  const [current, setCurrent] = useState<any>({});
  const [vals, setVals] = useState<any>({});
  const [my, setMy] = useState<any>({});
  const [atts, setAtts] = useState<any[]>([]);
  const attach = async (e: any) => { const f = e.target.files?.[0]; if (!f) return; setBusy(true); try { const r = await hrAPI.profileReqAttach(f); setAtts((p) => [...p, r.data]); } catch (er) { alertErr(er); } finally { setBusy(false); e.target.value = ''; } };
  useEffect(() => {
    hrAPI.myProfileReqs().then((r) => {
      if (!r.data.profile) { window.alert('لا يوجد ملف إداري مرتبط بحسابك'); onClose(); return; }
      if (r.data.has_pending) { window.alert('لديك طلب تعديل معلّق — انتظر قراره أو ألغِه أولاً'); onClose(); return; }
      setCurrent(r.data.current || {}); setVals({ ...(r.data.current || {}) }); setMy(r.data);
    }).catch((e) => { alertErr(e); onClose(); });
  }, []);
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const fields: Record<string, string> = my.fields || meta?.fields || {};
  const missing: string[] = [...(my.missing || []), ...(my.recommended_missing || [])];
  const order = [...Object.keys(fields).filter((k) => missing.includes(k)), ...Object.keys(fields).filter((k) => !missing.includes(k))];
  const needAtt = (meta?.attachment_required || []).filter((k: string) => String(vals[k] || '').trim() !== String(current[k] || '').trim() && vals[k]);
  const changed = Object.keys(fields).filter((k) => String(vals[k] || '').trim() !== String(current[k] || '').trim());
  const submit = async () => {
    if (!changed.length) return window.alert('لم تغيّر أي بيانات');
    if (needAtt.length && !atts.length) return window.alert(`أرفق صورة المستند المؤيِّد لتعديل: ${needAtt.map((k: string) => fields[k]).join('، ')}`);
    setBusy(true);
    try { await hrAPI.requestProfileChange({ changes: Object.fromEntries(changed.map((k) => [k, vals[k]])), note, attachment_ids: atts.map((a) => a.id) }); onDone('تم إرسال طلب التعديل'); } catch (e) { alertErr(e); } finally { setBusy(false); }
  };
  return (
    <Modal title="طلب تعديل بياناتي" onClose={onClose} width={620} testID="profile-request-form" busy={busy}>
      <div style={{ fontSize: 12, color: '#64748b', marginBottom: 10 }}>عدّل الحقول التي تريد تغييرها فقط — تُحفظ بعد اعتماد شؤون الموظفين.</div>
      {my.campaign?.active && <div style={{ fontSize: 12.5, color: '#1565c0', fontWeight: 700, marginBottom: 8 }} data-testid="profile-campaign-banner">الشؤون الإدارية تطلب تحديث بياناتك{my.campaign.end_date ? ` حتى ${my.campaign.end_date}` : ''}{my.campaign.message ? ` — ${my.campaign.message}` : ''}</div>}
      {(my.missing || []).length > 0 && <div style={{ fontSize: 12.5, color: '#b45309', fontWeight: 700, marginBottom: 10 }} data-testid="profile-missing-banner">ينقص ملفك: {(my.missing || []).map((k: string) => fields[k]).join('، ')} — الحقول الناقصة معروضة أولاً.</div>}
      {(my.readonly || []).length > 0 && <div style={{ fontSize: 12, color: '#475569', background: '#f8fafc', borderRadius: 8, padding: '8px 10px', marginBottom: 10 }} data-testid="profile-readonly">بيانات تديرها الشؤون الإدارية (للعرض فقط): {(my.readonly || []).map((x: any) => `${x.label}: ${x.value}`).join(' · ')}</div>}
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10 }}>
        {order.map((k) => { const label = fields[k]; const st = { ...inp, borderColor: changed.includes(k) ? '#f97316' : missing.includes(k) ? '#dc2626' : undefined }; const on = (e: any) => setVals((p: any) => ({ ...p, [k]: e.target.value })); return (
          <Field key={k} label={`${label}${current[k] ? ` (الحالي: ${current[k]})` : (my.missing || []).includes(k) ? ' — ناقص' : ''}`}>
            {meta?.options?.[k]
              ? <select value={vals[k] || ''} onChange={on} style={st} data-testid={`profile-field-${k}`}><option value="">—</option>{meta.options[k].map((o: string) => <option key={o} value={o}>{o}</option>)}</select>
              : <input type={k.endsWith('_date') ? 'date' : 'text'} value={vals[k] || ''} onChange={on} style={st} data-testid={`profile-field-${k}`} />}
          </Field>
        ); })}
        <Field label={`مرفق مؤيِّد (صورة الشهادة أو القرار)${needAtt.length ? ' — إلزامي لتعديل اللقب العلمي' : ' — اختياري'}`} span={2}>
          <input type="file" accept="application/pdf,image/*" onChange={attach} style={inp} data-testid="profile-attachment-input" />
          {atts.map((a) => <div key={a.id} style={{ fontSize: 12, color: '#0f766e', marginTop: 4 }} data-testid={`profile-attachment-${a.id}`}>✓ {a.name} <span style={{ color: '#c62828', cursor: 'pointer' }} onClick={() => setAtts((p) => p.filter((x) => x.id !== a.id))}>إزالة</span></div>)}
        </Field>
        <Field label="ملاحظة (اختياري)" span={2}><input value={note} onChange={(e) => setNote(e.target.value)} style={inp} data-testid="profile-note" /></Field>
      </div>
      <div style={{ display: 'flex', gap: 8, marginTop: 14 }}>
        <button disabled={busy || !changed.length} onClick={submit} style={btn('#1565c0', '#fff', { opacity: changed.length ? 1 : 0.5 })} data-testid="profile-request-submit">إرسال الطلب ({changed.length} تغيير)</button>
        <button onClick={onClose} style={btn('#f1f5f9', '#0f2440')}>إلغاء</button>
      </div>
    </Modal>
  );
};

/** نافذة قرار HR: مقارنة قديم/جديد مع إمكانية تصحيح القيم */
const DecisionModal: React.FC<{ r: any; onClose: () => void; onDone: (m: string) => void }> = ({ r, onClose, onDone }) => {
  const [vals, setVals] = useState<any>({ ...r.changes });
  const [rej, setRej] = useState<Record<string, string>>({});
  const openAtt = (id: string) => hrAPI.profileReqAttachment(id).then((x) => window.open(URL.createObjectURL(x.data), '_blank')).catch(alertErr);
  const approve = () => { const ch = Object.fromEntries(Object.entries(vals).filter(([k]) => !(k in rej))); return hrAPI.profileReqApprove(r.id, note, ch, rej); };
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const act = async (fn: () => Promise<any>, m: string) => { setBusy(true); try { await fn(); onDone(m); } catch (e) { alertErr(e); } finally { setBusy(false); } };
  return (
    <Modal title={`طلب تعديل — ${r.employee_name}`} onClose={onClose} width={640} testID="profile-decision-modal" busy={busy}>
      <div style={{ fontSize: 12, color: '#64748b', marginBottom: 8 }}>{r.employee_no} · {r.org_unit_name || ''} · طُلب {(r.created_at || '').slice(0, 10)}{r.note ? ` · ملاحظة الموظف: ${r.note}` : ''}</div>
      <table style={table} data-testid="profile-changes-table">
        <Th cols={['الحقل', 'القيمة الحالية', 'القيمة المطلوبة (قابلة للتصحيح)', 'القرار']} />
        <tbody>{r.changes_view.map((c: any) => (
          <tr key={c.field} style={{ borderBottom: '1px solid #f1f5f9' }}>
            <td style={{ ...td, fontWeight: 700 }}>{c.label}</td>
            <td style={{ ...td, color: '#94a3b8' }}>{c.old || '—'}</td>
            <td style={td}>{r.status === 'pending' ? (c.options
              ? <select value={vals[c.field] ?? ''} onChange={(e) => setVals((p: any) => ({ ...p, [c.field]: e.target.value }))} style={{ ...inp, padding: '5px 8px' }} data-testid={`profile-new-${c.field}`}>{!c.options.includes(vals[c.field]) && <option value={vals[c.field] ?? ''}>{vals[c.field] ?? ''}</option>}{c.options.map((o: string) => <option key={o} value={o}>{o}</option>)}</select>
              : <input value={vals[c.field] ?? ''} onChange={(e) => setVals((p: any) => ({ ...p, [c.field]: e.target.value }))} style={{ ...inp, padding: '5px 8px' }} data-testid={`profile-new-${c.field}`} />) : <b style={{ color: '#0f2440' }}>{c.new}</b>}</td>
            <td style={td}>{r.status === 'pending' ? (
              <div>
                <label style={{ fontSize: 12, color: '#c62828', cursor: 'pointer' }}><input type="checkbox" checked={c.field in rej} onChange={(e) => setRej((p) => { const n = { ...p }; if (e.target.checked) n[c.field] = ''; else delete n[c.field]; return n; })} data-testid={`profile-rej-${c.field}`} /> رفض هذا الحقل</label>
                {c.field in rej && <input placeholder="سبب الرفض" value={rej[c.field]} onChange={(e) => setRej((p) => ({ ...p, [c.field]: e.target.value }))} style={{ ...inp, padding: '4px 8px', marginTop: 4 }} data-testid={`profile-rej-reason-${c.field}`} />}
              </div>
            ) : <span style={{ fontSize: 12, fontWeight: 700, color: c.decision === 'rejected' ? '#dc2626' : c.decision === 'approved' ? '#16a34a' : '#f97316' }} data-testid={`profile-decision-${c.field}`}>{c.decision === 'rejected' ? `مرفوض${c.reason ? `: ${c.reason}` : ''}` : c.decision === 'approved' ? 'معتمد' : c.decision === 'cancelled' ? 'ملغى' : 'قيد المراجعة'}</span>}</td>
          </tr>))}</tbody>
      </table>
      {(r.attachments || []).length > 0 && <div style={{ marginTop: 10, fontSize: 12.5 }} data-testid="profile-attachments">المرفقات: {r.attachments.map((a: any) => <button key={a.id} onClick={() => openAtt(a.id)} style={btn('#eff6ff', '#1565c0', { padding: '4px 10px', fontSize: 12, marginInlineStart: 6 })} data-testid={`profile-att-open-${a.id}`}>📎 {a.name || 'مرفق'}</button>)}</div>}
      {r.status === 'pending' ? (
        <div style={{ marginTop: 12, display: 'grid', gridTemplateColumns: '1fr auto auto', gap: 8, alignItems: 'end' }}>
          <Field label="سبب رفض الطلب كله (عند الرفض)"><input value={note} onChange={(e) => setNote(e.target.value)} style={inp} data-testid="profile-decision-note" /></Field>
          <button disabled={busy} onClick={() => act(() => hrAPI.profileReqReject(r.id, note), 'تم رفض الطلب')} style={btn('#ffebee', '#c62828')} data-testid="profile-reject-btn">رفض الكل</button>
          <button disabled={busy} onClick={() => act(approve, 'تم اعتماد التعديل وحفظه')} style={btn('#16a34a')} data-testid="profile-approve-btn">{Object.keys(rej).length ? 'اعتماد غير المرفوض' : 'اعتماد وحفظ'}</button>
        </div>
      ) : <div style={{ marginTop: 10, fontSize: 12, color: '#475569' }}>{r.status_label}{r.decided_by_name ? ` — ${r.decided_by_name}` : ''}{r.decision_note ? ` · ${r.decision_note}` : ''}</div>}
    </Modal>
  );
};

/** حملة تحديث البيانات: الإدارة تفتحها (دائماً أو لمدة) فتظهر الحقول الإحصائية للموظف في تطبيقه، وتغلقها فتختفي */
const CampaignPanel: React.FC<{ canManage: boolean }> = ({ canManage }) => {
  const [c, setC] = useState<any>(null); const [open, setOpen] = useState(false); const [busy, setBusy] = useState(false);
  const load = () => hrAPI.profileCampaign().then((r) => setC(r.data)).catch(() => {});
  useEffect(() => { load(); }, []);
  if (!c) return null;
  const set = (k: string, v: any) => setC((p: any) => ({ ...p, [k]: v }));
  const save = async () => { setBusy(true); try { const r = await hrAPI.profileCampaignSave({ enabled: c.enabled, start_date: c.start_date || null, end_date: c.end_date || null, message: c.message, fields: c.fields }); window.alert(r.data.message_text); await load(); } catch (e) { alertErr(e); } finally { setBusy(false); } };
  const notify = async () => {
    setBusy(true);
    try {
      const d = (await hrAPI.profileCampaignNotify(true)).data;
      if (!d.reminded) window.alert(`لا أحد يصله الإشعار — ${d.no_account} ناقصو البيانات بلا حساب دخول`);
      else if (window.confirm(`سيُرسل إشعار إلى ${d.reminded} موظفاً تنقصهم حقول الحملة${d.no_account ? ` (${d.no_account} بلا حساب دخول لن يصلهم)` : ''}. متابعة؟`)) window.alert((await hrAPI.profileCampaignNotify()).data.message);
    } catch (e) { alertErr(e); } finally { setBusy(false); }
  };
  const color = c.active ? '#16a34a' : c.enabled ? '#f97316' : '#64748b';
  return (
    <div style={{ background: '#fff', border: '1px solid #e2e8f0', borderRadius: 12, padding: 14, marginBottom: 12, direction: 'rtl' }} data-testid="profile-campaign-panel">
      <div style={{ display: 'flex', alignItems: 'center', gap: 10, cursor: 'pointer', flexWrap: 'wrap' }} onClick={() => setOpen(!open)} data-testid="profile-campaign-toggle">
        <b style={{ color: '#0f2440', fontSize: 14 }}>طلب تحديث البيانات من الموظفين</b>
        <Badge color={color}>{c.state}</Badge>
        <span style={{ fontSize: 12, color: '#64748b', flex: 1 }} data-testid="profile-campaign-summary">{c.active ? `تظهر للموظف في تطبيقه ${c.end_date ? `حتى ${c.end_date}` : 'بلا تاريخ انتهاء'} · ${c.fields.length} حقلاً` : 'الحقول الإحصائية مخفية عن الموظف — طلبات الهاتف والعنوان ونحوها تعمل كالمعتاد'}</span>
        <span style={{ fontSize: 12, color: '#1565c0', fontWeight: 700 }}>{open ? 'إخفاء' : canManage ? 'إعداد' : 'عرض'}</span>
      </div>
      {open && (
        <div style={{ marginTop: 12 }}>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: 10 }}>
            <Field label="الإظهار للموظف"><select disabled={!canManage} value={c.enabled ? '1' : '0'} onChange={(e) => set('enabled', e.target.value === '1')} style={inp} data-testid="profile-campaign-enabled"><option value="0">مخفي (مغلق)</option><option value="1">ظاهر (مفتوح)</option></select></Field>
            <Field label="من تاريخ (اختياري)"><input disabled={!canManage} type="date" value={c.start_date || ''} onChange={(e) => set('start_date', e.target.value)} style={inp} data-testid="profile-campaign-start" /></Field>
            <Field label="إلى تاريخ (اختياري — يُغلق بعده تلقائياً)"><input disabled={!canManage} type="date" value={c.end_date || ''} onChange={(e) => set('end_date', e.target.value)} style={inp} data-testid="profile-campaign-end" /></Field>
          </div>
          <div style={{ marginTop: 10 }}><Field label="رسالة للموظف (اختياري)"><input disabled={!canManage} value={c.message || ''} onChange={(e) => set('message', e.target.value)} style={inp} data-testid="profile-campaign-message" /></Field></div>
          <div style={{ fontSize: 11.5, fontWeight: 700, color: '#333', margin: '10px 0 4px' }}>الحقول المطلوبة من الموظف</div>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 12 }}>
            {Object.entries(c.all_fields || {}).map(([k, label]: any) => (
              <label key={k} style={{ fontSize: 12.5, color: '#0f2440' }}><input disabled={!canManage} type="checkbox" checked={c.fields.includes(k)} onChange={(e) => set('fields', e.target.checked ? [...c.fields, k] : c.fields.filter((x: string) => x !== k))} data-testid={`profile-campaign-field-${k}`} /> {label}</label>
            ))}
          </div>
          {canManage && (
            <div style={{ display: 'flex', gap: 8, marginTop: 12, flexWrap: 'wrap' }}>
              <button disabled={busy} onClick={save} style={btn('#1565c0')} data-testid="profile-campaign-save">حفظ</button>
              {c.active && <button disabled={busy} onClick={notify} style={btn('#0f2440')} data-testid="profile-campaign-notify">إشعار من تنقصهم البيانات</button>}
            </div>
          )}
          {c.updated_by_name && <div style={{ fontSize: 11.5, color: '#94a3b8', marginTop: 8 }}>آخر تعديل: {c.updated_by_name} · {(c.updated_at || '').slice(0, 10)}</div>}
        </div>
      )}
    </div>
  );
};

export default function HrProfileRequests() {
  const { hasPermission, user } = useAuth();
  const isHr = user?.role === 'admin' || hasPermission('hr_view_employees') || hasPermission('hr_manage_employees');
  const canManage = user?.role === 'admin' || hasPermission('hr_manage_employees');
  const [meta, setMeta] = useState<any>(null);
  const [tab, setTab] = useState(isHr ? 'pending' : 'mine');
  const [data, setData] = useState<any>({ items: [], counts: {}, current: {} });
  const [loading, setLoading] = useState(true);
  const [sel, setSel] = useState<any>(null);
  const [form, setForm] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      if (tab === 'mine') { const r = await hrAPI.myProfileReqs(); setData((p: any) => ({ ...p, items: r.data.items, current: r.data.current || {}, noProfile: !r.data.profile, hasPending: r.data.has_pending })); }
      else { const r = await hrAPI.profileReqs(tab === 'all' ? {} : { status: tab }); setData((p: any) => ({ ...p, ...r.data })); }
    } catch (e) { alertErr(e); } finally { setLoading(false); }
  }, [tab]);
  useEffect(() => { hrAPI.profileReqMeta().then((r) => setMeta(r.data)).catch(() => {}); }, []);
  useEffect(() => { load(); }, [load]);
  const done = (m: string) => { window.alert(m); setSel(null); setForm(false); load(); };
  const c = data.counts || {};
  const tabs = [...(isHr ? [{ key: 'pending', label: 'بانتظار الاعتماد', count: c.pending }, { key: 'approved', label: 'معتمدة', count: c.approved }, { key: 'rejected', label: 'مرفوضة', count: c.rejected }, { key: 'all', label: 'الكل' }] : []), { key: 'mine', label: 'طلباتي' }];

  return (
    <SafeAreaView style={reportPage.container} edges={['bottom']}>
      <ScrollView contentContainerStyle={reportPage.content}>
        <ReportHero kicker="شؤون الموظفين" title="طلبات تعديل البيانات" subtitle="الموظف يطلب تعديل هاتفه أو عنوانه أو مؤهله من التطبيق، ويُحفظ التعديل في ملفه بعد اعتماد شؤون الموظفين" onBack={() => goBack()} canExport={false} testID="hr-profile-hero" />
        {isHr && <ReportKpis items={[{ label: 'بانتظار الاعتماد', value: c.pending || 0, color: '#f97316', icon: 'hourglass', testID: 'kpi-pending', active: tab === 'pending', onPress: () => setTab(tab === 'pending' ? 'all' : 'pending') }, { label: 'معتمدة', value: c.approved || 0, color: '#16a34a', icon: 'checkmark-done', testID: 'kpi-approved', active: tab === 'approved', onPress: () => setTab(tab === 'approved' ? 'all' : 'approved') }, { label: 'مرفوضة', value: c.rejected || 0, color: '#dc2626', icon: 'close-circle', testID: 'kpi-rejected', active: tab === 'rejected', onPress: () => setTab(tab === 'rejected' ? 'all' : 'rejected') }]} />}
        {isHr && <CampaignPanel canManage={canManage} />}
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', direction: 'rtl', flexWrap: 'wrap', gap: 8 }}>
          <Tabs tabs={tabs} value={tab} onChange={setTab} testID="hr-profile-tabs" />
          <button onClick={() => setForm(true)} style={btn('#1565c0', '#fff', { marginBottom: 12 })} data-testid="profile-request-btn">✏️ طلب تعديل بياناتي</button>
        </div>
        {loading ? <Text style={{ textAlign: 'center', color: '#94a3b8', padding: 20 }}>جاري التحميل...</Text>
          : data.items.length === 0 ? <ReportEmpty text={tab === 'mine' && data.noProfile ? 'لا يوجد ملف إداري مرتبط بحسابك' : 'لا توجد طلبات'} icon="create-outline" />
          : (
            <View style={[reportPage.card, { padding: 0, overflow: 'hidden' }]}>
              <table style={table} data-testid="hr-profile-table">
                <Th cols={[...(tab !== 'mine' ? ['الموظف', 'الوحدة'] : []), 'الحقول', 'التاريخ', 'الحالة', '']} />
                <tbody>{data.items.map((r: any) => (
                  <tr key={r.id} style={{ borderBottom: '1px solid #f1f5f9', cursor: 'pointer' }} onClick={() => setSel(r)} data-testid={`profile-row-${r.id}`}>
                    {tab !== 'mine' && <td style={{ ...td, fontWeight: 700 }}>{r.employee_name} <span style={{ color: '#94a3b8', fontSize: 11 }}>({r.employee_no})</span></td>}
                    {tab !== 'mine' && <td style={td}>{r.org_unit_name || '—'}</td>}
                    <td style={td}>{r.changes_view.map((x: any) => x.label).join('، ')}</td>
                    <td style={td}>{(r.created_at || '').slice(0, 10)}</td>
                    <td style={td}><Badge color={COLOR[r.status]}>{r.status_label}</Badge></td>
                    <td style={td} onClick={(e) => e.stopPropagation()}>{tab === 'mine' && r.status === 'pending' && <button onClick={() => hrAPI.profileReqCancel(r.id).then(() => done('تم إلغاء الطلب')).catch(alertErr)} style={btn('#f1f5f9', '#0f2440', { padding: '4px 10px', fontSize: 11.5 })} data-testid={`profile-cancel-${r.id}`}>إلغاء</button>}</td>
                  </tr>))}</tbody>
              </table>
            </View>
          )}
      </ScrollView>
      {sel && (isHr && tab !== 'mine' ? <DecisionModal r={canManage ? sel : { ...sel, status: sel.status === 'pending' ? 'view' : sel.status, status_label: sel.status_label }} onClose={() => setSel(null)} onDone={done} /> : <DecisionModal r={{ ...sel, status: sel.status === 'pending' ? 'view' : sel.status }} onClose={() => setSel(null)} onDone={done} />)}
      {form && <RequestForm meta={meta} onClose={() => setForm(false)} onDone={done} />}
    </SafeAreaView>
  );
}
