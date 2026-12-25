import { StyleSheet, View } from 'react-native';
import { colors, radius } from '@/lib/theme';
import { Text } from './text';

export function Counter({ place, of }: { place: number; of: number }) {
  return (
    <View aria-label={`Song ${place} of ${of}`} accessible style={styles.counter}>
      <Text kind="dataSmall" color="muted" maxFontSizeMultiplier={1.4} style={styles.count}>
        {place} / {of}
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  counter: {
    justifyContent: 'center',
    paddingVertical: 4,
    paddingHorizontal: 10,
    backgroundColor: colors.paper,
    borderWidth: 1,
    borderColor: colors.cardEdge,
    borderRadius: radius.md,
  },
  count: { fontSize: 13, lineHeight: 17 },
});
