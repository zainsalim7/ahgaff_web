import React from 'react';
import { View, Text, TouchableOpacity } from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import { Btn, Badge } from '../rc/rcUi';
import { Session, Item, Field, Chips, OUTCOMES, emptyItem, mt } from './mtUi';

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

const ItemCard = ({ it, i, n, ro, s, set, move, del, setS }: { it: Item; i: number; n: number; ro: boolean; s: Session; set: (p: Partial<Item>) => void; move: (d: number) => void; del: () => void; setS: (p: Partial<Session>) => void }) => (
  <View style={[mt.box, { borderColor: it.kind === 'ratify' ? '#99f6e4' : '#e2e8f0' }]} testID={`item-${i}`}>
    <View style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 8 }}>
      <View style={{ width: 28, height: 28, borderRadius: 14, backgroundColor: '#1a2540', alignItems: 'center', justifyContent: 'center' }}><Text style={{ color: '#fff', fontWeight: '800', fontSize: 12.5 }}>{i + 1}</Text></View>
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
    {it.kind === 'ratify' && (
      <View style={{ gap: 8, backgroundColor: '#f0fdfa', borderRadius: 10, padding: 10 }}>
        <Text style={mt.lbl}>نتيجة التصديق على محضر الجلسة السابقة{s.prev ? ` رقم (${s.prev.number})` : ''}:</Text>
        <Chips options={[['', 'لم يُحدد'], ['as_is', 'صُودق عليه كما هو'], ['amended', 'صُودق عليه مع تعديلات']]} value={s.ratification.status}
          onChange={(v) => setS({ ratification: { ...s.ratification, status: v } })} testPrefix="ratify" disabled={ro} />
        {s.ratification.status === 'amended' && <Field label="التعديلات المطلوبة على المحضر السابق" value={s.ratification.amendments} onChange={(v) => setS({ ratification: { ...s.ratification, amendments: v } })} multiline testID="ratify-amendments" editable={!ro} />}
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
        <Field label="موعد التنفيذ (YYYY-MM-DD)" value={it.due_date} onChange={(v) => set({ due_date: v })} testID={`item-due-${i}`} width={190} editable={!ro} />
      </View>
      <VoteBox it={it} set={set} ro={ro} i={i} />
    </>}
  </View>
);

/** جدول الأعمال: كل بند بمداولاته وقراره وتصويته، ثم القرارات والتوصيات العامة */
export const SessionAgenda = ({ s, setS, ro }: { s: Session; setS: (p: Partial<Session>) => void; ro: boolean }) => {
  const items = s.items;
  const setI = (i: number, p: Partial<Item>) => setS({ items: items.map((x, j) => (j === i ? { ...x, ...p } : x)) });
  const move = (i: number, d: number) => { const a = [...items]; [a[i], a[i + d]] = [a[i + d], a[i]]; setS({ items: a }); };
  const add = () => { const at = items.findIndex((x) => x.kind === 'aob'); const a = [...items]; a.splice(at < 0 ? a.length : at, 0, emptyItem()); setS({ items: a }); };
  return (
    <View testID="session-agenda">
      {items.map((it, i) => <ItemCard key={it.id || `n${i}`} it={it} i={i} n={items.length} ro={ro} s={s} set={(p) => setI(i, p)} move={(d) => move(i, d)} del={() => setS({ items: items.filter((_, j) => j !== i) })} setS={setS} />)}
      {!ro && <View style={{ flexDirection: 'row-reverse', marginBottom: 12 }}><Btn icon="add-circle-outline" label="إضافة بند" color="#1565c0" outline onPress={add} testID="item-add" /></View>}
      <View style={mt.box}>
        <Text style={mt.h}>قرارات وتوصيات عامة</Text>
        <Text style={mt.sub}>ما خلص إليه الاجتماع إجمالاً خارج البنود. خلاصة قرارات البنود تُجمع تلقائياً في آخر المحضر.</Text>
        <Field value={s.general_decisions} onChange={(v) => setS({ general_decisions: v })} multiline testID="general-decisions" editable={!ro} />
      </View>
    </View>
  );
};
