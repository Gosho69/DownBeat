import { StyleSheet, View } from 'react-native';
import { colors, radius } from '@/lib/theme';
import { Text } from './text';

/** A number with its unit, like 96 BPM. */
export function Readout({ value, unit }: { value: string; unit: string }) {
  return (
    <View style={styles.readout}>
      <Text kind="readout" maxFontSizeMultiplier={1.2} style={styles.value}>
        {value}
      </Text>
      <Text kind="small" color="consoleMuted" maxFontSizeMultiplier={1.2} style={styles.unit}>
        {unit}
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  readout: {
    minHeight: 46,
    flexDirection: 'row',
    alignItems: 'baseline',
    gap: 6,
    paddingVertical: 8,
    paddingHorizontal: 12,
    backgroundColor: colors.console2,
    borderWidth: 1,
    borderColor: colors.consoleRule,
    borderRadius: radius.md + 2,
  },
  value: { color: colors.white, fontSize: 22 },
  unit: { fontSize: 13 },
});
