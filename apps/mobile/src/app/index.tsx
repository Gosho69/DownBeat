import { useEffect, useState } from 'react';
import { StyleSheet, Text, View } from 'react-native';

import { API_URL } from '@/lib/config';
import { colors, radius, space } from '@/lib/theme';

type Status = 'checking' | 'ok' | 'offline';

export default function HomeScreen() {
  const [status, setStatus] = useState<Status>('checking');

  useEffect(() => {
    fetch(`${API_URL}/health`)
      .then((res) => setStatus(res.ok ? 'ok' : 'offline'))
      .catch(() => setStatus('offline'));
  }, []);

  return (
    <View style={styles.container}>
      <View style={styles.row}>
        <View style={styles.mark} />
        <Text style={styles.title}>DownBeat Dig</Text>
      </View>
      <Text style={styles.body}>API: {status}</Text>
      <Text style={styles.small}>{API_URL}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
    gap: space[2],
    backgroundColor: colors.background,
  },
  row: { flexDirection: 'row', alignItems: 'center', gap: space[2] },
  mark: { width: 16, height: 16, borderRadius: radius.sm / 2, backgroundColor: colors.tertiary },
  title: { color: colors.text, fontSize: 28, fontWeight: '800' },
  body: { color: colors.text, fontSize: 16 },
  small: { color: colors.muted, fontSize: 12 },
});
