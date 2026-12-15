import React from 'react';
import { View, Text, ScrollView } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { ResultsNav, useResultsGo } from '../src/components/results/ResultsNav';
import { ResultBlocksPanel } from '../src/components/results/ResultBlocksPanel';

export default function ResultBlocksPage() {
  const go = useResultsGo();
  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: '#f4f6fb' }} edges={['bottom']}>
      <ScrollView style={{ flex: 1 }} contentContainerStyle={{ padding: 20, paddingBottom: 60, maxWidth: 1440, width: '100%', alignSelf: 'center' }}>
        <View style={{ alignItems: 'flex-end', marginBottom: 18 }}>
          <Text style={{ fontSize: 26, fontWeight: '700', color: '#1a2540', textAlign: 'right', marginBottom: 6 }} testID="result-blocks-title">حجب النتائج</Text>
          <ResultsNav current="/result-blocks" crumbs={[{ label: 'مركز النتائج', onPress: () => go({ pathname: '/results-center' }, { back: true }) }, { label: 'حجب النتائج' }]} />
        </View>
        <ResultBlocksPanel />
      </ScrollView>
    </SafeAreaView>
  );
}
