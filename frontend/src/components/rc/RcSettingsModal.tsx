import React, { useCallback, useEffect, useState } from 'react';
import { View, Text, TextInput, TouchableOpacity } from 'react-native';
import api from '../../services/api';
import { ModalShell } from '../results/resultsUi';
import { Btn, Msg, rc } from './rcUi';

const NUMS = [
  { k: 'coursework_max', l: 'الدرجة العظمى لأعمال السعي', h: 'والامتحان النهائي = 100 − هذه القيمة · اكتب 0 لمقرر بلا سعي (الامتحان من 100)' },
  { k: 'coursework_pass_pct', l: 'نسبة النجاح في السعي للتأهل (%)', h: 'من درجة السعي — مثلاً 40% من 40 = 16' },
  { k: 'exam_pass_pct', l: 'نسبة النجاح في امتحان الدور الأول (%)', h: 'مثلاً 50% من 60 = 30، ويُضاف تعويض ما نقص السعي عن 50% من درجته (سعي 17 من 40 ← يحتاج 33)' },
  { k: 'pass_mark', l: 'درجة النجاح في الدور الثاني والاستثنائي (من 100)', h: 'تُحسب من درجة امتحان الدور وحده' },
  { k: 'second_cap', l: 'سقف الدور الثاني', h: 'مهما حصل الطالب فوقه يُسجَّل السقف (إلا بقرار المجلس)، ومن لم يبلغ درجة النجاح يُسجَّل له 0' },
  { k: 'exceptional_cap', l: 'سقف الدور الاستثنائي', h: 'يُطبَّق ما لم يقرر المجلس احتسابها كاملة' },
  { k: 'r1_repeat_pct', l: 'بعد الدور الأول: نسبة الإعادة (%)', h: 'من رسب في أكثر من هذه النسبة من ساعات الفصل (شاملة المحروم بالغياب) = «إعادة»، وما دونها = دور ثانٍ — لافتة في الكشوف' },
  { k: 'r1_dismiss_pct', l: 'بعد الدور الأول: نسبة الفصل (%)', h: 'من رسب في أكثر من هذه النسبة من ساعات الفصل = «فصل»' },
];
type Dep = { id: string; name: string };
const sel: any = { height: 36, borderWidth: 1, borderColor: '#d7dce5', borderRadius: 8, padding: '0 8px', fontSize: 13, minWidth: 150, direction: 'rtl', background: '#fff' };
const norm = (d: any) => ({ ...d, grade_scale: (d.grade_scale || []).map((g: any) => ({ min: String(g.min), label: g.label })) });

const Toggle = ({ on, onPress, testID, off = 'كما في الكلية' }: { on: boolean; onPress: () => void; testID: string; off?: string }) => (
  <TouchableOpacity onPress={onPress} testID={testID} style={{ paddingHorizontal: 9, paddingVertical: 4, borderRadius: 12, borderWidth: 1, borderColor: on ? '#6d28d9' : '#d7dce5', backgroundColor: on ? '#f3e8ff' : '#fff' }}>
    <Text style={{ fontSize: 11, fontWeight: '700', color: on ? '#6d28d9' : '#94a3b8' }}>{on ? 'خاص بهذا النطاق' : off}</Text>
  </TouchableOpacity>
);

export const RcSettingsModal = ({ facultyId, facultyName, canEdit, onClose, onSaved, departments = [], levelsCount = 0, initialDep = '', initialLevel = '' }:
  { facultyId: string; facultyName: string; canEdit: boolean; onClose: () => void; onSaved: () => void; departments?: Dep[]; levelsCount?: number; initialDep?: string; initialLevel?: string }) => {
  const [dep, setDep] = useState(initialDep && departments.some((d) => d.id === initialDep) ? initialDep : '');
  const [level, setLevel] = useState(dep ? String(initialLevel || '') : '');
  const [course, setCourse] = useState('');
  const [v, setV] = useState<any>(null); const [keys, setKeys] = useState<string[]>([]);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const scoped = !!dep;
  const offL = course ? 'كما في المستوى' : v?.inherited_from === 'تخصيص القسم' ? 'كما في القسم' : 'كما في الكلية';
  const allowed = (k: string) => !course || (v?.course_keys || []).includes(k);
  const load = useCallback(() => {
    setV(null);
    api.get('/rc/settings', { params: { faculty_id: facultyId, ...(dep ? { department_id: dep } : {}), ...(dep && level ? { level } : {}), ...(dep && level && course ? { course } : {}) } })
      .then((r) => { setV(norm(r.data)); setKeys(r.data.custom_keys || []); })
      .catch((e) => setMsg({ ok: false, text: e?.response?.data?.detail || 'تعذر الجلب' }));
  }, [facultyId, dep, level, course]);
  useEffect(() => { load(); }, [load]);
  const isOn = (k: string) => !scoped || keys.includes(k);
  const flip = (k: string) => {
    if (keys.includes(k)) { setKeys(keys.filter((x) => x !== k)); setV({ ...v, [k]: k === 'grade_scale' ? norm(v.inherited).grade_scale : v.inherited[k] }); }
    else setKeys([...keys, k]);
  };
  const save = async () => {
    setMsg(null);
    try {
      const r = await api.put('/rc/settings', { ...v, faculty_id: facultyId, ...(scoped ? { department_id: dep, level: level || null, course: level ? course : '', custom_keys: keys } : {}) });
      setMsg({ ok: true, text: r.data.message }); onSaved(); if (scoped) load();
    } catch (e: any) { setMsg({ ok: false, text: e?.response?.data?.detail || 'فشل الحفظ' }); }
  };
  const setScale = (i: number, k: string, x: string) => setV({ ...v, grade_scale: v.grade_scale.map((g: any, j: number) => (j === i ? { ...g, [k]: x } : g)) });
  const depName = (id: string) => departments.find((d) => d.id === id)?.name || '';
  return (
    <ModalShell title={`إعدادات لائحة الدرجات · ${facultyName}`} icon="settings-outline" onClose={onClose} testID="rc-settings-modal">
      <View style={{ flexDirection: 'row-reverse', gap: 8, alignItems: 'center', flexWrap: 'wrap', marginBottom: 10, padding: 10, backgroundColor: '#f8fafc', borderRadius: 10 }}>
        <Text style={rc.th}>تُطبَّق على:</Text>
        <select value={dep} onChange={(e) => { setDep(e.target.value); setLevel(''); setCourse(''); setMsg(null); }} style={sel} data-testid="rc-set-scope-dep">
          <option value="">الكلية كلها (الأساس)</option>
          {departments.map((d) => <option key={d.id} value={d.id}>قسم: {d.name}</option>)}
        </select>
        {scoped && <select value={level} onChange={(e) => { setLevel(e.target.value); setCourse(''); setMsg(null); }} style={sel} data-testid="rc-set-scope-level">
          <option value="">كل مستويات القسم</option>
          {Array.from({ length: levelsCount || 6 }, (_, i) => <option key={i + 1} value={String(i + 1)}>المستوى {i + 1} فقط</option>)}
        </select>}
        {scoped && !!level && <select value={course} onChange={(e) => { setCourse(e.target.value); setMsg(null); }} style={sel} data-testid="rc-set-scope-course">
          <option value="">كل مقررات المستوى</option>
          {(v?.courses || (course ? [course] : [])).map((n: string) => <option key={n} value={n}>مقرر: {n}</option>)}
        </select>}
      </View>
      {!!course && <Text style={{ fontSize: 12, color: '#6d28d9', textAlign: 'right', marginBottom: 6, fontWeight: '700' }} testID="rc-set-course-hint">تخصيص لمقرر «{course}» وحده (بكل شعبه): درجة السعي ونسب النجاح والسقوف فقط. بقية البنود تتبع لائحة المستوى.</Text>}
      {scoped && v && <Text style={{ fontSize: 12, color: '#475569', textAlign: 'right', marginBottom: 8 }} testID="rc-set-scope-hint">
        كل بند يأخذ قيمته من {v.inherited_from} تلقائياً ويتغير بتغيرها. اضغط الزر بجوار البند ليصبح «خاص بهذا النطاق» إن أردت له قيمة مختلفة هنا فقط. الأخص يغلب: المستوى ثم القسم ثم الكلية. يُعاد حساب النتائج فوراً.</Text>}
      <Msg m={msg} testID="rc-settings-msg" />
      {v && (
        <View>
          {NUMS.map((n) => (
            <View key={n.k} style={[rc.tr, { borderBottomWidth: 1, opacity: isOn(n.k) ? 1 : 0.6 }]}>
              <View style={{ flex: 1 }}>
                <Text style={[rc.td, { fontWeight: '700' }]}>{n.l}</Text>
                <Text style={{ fontSize: 11.5, color: '#64748b', textAlign: 'right' }}>{n.h}</Text>
              </View>
              {scoped && canEdit && allowed(n.k) && <Toggle on={keys.includes(n.k)} onPress={() => flip(n.k)} testID={`rc-set-custom-${n.k}`} off={offL} />}
              <TextInput style={rc.input} value={String(v[n.k])} editable={canEdit && isOn(n.k)} onChangeText={(x) => setV({ ...v, [n.k]: x })} testID={`rc-set-${n.k}`} />
            </View>
          ))}
          <View style={[rc.tr, { borderBottomWidth: 1, opacity: isOn('blank_as_zero') ? 1 : 0.6 }]}>
            <View style={{ flex: 1 }}>
              <Text style={[rc.td, { fontWeight: '700' }]}>احتساب غير المرصود صفراً في كشف المستوى</Text>
              <Text style={{ fontSize: 11.5, color: '#64748b', textAlign: 'right' }}>الطالب الذي رُصدت له درجة امتحان في مقرر واحد على الأقل: مقرراته الأخرى غير المرصودة تُحسب صفراً بعلامة «ص» وتصدر حالته. الطالب الذي لم تُرصد له أي درجة يبقى «غير مكتمل». وفي كشف الرصد تُفتح له خانة الدور الثاني، وعند رصدها يُسجَّل دوره الأول صفراً. لا يغيّر البيان المعتمد.</Text>
            </View>
            {scoped && canEdit && !course && <Toggle on={keys.includes('blank_as_zero')} onPress={() => flip('blank_as_zero')} testID="rc-set-custom-blank_as_zero" off={offL} />}
            <TouchableOpacity disabled={!(canEdit && isOn('blank_as_zero'))} onPress={() => setV({ ...v, blank_as_zero: !v.blank_as_zero })} testID="rc-set-blank_as_zero"
              style={{ paddingHorizontal: 14, paddingVertical: 6, borderRadius: 8, backgroundColor: v.blank_as_zero ? '#2e7d32' : '#e2e8f0' }}>
              <Text style={{ fontWeight: '800', fontSize: 12.5, color: v.blank_as_zero ? '#fff' : '#475569' }}>{v.blank_as_zero ? 'مفعّل' : 'مطفأ'}</Text>
            </TouchableOpacity>
          </View>
          <Text style={[rc.td, { marginVertical: 8, color: '#1565c0', fontWeight: '700' }]} testID="rc-set-final-max">الامتحان النهائي: {100 - Number(v.coursework_max || 0)} · المجموع 100</Text>
          <View style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 8, marginTop: 8, marginBottom: 4 }}>
            <Text style={rc.th}>سلّم التقديرات (الحد الأدنى من 100)</Text>
            {scoped && canEdit && !course && <Toggle on={keys.includes('grade_scale')} onPress={() => flip('grade_scale')} testID="rc-set-custom-grade_scale" off={offL} />}
          </View>
          {v.grade_scale.map((g: any, i: number) => (
            <View key={i} style={[rc.tr, { paddingVertical: 4, opacity: isOn('grade_scale') ? 1 : 0.6 }]}>
              <TextInput style={[rc.input, { width: 140 }]} value={g.label} editable={canEdit && isOn('grade_scale')} onChangeText={(x) => setScale(i, 'label', x)} testID={`rc-scale-label-${i}`} />
              <TextInput style={rc.input} value={g.min} editable={canEdit && isOn('grade_scale')} onChangeText={(x) => setScale(i, 'min', x)} testID={`rc-scale-min-${i}`} />
            </View>
          ))}
          {canEdit && <View style={{ marginTop: 14, flexDirection: 'row-reverse' }}>
            <Btn icon="save-outline" label={scoped ? (keys.length ? 'حفظ القيم الخاصة' : 'حفظ (بلا قيم خاصة — كما في الأصل)') : 'حفظ إعدادات الكلية'} color="#2962ff" onPress={save} testID="rc-settings-save-btn" /></View>}
          {!!v.customs?.length && <View style={{ marginTop: 16, borderTopWidth: 1, borderColor: '#eef1f6', paddingTop: 10 }} testID="rc-set-customs">
            <Text style={[rc.th, { marginBottom: 6 }]}>التخصيصات القائمة في الكلية</Text>
            {v.customs.map((c: any) => (
              <TouchableOpacity key={`${c.department_id}-${c.level ?? '*'}-${c.course || ''}`} onPress={() => { setDep(c.department_id); setLevel(c.level == null ? '' : String(c.level)); setCourse(c.course || ''); }}
                style={[rc.tr, { paddingVertical: 5 }]} testID={`rc-set-custom-row-${c.department_id}-${c.level ?? 'all'}`}>
                <Text style={[rc.td, { fontWeight: '700' }]}>{c.department_name || depName(c.department_id)} · {c.level == null ? 'كل المستويات' : `المستوى ${c.level}`}{c.course ? ` · مقرر ${c.course}` : ''}</Text>
                <Text style={{ fontSize: 11.5, color: '#64748b', flex: 1, textAlign: 'right' }}>{c.keys.length} بند مخصّص · {c.updated_by_name}</Text>
              </TouchableOpacity>
            ))}
          </View>}
        </View>
      )}
    </ModalShell>
  );
};
