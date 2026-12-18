import React, { useCallback, useEffect, useState } from 'react';
import { View, Text, ScrollView, StyleSheet, ActivityIndicator, RefreshControl, useWindowDimensions, Platform, TouchableOpacity } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { Ionicons } from '@expo/vector-icons';
import * as FileSystem from 'expo-file-system/legacy';
import * as Sharing from 'expo-sharing';
import api from '../../services/api';
import { useAuthStore } from '../../store/authStore';
import { exportName, filenameFromResponse } from '../../utils/exportName';
import { DASH } from './dashTheme';
import { DashHeader } from './DashHeader';
import { DashScopeFilter } from './DashScopeFilter';
import { DashKpis } from './DashKpis';
import { DashAlerts } from './DashAlerts';
import { MeetingsSummary } from '../meetings/MeetingsSummary';
import { DashAttendanceChart } from './DashAttendanceChart';
import { DashFinance } from './DashFinance';
import { DashTeachers } from './DashTeachers';
import { DashStudents } from './DashStudents';
import { DashRooms } from './DashRooms';
import { DashViewTabs, DashView } from './DashViewTabs';
import { DashUnitFilter } from './DashUnitFilter';
import { HRDashboardView } from './HRDashboardView';
import { DashModulesGrid } from './DashModulesGrid';
import { DashExtraTasksGrid } from './DashExtraTasksGrid';

type Period = 'day' | 'week' | 'month';

const downloadBlob = async (res: any, name: string) => {
  if (Platform.OS === 'web') {
    const url = window.URL.createObjectURL(new Blob([res.data]));
    const a = document.createElement('a');
    a.href = url; a.download = name; a.click();
    window.URL.revokeObjectURL(url);
    return;
  }
  const path = `${FileSystem.documentDirectory}${name}`;
  const reader = new FileReader();
  reader.onloadend = async () => {
    await FileSystem.writeAsStringAsync(path, (reader.result as string).split(',')[1], { encoding: FileSystem.EncodingType.Base64 });
    await Sharing.shareAsync(path);
  };
  reader.readAsDataURL(new Blob([res.data]));
};

export const ManagementDashboard = () => {
  const { user } = useAuthStore();
  const { width } = useWindowDimensions();
  const compact = width < 760;

  const [period, setPeriod] = useState<Period>('week');
  const [facultyId, setFacultyId] = useState('');
  const [departmentId, setDepartmentId] = useState('');
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState('');
  const [exporting, setExporting] = useState<'' | 'pdf' | 'excel'>('');
  const [view, setView] = useState<DashView>('modules');
  const [orgUnitId, setOrgUnitId] = useState('');
  const [hrData, setHrData] = useState<any>(null);
  const [hrLoading, setHrLoading] = useState(false);

  const params = { period, faculty_id: facultyId || undefined, department_id: departmentId || undefined };
  const hrParams = { period, org_unit_id: orgUnitId || undefined };

  const load = useCallback(async (silent = false) => {
    if (!silent) setLoading(true);
    setError('');
    try {
      const res = await api.get('/dashboard/management', { params: { period, faculty_id: facultyId || undefined, department_id: departmentId || undefined } });
      setData(res.data);
    } catch (e: any) {
      setError(e?.response?.data?.detail || 'تعذر تحميل لوحة القيادة');
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, [period, facultyId, departmentId]);

  const loadHR = useCallback(async () => {
    setHrLoading(true);
    setError('');
    try {
      const res = await api.get('/dashboard/management/hr', { params: { period, org_unit_id: orgUnitId || undefined } });
      setHrData(res.data);
    } catch (e: any) {
      setError(e?.response?.data?.detail || 'تعذر تحميل بيانات شؤون الموظفين');
    } finally {
      setHrLoading(false);
      setRefreshing(false);
    }
  }, [period, orgUnitId]);

  useEffect(() => { load(); }, [load]);
  useEffect(() => { if (view === 'hr') loadHR(); }, [view, loadHR]);

  const onExport = async (fmt: 'pdf' | 'excel') => {
    setExporting(fmt);
    try {
      const isHR = view === 'hr';
      const res = await api.get(isHR ? '/dashboard/management/hr/export' : '/dashboard/management/export', { params: { ...(isHR ? hrParams : params), fmt }, responseType: 'blob' });
      const label = isHR ? hrData?.hr?.scope?.label : data?.scope?.label;
      const name = filenameFromResponse(res, exportName([isHR ? 'لوحة القيادة - شؤون الموظفين' : 'لوحة القيادة', label, data?.period_label], fmt === 'pdf' ? 'pdf' : 'xlsx'));
      await downloadBlob(res, name);
    } catch {
      setError('تعذر تصدير اللوحة');
    } finally {
      setExporting('');
    }
  };

  const onScope = (f: string, d: string) => { setFacultyId(f); setDepartmentId(d); };

  const isHR = view === 'hr';
  const isModules = view === 'modules';
  const showHR = !!data?.sections?.hr;

  if (loading && !data) {
    return (
      <SafeAreaView style={styles.container}>
        <View style={styles.center}><ActivityIndicator size="large" color={DASH.navy} /><Text style={styles.loadingText}>جارٍ تجهيز لوحة القيادة…</Text></View>
      </SafeAreaView>
    );
  }

  // 🔑 حتى لو فشل تحميل التحليلات الأكاديمية (403 لمستخدم بلا صلاحيات لوحة القيادة)، تبقى الوحدات متاحة
  // لأنها مبنية فقط على صلاحيات المستخدم المحلية — لا تعتمد على استجابة /dashboard/management
  if (error && !data && !isModules) {
    return (
      <SafeAreaView style={styles.container}>
        <View style={styles.center} testID="dash-error">
          <Ionicons name="cloud-offline-outline" size={48} color="#cbd5e1" />
          <Text style={styles.errText}>{error}</Text>
          <TouchableOpacity style={styles.retry} onPress={() => load()} testID="dash-retry-btn"><Text style={styles.retryText}>إعادة المحاولة</Text></TouchableOpacity>
          <DashViewTabs view={view} onChange={setView} showHR={false} />
        </View>
      </SafeAreaView>
    );
  }

  const semester = data?.semester?.name ? `${data.semester.name}` : '';
  const twoCol = width >= 1100;

  return (
    <SafeAreaView style={styles.container} edges={['top', 'bottom']}>
      <ScrollView
        contentContainerStyle={[styles.content, { maxWidth: 1400, alignSelf: 'center', width: '100%' }]}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={() => { setRefreshing(true); isHR ? loadHR() : load(true); }} />}
        testID="management-dashboard"
      >
        <DashHeader
          userName={user?.full_name}
          kicker={isHR ? 'لوحة القيادة — شؤون الموظفين' : isModules ? 'لوحة القيادة — الوحدات' : 'لوحة القيادة'}
          scopeIcon={isHR ? 'people-circle-outline' : isModules ? 'grid-outline' : 'business-outline'}
          scopeLabel={isHR ? hrData?.hr?.scope?.label || 'كل الوحدات التنظيمية' : isModules ? 'الوحدات المتاحة ضمن صلاحياتك' : data?.scope?.label || ''}
          semester={isHR || isModules ? '' : semester}
          generatedAt={(isHR ? hrData?.generated_at : data?.generated_at) || ''}
          period={period}
          onPeriod={setPeriod}
          exporting={exporting}
          onExport={onExport}
          onRefresh={() => (isHR ? loadHR() : load(true))}
          compact={compact}
          readOnly={!!data?.scope?.read_only}
          canExport={!isModules && data?.sections?.export !== false}
          showPeriod={!isModules}
        />
        <MeetingsSummary compact />
        <View style={styles.filterRow}>
          {isHR ? (
            <DashUnitFilter units={hrData?.units || []} value={orgUnitId} onChange={setOrgUnitId} />
          ) : isModules ? (
            <View />
          ) : data?.scope?.can_filter ? (
            <DashScopeFilter faculties={data.scope.faculties} departments={data.scope.departments} facultyId={facultyId} departmentId={departmentId} onChange={onScope} />
          ) : <View />}
          <DashViewTabs view={view} onChange={setView} showHR={showHR} />
        </View>
        {!!error && !isModules && <View style={styles.inlineErr} testID="dash-inline-error"><Text style={styles.inlineErrText}>{error}</Text></View>}
        {(loading || hrLoading) && <View style={styles.overlay}><ActivityIndicator color={DASH.navy} /></View>}
        {isHR ? (
          hrData?.hr && <HRDashboardView data={hrData} compact={compact} width={Math.min(width, 1400) - 64} />
        ) : isModules ? (
          <>
            <DashModulesGrid numbers={data?.numbers} />
            <DashExtraTasksGrid />
          </>
        ) : data && (
          <>
            <DashKpis n={data.numbers} periodLabel={data.period_label} compact={compact} />
            {data.sections?.alerts && <DashAlerts alerts={data.alerts} />}
            {data.chart && <DashAttendanceChart groupBy={data.chart.group_by} points={data.chart.points} periodLabel={data.period_label} width={Math.min(width, 1400) - 64} />}
            {data.teachers && <DashTeachers t={data.teachers} periodLabel={data.period_label} />}
            <View style={[styles.cols, twoCol && { flexDirection: 'row-reverse' }]}>
              {data.students && <View style={{ flex: 1 }}><DashStudents s={data.students} periodLabel={data.period_label} /></View>}
              {data.rooms && <View style={{ flex: 1 }}><DashRooms r={data.rooms} /></View>}
            </View>
            {data.finance && <DashFinance f={data.finance} />}
          </>
        )}
      </ScrollView>
    </SafeAreaView>
  );
};

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: DASH.bg },
  content: { padding: 16, paddingBottom: 40 },
  filterRow: { flexDirection: 'row-reverse', alignItems: 'center', justifyContent: 'space-between', gap: 10, flexWrap: 'wrap', marginBottom: 16 },
  center: { flex: 1, alignItems: 'center', justifyContent: 'center', gap: 12, padding: 24 },
  loadingText: { color: DASH.muted, fontSize: 13 },
  errText: { color: DASH.red, fontSize: 14, textAlign: 'center' },
  retry: { backgroundColor: DASH.navy, paddingHorizontal: 18, paddingVertical: 10, borderRadius: 10 },
  retryText: { color: '#fff', fontWeight: '700' },
  inlineErr: { backgroundColor: '#fef2f2', borderColor: '#fecaca', borderWidth: 1, borderRadius: 10, padding: 10, marginBottom: 12 },
  inlineErrText: { color: DASH.red, textAlign: 'right', fontSize: 12 },
  overlay: { alignItems: 'center', paddingVertical: 6 },
  cols: { gap: 16 },
});
