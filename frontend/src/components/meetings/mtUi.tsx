import React from 'react';
import { View, Text, TextInput, TouchableOpacity, StyleSheet } from 'react-native';

export type Member = { id?: string; name: string; title: string; role: string; user_id: string; active: boolean };
export type Council = {
  id: string; name: string; type: string; type_ar: string; committee_kind: string; owner_type: string; owner_id: string; owner_name: string; quorum_pct: number;
  chair_casting_vote: boolean; note: string; is_active: boolean; members: Member[]; my_role: string | null; my_role_ar?: string; can_edit_sessions: boolean; can_manage: boolean;
};
export type Vote = { mode: string; yes: number; no: number; abstain: number; reservations: { name: string; text: string }[] };
export type Item = {
  id?: string; order?: number; kind: string; title: string; presenter: string; discussion: string; decision: string; outcome: string; assignee: string; due_date: string;
  referred_to: string; decision_no?: string; referred_from?: { council_name: string; number: number; date: string; text: string; note?: string } | null; carried_from?: { number: number; date: string } | null; vote: Vote;
  reopens?: { session_id: string; item_id: string; number: number; date: string; year?: string; decision_no: string; title: string; text: string } | null; reopen_effect?: string;
};
export type Att = { member_id: string; name: string; title: string; role: string; role_ar: string; status: string; delegate_name: string; note: string };
export type Session = {
  id: string; council_id: string; council_name: string; number: number; year: string; kind: string; kind_ar: string; date: string; start_time: string; end_time: string; place: string;
  remote: boolean; title: string; status: string; status_ar: string; quorum: { members: number; present: number; required: number; met: boolean }; ratified: any;
  items_count: number; decisions_count: number; can_edit: boolean; my_role: string; chair_name: string; secretary_name: string; attendance: Att[]; guests: { name: string; title: string }[];
  items: Item[]; general_decisions: string; prev: { number: number; date: string } | null; ratification: { status: string; amendments: string };
  attachments: { id: string; name: string; item_id: string; size: number }[]; signed_copy: { id: string; name: string; at: string; by: string } | null;
  signatures: Record<string, { name: string; at: string; has_image: boolean }>; approved_at: string | null; approved_by: string; invited_at?: string | null; invited_count?: number; addenda: { id: string; no: number; title: string; text: string; at: string; by: string }[]; can_addendum: boolean; can_sign: boolean; can_approve: boolean;
  can_unapprove: boolean; transitions: { to: string; label: string }[];
};

export const ROLE_AR: Record<string, string> = { chair: 'رئيس المجلس', vice: 'نائب الرئيس', secretary: 'أمين السر', member: 'عضو' };
export const ST_COLOR: Record<string, string> = { draft: '#64748b', invited: '#1565c0', held: '#ef6c00', pending_sign: '#6d28d9', approved: '#2e7d32' };
export const OUTCOMES: [string, string][] = [['', 'لم يُحسم'], ['approved', 'أُقرّ'], ['rejected', 'رُفض'], ['deferred', 'أُجّل'], ['referred', 'أُحيل'], ['noted', 'أُحيط علماً']];
export const ATT: [string, string, string][] = [['present', 'حاضر', '#2e7d32'], ['excused', 'بعذر', '#ef6c00'], ['absent', 'غائب', '#c62828'], ['delegate', 'أناب', '#1565c0']];
export const emptyItem = (): Item => ({ kind: 'normal', title: '', presenter: '', discussion: '', decision: '', outcome: '', assignee: '', due_date: '', referred_to: '', vote: { mode: '', yes: 0, no: 0, abstain: 0, reservations: [] } });
export const errText = (e: any, fb = 'تعذر التنفيذ') => { const d = e?.response?.data?.detail; return typeof d === 'string' ? d : fb; };

export const Field = ({ label, value, onChange, testID, multiline, placeholder, flex = 1, width, editable = true, minHeight }: {
  label?: string; value: string; onChange: (v: string) => void; testID: string; multiline?: boolean; placeholder?: string; flex?: number; width?: number; editable?: boolean; minHeight?: number;
}) => (
  <View style={[{ gap: 4 }, width ? { width } : { flex, minWidth: 150 }]}>
    {!!label && <Text style={mt.lbl}>{label}</Text>}
    <TextInput value={value} onChangeText={onChange} editable={editable} multiline={multiline} placeholder={placeholder} placeholderTextColor="#94a3b8" testID={testID}
      style={[mt.input, multiline && { minHeight: minHeight || 90, textAlignVertical: 'top', paddingTop: 8 }, !editable && { backgroundColor: '#f4f6fb', color: '#475569' }]} />
  </View>
);

export const Chips = ({ options, value, onChange, testPrefix, disabled }: { options: [string, string, string?][]; value: string; onChange: (v: string) => void; testPrefix: string; disabled?: boolean }) => (
  <View style={{ flexDirection: 'row-reverse', gap: 5, flexWrap: 'wrap' }}>
    {options.map(([k, label, color]) => { const on = value === k, c = color || '#1a2540'; return (
      <TouchableOpacity key={k || 'none'} disabled={disabled} onPress={() => onChange(k)} testID={`${testPrefix}-${k || 'none'}`}
        style={{ paddingVertical: 5, paddingHorizontal: 11, borderRadius: 8, borderWidth: 1, borderColor: on ? c : '#e3e7ee', backgroundColor: on ? c : '#fff', opacity: disabled && !on ? 0.5 : 1 }}>
        <Text style={{ fontSize: 12.5, fontWeight: '700', color: on ? '#fff' : '#334155' }}>{label}</Text>
      </TouchableOpacity>); })}
  </View>
);

export const mt = StyleSheet.create({
  lbl: { fontSize: 12, fontWeight: '700', color: '#5b6678', textAlign: 'right' },
  input: { borderWidth: 1, borderColor: '#cbd5e1', borderRadius: 8, paddingHorizontal: 10, paddingVertical: 8, fontSize: 13.5, color: '#1a2540', backgroundColor: '#fff', textAlign: 'right', outlineStyle: 'none' as any },
  row: { flexDirection: 'row-reverse', gap: 10, flexWrap: 'wrap', alignItems: 'flex-end' },
  h: { fontSize: 15, fontWeight: '800', color: '#1a2540', textAlign: 'right' },
  sub: { fontSize: 12.5, color: '#64748b', textAlign: 'right' },
  box: { backgroundColor: '#fff', borderRadius: 14, borderWidth: 1, borderColor: '#eef1f6', padding: 14, marginBottom: 12, gap: 10 },
});

export const hijri = (d: string) => {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(d || '')) return '';
  try { return new Intl.DateTimeFormat('ar-SA-u-ca-islamic-umalqura-nu-latn', { day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC' }).format(new Date(`${d}T00:00:00Z`)).replace(/\s*هـ$/, '') + 'هـ'; } catch { return ''; }
};

/** منتقي تاريخ/وقت (تقويم المتصفح) بدل الكتابة النصية */
export const PickField = ({ label, value, onChange, testID, type = 'date', width = 170, editable = true }: { label?: string; value: string; onChange: (v: string) => void; testID: string; type?: 'date' | 'time'; width?: number; editable?: boolean }) => (
  <View style={{ gap: 4, width }}>
    {!!label && <Text style={mt.lbl}>{label}</Text>}
    <input type={type} value={value || ''} disabled={!editable} onChange={(e) => onChange(e.target.value)} data-testid={testID}
      style={{ border: '1px solid #cbd5e1', borderRadius: 8, padding: '7px 10px', fontSize: 13.5, color: editable ? '#1a2540' : '#475569', backgroundColor: editable ? '#fff' : '#f4f6fb', fontFamily: 'inherit', height: 37, boxSizing: 'border-box', direction: 'ltr', width: '100%', outline: 'none' }} />
  </View>
);
