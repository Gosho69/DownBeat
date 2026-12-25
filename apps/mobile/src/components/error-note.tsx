import { useEffect } from 'react';
import { AccessibilityInfo, StyleSheet, View } from 'react-native';
import { colors, space } from '@/lib/theme';
import { AlertIcon } from './icons';
import { Text } from './text';

/** An error in plain words. */
export function ErrorNote({ message }: { message: string }) {
  // A screen reader doesn't notice by itself that something new is on the screen.
  useEffect(() => AccessibilityInfo.announceForAccessibility(message), [message]);
  return (
    <View role="alert" style={styles.note}>
      <AlertIcon color={colors.danger} />
      <Text color="danger" style={styles.text}>
        {message}
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  note: { flexDirection: 'row', gap: space[2] },
  text: { flex: 1 },
});
