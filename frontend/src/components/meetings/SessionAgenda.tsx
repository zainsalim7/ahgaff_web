import React, { useState } from 'react';
import { View, Text, TouchableOpacity, ActivityIndicator } from 'react-native';
import api from '../../services/api';
import { Ionicons } from '@expo/vector-icons';
import { Btn, Badge } from '../rc/rcUi';
import { Session, Item, Field, Chips, OUTCOMES, PickField, emptyItem, errText, mt } from './mtUi';

const VOTES: [string, string][] = [['', 'بدون تصويت'], ['unanimous', 'بالإجماع'], ['majority', 'بالأغلبية']];
const num = (v: string) => Number(v.replace(/[^0-9]/g, '') || 0);

const VoteBox = ({ it, set, ro, i }: { it: Item; set: (p: Partial<Item>) => void; ro: boolean; i: number }) => {
  const v = it.vote; const sv = (p: any) => set({ vote: { ...v, ...p } });
  return (
    <View style={{ gap: 8 }}>
      <View style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
        <Text style={mt.lbl}>التصويت:</Text>
        <Chips options={VOTES} value={v.mode} onChange={(m) => sv({ mode: m })} testPrefix={`item-vote-${i}`} disabled={ro} />
        {v.mode === 'majority' && (['yes', 'no', 'abstain'] as const).map((k) => (
          <Field key={k} label={{ yes: 'موافق', no: 'معارض', abstain: 'ممتنع' }[k]} value={String(v[k] || '')} onChange={(x) => sv({ [k]: num(x) })} testID={`item-vote-${k}-${i}`} width={80} editable={!ro} />))}
      </View>
      {v.reservations.map((r, j) => (
        <View key={j} style={mt.row}>
          <Field value={r.name} onChange={(x) => sv({ reservations: v.reservations.map((y, k) => (k === j ? { ...y, name: x } : y)) })} placeholder="صاحب التحفظ" testID={`item-res-name-${i}-${j}`} width={200} editable={!ro} />
          <Field value={r.text} onChange={(x) => sv({ reservations: v.reservations.map((y, k) => (k === j ? { ...y, text: x } : y)) })} placeholder="نص التحفظ" testID={`item-res-text-${i}-${j}`} editable={!ro} />
          {!ro && <TouchableOpacity onPress={() => sv({ reservations: v.reservations.filter((_, k) => k !== j) })} testID={`item-res-del-${i}-${j}`}><Ionicons name="close-circle" size={18} color="#c62828" /></TouchableOpacity>}
        </View>))}
      {!ro && <TouchableOpacity onPress={() => sv({ reservations: [...v.reservations, { name: '', text: '' }] })} testID={`item-res-add-${i}`}><Text style={{ fontSize: 12.5, color: '#1565c0', fontWeight: '700', textAlign: 'right' }}>+ تسجيل تحفظ</Text></TouchableOpacity>}
    </View>);
};

/** مساعد الصياغة: يعرض مقترحاً يُعتمد أو يُرفض — لا يغيّر النص قبل الاعتماد */
const AiAssist = ({ sid, it, i, set }: { sid: string; it: Item; i: number; set: (p: Partial<Item>) => void }) => {
  const [sug, setSug] = useState<{ field: 'discussion' | 'decision'; text: string } | null>(null); const [busy, setBusy] = useState(''); const [err, setErr] = useState('');
  const ask = async (mode: string, field: 'discussion' | 'decision') => {
    if (busy) return; setBusy(mode); setErr(''); setSug(null);
    try { setSug({ field, text: (await api.post(`/meetings/sessions/${sid}/ai`, { mode, title: it.title, discussion: it.discussion, decision: it.decision }, { timeout: 90000 })).data.text }); }
    catch (e) { setErr(errText(e, 'تعذر الحصول على مقترح')); } finally { setBusy(''); }
  };
  const B = ({ mode, field, label, show }: { mode: string; field: 'discussion' | 'decision'; label: string; show: boolean }) => !show ? null : (
    <TouchableOpacity onPress={() => ask(mode, field)} disabled={!!busy} testID={`item-ai-${mode}-${i}`} style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 5, paddingVertical: 6, paddingHorizontal: 10, borderRadius: 8, backgroundColor: '#f5f3ff', borderWidth: 1, borderColor: '#ddd6fe', opacity: busy && busy !== mode ? 0.5 : 1 }}>
      {busy === mode ? <ActivityIndicator size="small" color="#6d28d9" /> : <Ionicons name="sparkles-outline" size={14} color="#6d28d9" />}
      <Text style={{ fontSize: 12.5, fontWeight: '700', color: '#6d28d9' }}>{label}</Text>
    </TouchableOpacity>);
  return (
    <View style={{ gap: 8 }} testID={`item-ai-${i}`}>
      <View style={{ flexDirection: 'row-reverse', gap: 6, flexWrap: 'wrap' }}>
        <B mode="rewrite_discussion" field="discussion" label="إعادة صياغة المداولات بالذكاء" show={!!it.discussion.trim()} />
        <B mode="draft_decision" field="decision" label="صياغة القرار من المداولات" show={it.kind !== 'ratify' && !!it.discussion.trim()} />
        <B mode="rewrite_decision" field="decision" label="إعادة صياغة القرار" show={it.kind !== 'ratify' && !!it.decision.trim()} />
      </View>
      {!!err && <Text style={{ color: '#c62828', fontSize: 12.5, textAlign: 'right' }} testID={`item-ai-error-${i}`}>{err}</Text>}
      {!!sug && (
        <View style={{ backgroundColor: '#faf5ff', borderRadius: 10, borderWidth: 1, borderColor: '#ddd6fe', padding: 10, gap: 8 }} testID={`item-ai-suggestion-${i}`}>
          <Text style={{ fontSize: 12.5, fontWeight: '800', color: '#6d28d9', textAlign: 'right' }}>مقترح المساعد — {sug.field === 'discussion' ? 'المداولات' : 'القرار'} (راجعه قبل الاعتماد)</Text>
          <Field value={sug.text} onChange={(v) => setSug({ ...sug, text: v })} multiline minHeight={90} testID={`item-ai-text-${i}`} />
          <View style={{ flexDirection: 'row-reverse', gap: 8 }}>
            <Btn icon="checkmark-circle-outline" label="اعتماد المقترح" color="#6d28d9" onPress={() => { set({ [sug.field]: sug.text }); setSug(null); }} testID={`item-ai-accept-${i}`} />
            <Btn icon="close-circle-outline" label="رفض" color="#64748b" outline onPress={() => setSug(null)} testID={`item-ai-reject-${i}`} />
          </View>
        </View>)}
    </View>);
};

const OUT_AR: Record<string, string> = Object.fromEntries(OUTCOMES);
const REOPEN: [string, string, string][] = [['confirm', 'تأكيد القرار السابق', '#2e7d32'], ['amend', 'تعديل القرار السابق', '#b45309'], ['revoke', 'إلغاء القرار السابق', '#c62828']];

/** بنود المحضر السابق تحت بند التصديق: تصويب في التدوين، أو إعادة طرح البند كبند مستقل */
const PrevItems = ({ s, setS, ro, reopen }: { s: Session; setS: (p: Partial<Session>) => void; ro: boolean; reopen: (r: NonNullable<Item['reopens']>) => void }) => {
  const [d, setD] = useState<any>(null); const [open, setOpen] = useState(false); const [err, setErr] = useState('');
  const toggle = async () => {
    setOpen(!open);
    if (!d) try { setD((await api.get(`/meetings/sessions/${s.id}/prev-items`)).data); } catch (e) { setErr(errText(e, 'تعذر جلب بنود المحضر السابق')); }
  };
  const fix = (x: any) => setS({ ratification: { status: 'amended', amendments: `${s.ratification.amendments ? `${s.ratification.amendments}\n` : ''}البند (${x.order}) «${x.title}»: ` } });
  return (
    <View style={{ gap: 8 }} testID="prev-items">
      <TouchableOpacity onPress={toggle} style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 6 }} testID="prev-items-toggle">
        <Ionicons name={open ? 'chevron-up' : 'chevron-down'} size={16} color="#0f766e" /><Text style={{ fontSize: 13, fontWeight: '800', color: '#0f766e' }}>بنود المحضر السابق وقراراته</Text>
      </TouchableOpacity>
      {open && !!err && <Text style={{ color: '#c62828', fontSize: 12.5, textAlign: 'right' }}>{err}</Text>}
      {open && !d && !err && <ActivityIndicator />}
      {open && !!d && <>
        <Text style={mt.sub}>«تصويب» لخطأ في التدوين فقط. أما إعادة النقاش في القرار نفسه فتكون ببند مستقل في هذه الجلسة، والمحضر السابق يبقى كما اعتُمد.</Text>
        {d.items.length === 0 && <Text style={mt.sub}>لا بنود في المحضر السابق.</Text>}
        {d.items.map((x: any) => { const done = s.items.some((i) => i.reopens?.item_id === x.id); return (
          <View key={x.id} style={{ backgroundColor: '#fff', borderRadius: 10, borderWidth: 1, borderColor: '#ccfbf1', padding: 10, gap: 6 }} testID={`prev-item-${x.id}`}>
            <Text style={{ fontSize: 13.5, fontWeight: '800', color: '#1a2540', textAlign: 'right' }}>{x.order}. {x.title}{x.decision_no ? ` — قرار (${x.decision_no})` : ''}{x.outcome_ar && x.outcome_ar !== '—' ? ` · ${x.outcome_ar}` : ''}</Text>
            {!!x.decision && <Text style={{ fontSize: 13, color: '#334155', textAlign: 'right', lineHeight: 21 }}>{x.decision}</Text>}
            {!!x.superseded && <Text style={[mt.sub, { color: '#b45309' }]}>{x.superseded.effect_ar} بالقرار ({x.superseded.decision_no}) في الجلسة {x.superseded.number}</Text>}
            {!ro && <View style={{ flexDirection: 'row-reverse', gap: 8, flexWrap: 'wrap' }}>
              <Btn icon="create-outline" label="تصويب في المحضر" color="#0f766e" outline onPress={() => fix(x)} testID={`prev-fix-${x.id}`} />
              {!!x.decision && <Btn icon="refresh-circle-outline" label={done ? 'أُعيد طرحه في هذه الجلسة' : 'إعادة طرح البند'} color="#6d28d9" outline disabled={done}
                onPress={() => reopen({ session_id: d.session_id, item_id: x.id, number: d.number, date: d.date, year: d.year, decision_no: x.decision_no, title: x.title, text: x.decision })} testID={`prev-reopen-${x.id}`} />}
            </View>}
          </View>); })}
      </>}
    </View>);
};
const ItemCard = ({ it, i, n, ro, s, set, move, del, setS, open, toggle, reopen }: { reopen: (r: NonNullable<Item['reopens']>) => void; open: boolean; toggle: () => void; it: Item; i: number; n: number; ro: boolean; s: Session; set: (p: Partial<Item>) => void; move: (d: number) => void; del: () => void; setS: (p: Partial<Session>) => void }) => (
  <View style={[mt.box, { borderColor: open ? '#1a2540' : it.kind === 'ratify' ? '#99f6e4' : '#e2e8f0' }]} testID={`item-${i}`}>
    <TouchableOpacity onPress={toggle} style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 8 }} testID={`item-head-${i}`}>
      <View style={{ width: 28, height: 28, borderRadius: 14, backgroundColor: '#1a2540', alignItems: 'center', justifyContent: 'center' }}><Text style={{ color: '#fff', fontWeight: '800', fontSize: 12.5 }}>{i + 1}</Text></View>
      <Text style={{ flex: 1, fontSize: 14, fontWeight: '800', color: it.title ? '#1a2540' : '#94a3b8', textAlign: 'right' }} numberOfLines={open ? undefined : 1}>{it.title || 'بند بلا عنوان'}</Text>
      {!!it.reopens && <Badge text="إعادة نظر" color="#6d28d9" />}
      {!!it.outcome && <Badge text={OUT_AR[it.outcome]} color="#1565c0" />}
      {!!it.decision && <Badge text="قرار" color="#2e7d32" />}
      {!it.decision && !!it.discussion && <Badge text="مداولات" color="#b45309" />}
      <Ionicons name={open ? 'chevron-up' : 'chevron-down'} size={18} color="#475569" />
    </TouchableOpacity>
    {open && <>
    <View style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 8 }}>
      <Field value={it.title} onChange={(v) => set({ title: v })} placeholder="عنوان البند" testID={`item-title-${i}`} flex={3} editable={!ro && it.kind !== 'ratify'} />
      <Field value={it.presenter} onChange={(v) => set({ presenter: v })} placeholder="مقدّم البند" testID={`item-presenter-${i}`} editable={!ro} />
      {!ro && <View style={{ flexDirection: 'row', gap: 6 }}>
        <TouchableOpacity disabled={i === 0} onPress={() => move(-1)} testID={`item-up-${i}`}><Ionicons name="chevron-up" size={18} color={i === 0 ? '#cbd5e1' : '#475569'} /></TouchableOpacity>
        <TouchableOpacity disabled={i === n - 1} onPress={() => move(1)} testID={`item-down-${i}`}><Ionicons name="chevron-down" size={18} color={i === n - 1 ? '#cbd5e1' : '#475569'} /></TouchableOpacity>
        {it.kind !== 'ratify' && <TouchableOpacity onPress={del} testID={`item-del-${i}`}><Ionicons name="trash-outline" size={17} color="#c62828" /></TouchableOpacity>}
      </View>}
    </View>
    {!!it.carried_from && <Badge text={`مرحَّل من الجلسة ${it.carried_from.number} (${it.carried_from.date})`} color="#b45309" />}
    {!!it.referred_from && (
      <View style={{ backgroundColor: '#f5f3ff', borderRadius: 10, padding: 10, gap: 4 }} testID={`item-referred-from-${i}`}>
        <Text style={{ fontSize: 12.5, fontWeight: '800', color: '#6d28d9', textAlign: 'right' }}>مُحال من {it.referred_from.council_name} — الجلسة {it.referred_from.number} بتاريخ {it.referred_from.date}</Text>
        <Text style={{ fontSize: 13, color: '#334155', textAlign: 'right', lineHeight: 21 }}>{it.referred_from.text}</Text>
        {!!it.referred_from.note && <Text style={mt.sub}>ملاحظة: {it.referred_from.note}</Text>}
      </View>)}
    {!!it.reopens && (
      <View style={{ backgroundColor: '#f5f3ff', borderRadius: 10, padding: 10, gap: 6 }} testID={`item-reopens-${i}`}>
        <Text style={{ fontSize: 12.5, fontWeight: '800', color: '#6d28d9', textAlign: 'right' }}>إعادة نظر في القرار{it.reopens.decision_no ? ` رقم (${it.reopens.decision_no})` : ''} — الجلسة {it.reopens.number} بتاريخ {it.reopens.date}</Text>
        <Text style={{ fontSize: 13, color: '#334155', textAlign: 'right', lineHeight: 21 }}>{it.reopens.text}</Text>
        <View style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
          <Text style={mt.lbl}>أثر القرار الجديد:</Text>
          <Chips options={REOPEN} value={it.reopen_effect || ''} onChange={(v) => set({ reopen_effect: v })} testPrefix={`item-reopen-effect-${i}`} disabled={ro} />
        </View>
      </View>)}
    {it.kind === 'ratify' && (
      <View style={{ gap: 8, backgroundColor: '#f0fdfa', borderRadius: 10, padding: 10 }}>
        <Text style={mt.lbl}>نتيجة التصديق على محضر الجلسة السابقة{s.prev ? ` رقم (${s.prev.number})` : ''}:</Text>
        <Chips options={[['', 'لم يُحدد'], ['as_is', 'صُودق عليه كما هو'], ['amended', 'صُودق عليه مع تعديلات']]} value={s.ratification.status}
          onChange={(v) => setS({ ratification: { ...s.ratification, status: v } })} testPrefix="ratify" disabled={ro} />
        {s.ratification.status === 'amended' && <Field label="التعديلات المطلوبة على المحضر السابق" value={s.ratification.amendments} onChange={(v) => setS({ ratification: { ...s.ratification, amendments: v } })} multiline testID="ratify-amendments" editable={!ro} />}
        {!!s.prev && <PrevItems s={s} setS={setS} ro={ro} reopen={reopen} />}
      </View>)}
    <Field label="المداولات والنقاش" value={it.discussion} onChange={(v) => set({ discussion: v })} multiline testID={`item-discussion-${i}`} editable={!ro} minHeight={110} />
    {it.kind !== 'ratify' && <>
      <Field label={`القرار / التوصية${it.decision_no ? ` — رقم (${it.decision_no})` : ''}`} value={it.decision} onChange={(v) => set({ decision: v })} multiline testID={`item-decision-${i}`} editable={!ro} minHeight={70} />
      <View style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
        <Text style={mt.lbl}>نتيجة البند:</Text>
        <Chips options={OUTCOMES} value={it.outcome} onChange={(v) => set({ outcome: v })} testPrefix={`item-outcome-${i}`} disabled={ro} />
      </View>
      {it.outcome === 'deferred' && <Text style={[mt.sub, { color: '#b45309' }]}>سيُرحَّل هذا البند تلقائياً إلى جدول أعمال الجلسة التالية.</Text>}
      <View style={mt.row}>
        {it.outcome === 'referred' && <Field label="أُحيل إلى" value={it.referred_to} onChange={(v) => set({ referred_to: v })} testID={`item-referred-${i}`} editable={!ro} />}
        <Field label="الجهة المكلّفة بالتنفيذ" value={it.assignee} onChange={(v) => set({ assignee: v })} testID={`item-assignee-${i}`} editable={!ro} />
        <PickField label="موعد التنفيذ" value={it.due_date} onChange={(v) => set({ due_date: v })} testID={`item-due-${i}`} editable={!ro} />
      </View>
      <VoteBox it={it} set={set} ro={ro} i={i} />
    </>}
    {!ro && <AiAssist sid={s.id} it={it} i={i} set={set} />}
    </>}
  </View>
);

/** جدول الأعمال: كل بند بمداولاته وقراره وتصويته، ثم القرارات والتوصيات العامة */
export const SessionAgenda = ({ s, setS, ro }: { s: Session; setS: (p: Partial<Session>) => void; ro: boolean }) => {
  const items = s.items; const [open, setOpen] = useState(-1);
  const setI = (i: number, p: Partial<Item>) => setS({ items: items.map((x, j) => (j === i ? { ...x, ...p } : x)) });
  const move = (i: number, d: number) => { const a = [...items]; [a[i], a[i + d]] = [a[i + d], a[i]]; setS({ items: a }); };
  const add = () => { const at = items.findIndex((x) => x.kind === 'aob'); const a = [...items]; const k = at < 0 ? a.length : at; a.splice(k, 0, emptyItem()); setS({ items: a }); setOpen(k); };
  const reopen = (r: NonNullable<Item['reopens']>) => { const at = items.findIndex((x) => x.kind === 'aob'); const a = [...items]; const k = at < 0 ? a.length : at;
    a.splice(k, 0, { ...emptyItem(), title: `إعادة النظر في القرار${r.decision_no ? ` رقم (${r.decision_no})` : ''}: ${r.title}`.slice(0, 300), reopens: r }); setS({ items: a }); setOpen(k); };
  return (
    <View testID="session-agenda">
      {items.map((it, i) => <ItemCard key={it.id || `n${i}`} it={it} i={i} n={items.length} ro={ro} s={s} set={(p) => setI(i, p)} reopen={reopen} open={open === i} toggle={() => setOpen(open === i ? -1 : i)} move={(d) => { move(i, d); setOpen(i + d); }} del={() => { setS({ items: items.filter((_, j) => j !== i) }); setOpen(-1); }} setS={setS} />)}
      {!ro && <View style={{ flexDirection: 'row-reverse', marginBottom: 12 }}><Btn icon="add-circle-outline" label="إضافة بند" color="#1565c0" outline onPress={add} testID="item-add" /></View>}
      <View style={mt.box}>
        <Text style={mt.h}>قرارات وتوصيات عامة</Text>
        <Text style={mt.sub}>ما خلص إليه الاجتماع إجمالاً خارج البنود. خلاصة قرارات البنود تُجمع تلقائياً في آخر المحضر.</Text>
        <Field value={s.general_decisions} onChange={(v) => setS({ general_decisions: v })} multiline testID="general-decisions" editable={!ro} />
      </View>
    </View>
  );
};
