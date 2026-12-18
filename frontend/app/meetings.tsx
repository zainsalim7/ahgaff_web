import React, { useCallback, useEffect, useState } from 'react';
import { View, Text, ScrollView, TouchableOpacity, ActivityIndicator, Platform } from 'react-native';
import { useAuth } from '../src/contexts/AuthContext';
import { SafeAreaView } from 'react-native-safe-area-context';
import { Ionicons } from '@expo/vector-icons';
import { router, useLocalSearchParams } from 'expo-router';
import api from '../src/services/api';
import { Btn, Badge } from '../src/components/rc/rcUi';
import { Council, errText, mt } from '../src/components/meetings/mtUi';
import { CouncilForm } from '../src/components/meetings/CouncilForm';
import { CouncilView } from '../src/components/meetings/CouncilView';
import { SessionEditor } from '../src/components/meetings/SessionEditor';
import { MeetingsSummary } from '../src/components/meetings/MeetingsSummary';

const ICON: Record<string, any> = { trustees: 'ribbon-outline', university: 'business-outline', faculty: 'school-outline', department: 'library-outline', unit: 'briefcase-outline', committee: 'git-network-outline' };

const CouncilCard = ({ c, onOpen }: { c: Council; onOpen: () => void }) => (
  <TouchableOpacity onPress={onOpen} testID={`council-card-${c.id}`} style={{ flexBasis: 300, flexGrow: 1, maxWidth: 460, backgroundColor: '#fff', borderRadius: 14, borderWidth: 1, borderColor: '#eef1f6', padding: 14, gap: 8, borderRightWidth: 4, borderRightColor: c.my_role ? '#1a3a6b' : '#cbd5e1' }}>
    <View style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 8 }}>
      <Ionicons name={ICON[c.type]} size={20} color="#1a3a6b" />
      <Text style={{ flex: 1, fontSize: 15.5, fontWeight: '800', color: '#1a2540', textAlign: 'right' }} numberOfLines={2}>{c.name}</Text>
    </View>
    <Text style={mt.sub}>{c.type_ar} · {c.owner_name} · {c.members.filter((m) => m.active).length} عضو</Text>
    <View style={{ flexDirection: 'row-reverse', gap: 6, flexWrap: 'wrap' }}>
      {c.my_role ? <Badge text={`صفتك: ${c.my_role_ar}`} color="#1565c0" /> : <Badge text="لست عضواً — تعريف فقط" color="#6d28d9" />}
      {!c.is_active && <Badge text="معطّل" color="#c62828" />}
    </View>
  </TouchableOpacity>
);

export default function MeetingsPage() {
  const qp = useLocalSearchParams<{ council?: string; session?: string }>();
  const [items, setItems] = useState<Council[] | null>(null);
  const [canManage, setCanManage] = useState(false);
  const [err, setErr] = useState(''); const [form, setForm] = useState(false);
  const { user, logout } = useAuth();
  const webTeacher = Platform.OS === 'web' && user?.role === 'teacher';
  const load = useCallback(async () => {
    try { const [a, l] = await Promise.all([api.get('/meetings/access'), api.get('/meetings/councils')]); setCanManage(a.data.can_manage); setItems(l.data.items); }
    catch (e) { setErr(errText(e, 'تعذر جلب المجالس')); setItems([]); }
  }, []);
  useEffect(() => { load(); }, [load]);
  const go = (p: { council?: string; session?: string }) => router.setParams({ council: p.council, session: p.session } as any);
  const council = items?.find((c) => c.id === qp.council) || null;
  const crumb = qp.session ? 'محضر الجلسة' : council ? council.name : '';
  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: '#f4f6fb' }} edges={['bottom']}>
      <ScrollView style={{ flex: 1 }} contentContainerStyle={{ padding: 20, paddingBottom: 60, maxWidth: 1280, width: '100%', alignSelf: 'center' }}>
        <View style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 10, marginBottom: 16, flexWrap: 'wrap' }}>
          <View style={{ flex: 1, minWidth: 240 }}>
            <Text style={{ fontSize: 26, fontWeight: '700', color: '#1a2540', textAlign: 'right' }} testID="meetings-title">اجتماعات ومجالس الجامعة</Text>
            <View style={{ flexDirection: 'row-reverse', gap: 6, marginTop: 4 }}>
              <TouchableOpacity onPress={() => go({})} testID="meetings-crumb-home"><Text style={{ color: crumb ? '#1565c0' : '#64748b', fontSize: 13 }}>مجالسي</Text></TouchableOpacity>
              {!!crumb && <Text style={{ color: '#64748b', fontSize: 13 }}>‹ {crumb}</Text>}
            </View>
          </View>
          {webTeacher && <Btn icon="log-out-outline" label="تسجيل الخروج" color="#c62828" outline onPress={async () => { await logout(); router.replace('/login' as any); }} testID="meetings-logout" />}
          {!qp.council && !qp.session && canManage && <Btn icon="add-circle-outline" label="مجلس / لجنة جديدة" color="#1a3a6b" onPress={() => setForm(true)} testID="council-new-btn" />}
        </View>
        {!!err && <Text style={{ color: '#c62828', textAlign: 'right', marginBottom: 8 }} testID="meetings-error">{err}</Text>}
        {qp.session ? <SessionEditor key={String(qp.session)} sessionId={String(qp.session)} onBack={() => go({ council: qp.council })} />
          : !items ? <ActivityIndicator style={{ marginTop: 30 }} />
          : council ? <CouncilView key={council.id} council={council} onBack={() => go({})} onOpen={(id) => go({ council: council.id, session: id })} onChanged={load} />
          : items.length === 0 ? (
            <View style={[mt.box, { alignItems: 'center', paddingVertical: 36 }]} testID="meetings-empty">
              <Ionicons name="people-circle-outline" size={44} color="#94a3b8" />
              <Text style={{ color: '#475569', fontSize: 14, textAlign: 'center' }}>{canManage ? 'لم يُعرَّف أي مجلس ضمن نطاقك بعد. ابدأ بـ«مجلس / لجنة جديدة».' : 'لست عضواً في أي مجلس. كل مجلس مغلق على أعضائه.'}</Text>
            </View>)
          : <><MeetingsSummary /><View style={{ flexDirection: 'row-reverse', flexWrap: 'wrap', gap: 12 }} testID="councils-grid">{items.map((c) => <CouncilCard key={c.id} c={c} onOpen={() => go({ council: c.id })} />)}</View></>}
        {form && <CouncilForm council={null} onClose={() => setForm(false)} onSaved={(c) => { setForm(false); load().then(() => go({ council: c.id })); }} />}
      </ScrollView>
    </SafeAreaView>
  );
}
