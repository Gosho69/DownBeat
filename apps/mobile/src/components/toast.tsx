import { Pressable, StyleSheet, View } from 'react-native';
import { colors, radius, shadow, space } from '@/lib/theme';
import { Text } from './text';

/** What just happened, with a way back. */
export function Toast({ text, onUndo }: { text: string; onUndo: () => void }) {
  return (
    <View style={styles.toast}>
      <Text numberOfLines={1} maxFontSizeMultiplier={1.4} style={styles.text}>
        {text}
      </Text>
      <Pressable role="button" onPress={onUndo} style={styles.undo}>
        <Text kind="action" color="accent" maxFontSizeMultiplier={1.4}>
          Undo
        </Text>
      </Pressable>
    </View>
  );
}

const styles = StyleSheet.create({
  toast: {
    flexDirection: 'row',
    alignItems: 'center',
    paddingLeft: space[4],
    backgroundColor: colors.console,
    borderWidth: 1,
    borderColor: colors.consoleRule,
    borderRadius: radius.lg,
    boxShadow: shadow.raised,
  },
  text: { flex: 1, color: colors.white },
  undo: { minHeight: 48, justifyContent: 'center', paddingHorizontal: space[4] },
});
