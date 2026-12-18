import React, { useEffect, useState } from 'react';
import { View, Text, TouchableOpacity } from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import { router } from 'expo-router';
import api from '../../services/api';

const open = (council: string, session?: string) => router.push({ pathname: '/meetings', params: session ? { council, session } : { council } } as any);

const Row = ({ icon, color, text, sub, onPress, testID }: { icon: any; color: string; text: string; sub?: string; onPress: () => void; testID: string }) => (
  <TouchableOpacity onPress={onPress} testID={testID} style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 8, paddingVertical: 6, borderBottomWidth: 1, borderBottomColor: '#f1f5f9' }}>
    <Ionicons name={icon} size={16} color={color} />
    <View style={{ flex: 1 }}>
      <Text style={{ fontSize: 13, fontWeight: '700', color: '#1a2540', textAlign: 'right' }} numberOfLines={1}>{text}</Text>
      {!!sub && <Text style={{ fontSize: 11.5, color: '#64748b', textAlign: 'right' }} numberOfLines={1}>{sub}</Text>}
    </View>
    <Ionicons name="chevron-back" size={14} color="#94a3b8" />
  </TouchableOpacity>
);

/** بطاقة العضو: جلساته القادمة وقراراته المتأخرة وما ينتظر توقيعه عبر كل مجالسه — لا تظهر لغير الأعضاء */
export const MeetingsSummary = ({ compact }: { compact?: boolean }) => {
  const [d, setD] = useState<any>(null);
  useEffect(() => { api.get('/meetings/my-summary').then((r) => setD(r.data)).catch(() => {}); }, []);
  if (!d || !d.councils) return null;
  const n = d.upcoming.length + d.overdue.length + d.to_sign.length + d.referrals.length;
  if (!n && compact) return null;
  const max = compact ? 3 : 6;
  return (
    <View style={{ backgroundColor: '#fff', borderRadius: 14, borderWidth: 1, borderColor: '#eef1f6', padding: 14, marginBottom: 14, gap: 4 }} testID="meetings-summary">
      <View style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 8, marginBottom: 4 }}>
        <Ionicons name="people-circle" size={20} color="#1a3a6b" />
        <Text style={{ flex: 1, fontSize: 15, fontWeight: '800', color: '#1a2540', textAlign: 'right' }}>مجالسي: القادم والمتأخر</Text>
        {compact && <TouchableOpacity onPress={() => router.push('/meetings' as any)} testID="meetings-summary-all"><Text style={{ color: '#1565c0', fontSize: 12.5, fontWeight: '700' }}>كل المجالس</Text></TouchableOpacity>}
      </View>
      {!n && <Text style={{ color: '#64748b', fontSize: 13, textAlign: 'right' }} testID="meetings-summary-empty">لا جلسات قادمة ولا قرارات متأخرة.</Text>}
      {d.to_sign.map((x: any) => <Row key={`s${x.session_id}`} icon="finger-print" color="#6d28d9" text={`محضر ينتظر توقيعك — ${x.council_name}`} sub={`الجلسة ${x.number} · ${x.date}`} onPress={() => open(x.council_id, x.session_id)} testID={`ms-sign-${x.session_id}`} />)}
      {d.upcoming.slice(0, max).map((x: any) => <Row key={`u${x.session_id}`} icon="calendar" color="#1565c0" text={`${x.status === 'draft' ? 'مسودة جلسة' : 'جلسة قادمة'} — ${x.council_name}`}
        sub={`الجلسة ${x.number} · ${x.date}${x.start_time ? ` ${x.start_time}` : ''}${x.place ? ` · ${x.place}` : ''} · ${x.items} بند`} onPress={() => open(x.council_id, x.session_id)} testID={`ms-upcoming-${x.session_id}`} />)}
      {d.referrals.map((x: any) => <Row key={`r${x.council_id}`} icon="arrow-up-circle" color="#ef6c00" text={`${x.count} إحالة واردة بانتظار الإدراج — ${x.council_name}`} onPress={() => open(x.council_id)} testID={`ms-ref-${x.council_id}`} />)}
      {d.overdue.slice(0, max).map((x: any) => <Row key={`o${x.session_id}${x.item_id}`} icon="alert-circle" color="#c62828" text={`قرار متأخر (${x.decision_no}) — ${x.title}`}
        sub={`${x.council_name} · الموعد ${x.due_date}${x.assignee ? ` · ${x.assignee}` : ''}`} onPress={() => open(x.council_id)} testID={`ms-overdue-${x.item_id}`} />)}
      {d.overdue.length > max && <Text style={{ color: '#c62828', fontSize: 12, textAlign: 'right', marginTop: 4 }}>و{d.overdue.length - max} قراراً متأخراً آخر — راجع «سجل القرارات» في كل مجلس.</Text>}
    </View>
  );
};
