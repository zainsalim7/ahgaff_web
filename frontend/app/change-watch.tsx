import React, { useCallback, useEffect, useState } from 'react';
import { ScrollView, Text, View } from 'react-native';
import { Stack } from 'expo-router';
import api from '../src/services/api';
import { useAuth } from '../src/contexts/AuthContext';

const SEV: any = { high: ['#b91c1c', '#fef2f2', 'خطأ يحتاج تصحيحاً'], medium: ['#b45309', '#fffbeb', 'يحتاج مراجعة'], info: ['#475569', '#f1f5f9', 'للعلم'], ok: ['#15803d', '#f0fdf4', 'سليم'] };
const card: React.CSSProperties = { background: '#fff', border: '1px solid #e2e8f0', borderRadius: 10, padding: 14, marginBottom: 10 };
const pill = (c: string, bg: string): React.CSSProperties => ({ fontSize: 11.5, fontWeight: 800, color: c, background: bg, borderRadius: 999, padding: '3px 10px' });
const btn: React.CSSProperties = { padding: '7px 16px', borderRadius: 999, border: 'none', background: '#1a2540', color: '#fff', fontWeight: 800, fontSize: 12.5, cursor: 'pointer', fontFamily: 'inherit' };

const UserCard = ({ u, days }: { u: any; days: number }) => {
  const [open, setOpen] = useState(false);
  const [items, setItems] = useState<any>(null);
  const [area, setArea] = useState('');
  const [q, setQ] = useState('');
  const loadItems = (a: string) => {
    setArea(a); setItems(null); setOpen(true);
    api.get('/admin/change-watch/user', { params: { user_id: u.user_id, username: u.username, days, area: a } }).then((r) => setItems(r.data)).catch(() => setItems({ items: [] }));
  };
  const shown = (items?.items || []).filter((it: any) => !q.trim() || `${it.what} ${it.target} ${it.detail} ${it.fields.join(' ')}`.includes(q.trim()));
  const byDay: Record<string, any[]> = {};
  shown.forEach((it: any) => { (byDay[it.at.slice(0, 10)] = byDay[it.at.slice(0, 10)] || []).push(it); });
  const [res, setRes] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');
  const analyze = () => {
    setBusy(true); setErr('');
    api.post('/admin/change-watch/analyze', { user_id: u.user_id, username: u.username, days }, { timeout: 150000 })
      .then((r) => setRes(r.data)).catch((e) => setErr(e?.response?.data?.detail || 'تعذّر التحليل')).finally(() => setBusy(false));
  };
  const v = res && SEV[res.verdict];
  return (
    <div style={card} data-testid={`watch-user-${u.username}`}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
        <div>
          <span style={{ fontSize: 15, fontWeight: 800, color: '#1a2540' }} data-testid="watch-user-name">{u.full_name}</span>
          <span style={{ fontSize: 12, color: '#64748b', marginRight: 8 }}>@{u.username} · {u.role} · آخر تعديل {u.last}</span>
        </div>
        <div style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
          {v && <span style={pill(v[0], v[1])} data-testid="watch-verdict">{v[2]}</span>}
          <button style={{ ...btn, opacity: busy ? 0.6 : 1 }} disabled={busy} onClick={analyze} data-testid="watch-analyze-btn">{busy ? 'يحلّل…' : 'حلّل'}</button>
        </div>
      </div>
      <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginTop: 8 }}>
        <span style={pill('#1a2540', '#e2e8f0')}>{u.count} عملية</span>
        <span style={pill('#15803d', '#f0fdf4')}>إضافة {u.ops['إضافة']}</span>
        <span style={pill('#1565c0', '#eff6ff')}>تعديل {u.ops['تعديل']}</span>
        <span style={pill('#b91c1c', '#fef2f2')}>حذف {u.ops['حذف']}</span>
        {u.sensitive > 0 && <span style={pill('#b45309', '#fffbeb')}>{u.sensitive} حساس</span>}
      </div>
      {!!err && <div style={{ color: '#b91c1c', fontSize: 12.5, marginTop: 8 }} data-testid="watch-error">{err}</div>}
      {res && (
        <div style={{ marginTop: 10 }} data-testid="watch-result">
          {!!res.ai && <div style={{ whiteSpace: 'pre-wrap', fontSize: 13.5, lineHeight: 1.9, color: '#1e293b', background: '#f8fafc', borderRadius: 8, padding: 12 }} data-testid="watch-ai">{res.ai}</div>}
          {!!res.ai_error && <div style={{ fontSize: 12, color: '#b45309', marginTop: 4 }}>الشرح بالذكاء الاصطناعي غير متاح: {res.ai_error}</div>}
          <div style={{ fontSize: 12, color: '#64748b', margin: '10px 0 6px' }}>فحص النظام: {res.summary.checked.courses} مقرر · {res.summary.checked.slots} خانة · {res.summary.checked.departments} قسم</div>
          {!res.findings.length && <div style={{ fontSize: 13, color: '#15803d' }} data-testid="watch-clean">لم يجد الفحص مشكلة قائمة فيما عدّله هذا المستخدم.</div>}
          {res.findings.map((f: any, i: number) => (
            <div key={i} style={{ borderRight: `4px solid ${SEV[f.severity][0]}`, background: SEV[f.severity][1], borderRadius: 6, padding: '8px 12px', marginBottom: 6 }} data-testid="watch-finding">
              <div style={{ fontSize: 13, fontWeight: 700, color: '#1e293b' }}>{f.area}: {f.text}</div>
              <div style={{ fontSize: 12.5, color: '#334155', marginTop: 3 }}>الحل: {f.fix}</div>
            </div>
          ))}
        </div>
      )}
      <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginTop: 10, alignItems: 'center' }}>
        <span style={{ fontSize: 12.5, color: '#64748b' }}>تفصيل العمليات:</span>
        <span style={{ ...pill(open && !area ? '#fff' : '#1a2540', open && !area ? '#1a2540' : '#e2e8f0'), cursor: 'pointer' }} onClick={() => (open && !area ? setOpen(false) : loadItems(''))} data-testid="watch-items-toggle">الكل</span>
        {u.areas.map((a: any) => (
          <span key={a.key} style={{ ...pill(open && area === a.key ? '#fff' : '#475569', open && area === a.key ? '#1a2540' : '#f8fafc'), cursor: 'pointer', border: '1px solid #e2e8f0' }} onClick={() => loadItems(a.key)} data-testid={`watch-area-${a.key}`}>{a.label}: {a.count}</span>
        ))}
      </div>
      {open && (
        <div style={{ marginTop: 8 }} data-testid="watch-items">
          {!items && <div style={{ fontSize: 12.5, color: '#64748b' }}>جارٍ التحميل…</div>}
          {items && <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="ابحث في العمليات (اسم مقرر، طالب، يوم…)" style={{ padding: '6px 10px', borderRadius: 8, border: '1px solid #cbd5e1', fontFamily: 'inherit', fontSize: 12.5, width: 300, marginBottom: 6 }} data-testid="watch-items-search" />}
          {items?.truncated && <div style={{ fontSize: 12, color: '#b45309' }}>تُعرض أحدث 600 عملية فقط — اختر مجالاً أو فترة أقصر.</div>}
          {Object.entries(byDay).map(([day, list]) => (
            <div key={day}>
              <div style={{ fontSize: 12.5, fontWeight: 800, color: '#1a2540', background: '#f1f5f9', padding: '4px 10px', borderRadius: 6, margin: '8px 0 4px' }}>{day} — {list.length} عملية</div>
              {list.map((it: any, i: number) => (
                <div key={i} style={{ padding: '6px 4px', borderBottom: '1px solid #f1f5f9', fontSize: 12.5, color: '#1e293b' }} data-testid="watch-item">
                  <span style={{ color: '#94a3b8' }}>{it.at.slice(11)}</span>{' '}
                  {!!it.op && <span style={pill(it.op === 'حذف' ? '#b91c1c' : it.op === 'إضافة' ? '#15803d' : '#1565c0', '#f8fafc')}>{it.op}</span>}{' '}
                  <b style={{ color: it.sensitive ? '#b91c1c' : '#1a2540' }}>{it.what}</b>
                  {!!it.target && <span> ← {it.target}</span>}
                  {!!it.detail && <div style={{ color: '#334155', marginTop: 2 }}>{it.detail}</div>}
                  {!!it.fields.length && <div style={{ color: '#64748b', marginTop: 2 }}>{it.fields.join(' · ')}</div>}
                </div>
              ))}
            </div>
          ))}
          {items && !shown.length && <div style={{ fontSize: 12.5, color: '#64748b' }}>لا عمليات.</div>}
        </div>
      )}
    </div>
  );
};

export default function ChangeWatch() {
  const { user } = useAuth();
  const [days, setDays] = useState(7);
  const [data, setData] = useState<any>(null);
  const [err, setErr] = useState('');
  const load = useCallback(() => {
    setData(null); setErr('');
    api.get('/admin/change-watch', { params: { days } }).then((r) => setData(r.data)).catch((e) => setErr(e?.response?.data?.detail || 'تعذّر التحميل'));
  }, [days]);
  useEffect(() => { load(); }, [load]);
  return (
    <>
      <Stack.Screen options={{ title: 'مراقبة التعديلات', headerBackTitle: 'رجوع' }} />
      <ScrollView style={{ flex: 1, backgroundColor: '#f1f5f9' }} contentContainerStyle={{ padding: 16 }}>
        {user?.role !== 'admin' ? <Text style={{ textAlign: 'center', color: '#b91c1c', marginTop: 40 }}>هذا السجل للمدير فقط</Text> : (
          <View>
            <div style={{ direction: 'rtl', maxWidth: 1100, margin: '0 auto', fontFamily: 'inherit' }} data-testid="change-watch-page">
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12, flexWrap: 'wrap', gap: 8 }}>
                <div>
                  <div style={{ fontSize: 20, fontWeight: 800, color: '#1a2540' }}>مراقبة التعديلات</div>
                  <div style={{ fontSize: 12.5, color: '#64748b' }}>عمليات الإضافة والتعديل والحذف لأصحاب الصلاحيات (بلا الدخول والخروج وبلا الطلاب). اضغط مجالاً لتفصيل كل عملية، و«حلّل» لفحص أثرها الآن.</div>
                </div>
                <select value={days} onChange={(e) => setDays(+e.target.value)} style={{ padding: '7px 10px', borderRadius: 8, border: '1px solid #cbd5e1', fontFamily: 'inherit' }} data-testid="watch-days">
                  {[1, 3, 7, 14, 30].map((d) => <option key={d} value={d}>{d === 1 ? 'آخر يوم' : `آخر ${d} أيام`}</option>)}
                </select>
              </div>
              {!!err && <div style={{ color: '#b91c1c' }} data-testid="watch-load-error">{err}</div>}
              {!data && !err && <div style={{ color: '#64748b' }}>جارٍ التحميل…</div>}
              {data && !data.users.length && <div style={{ color: '#64748b' }} data-testid="watch-empty">لا تعديلات مؤثرة في هذه الفترة.</div>}
              {data?.users.map((u: any) => <UserCard key={u.user_id || u.username} u={u} days={days} />)}
            </div>
          </View>
        )}
      </ScrollView>
    </>
  );
}
