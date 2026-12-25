import { useEffect } from 'react';
import { AccessibilityInfo, Pressable, StyleSheet, useWindowDimensions, View } from 'react-native';
import { colors, radius, shadow, space } from '@/lib/theme';
import { Text } from './text';

export type ToastContent = { text: string; undo?: () => void };

/**
 * What just happened, with a way back. The space for it is always there, so nothing above it moves
 * when a toast comes.
 */
export function ToastArea({ toast }: { toast: ToastContent | null }) {
  const small = useWindowDimensions().height < 700;
  // Without Undo it says why nothing happened. Whoever can't see it has to hear it, every time.
  useEffect(() => {
    if (toast && !toast.undo) AccessibilityInfo.announceForAccessibility(toast.text);
  }, [toast]);
  return (
    <View style={[styles.area, small && { height: 64 }]}>
      {toast && (
        <View style={styles.toast}>
          <Text
            numberOfLines={toast.undo ? 1 : 2}
            maxFontSizeMultiplier={1.4}
            style={[styles.text, !toast.undo && styles.alone]}
          >
            {toast.text}
          </Text>
          {toast.undo && (
            <Pressable role="button" onPress={toast.undo} style={styles.undo}>
              <Text kind="action" color="accent" maxFontSizeMultiplier={1.4}>
                Undo
              </Text>
            </Pressable>
          )}
        </View>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  area: { height: 80, justifyContent: 'center', marginTop: 'auto', paddingHorizontal: 20 },
  toast: {
    minHeight: 50,
    flexDirection: 'row',
    alignItems: 'center',
    paddingLeft: space[4],
    backgroundColor: colors.console,
    borderWidth: 1,
    borderColor: colors.consoleRule,
    borderRadius: radius.lg,
    boxShadow: shadow.raised,
  },
  text: { flex: 1, paddingVertical: 3, color: colors.white },
  alone: { paddingRight: space[4] },
  undo: { minHeight: 48, justifyContent: 'center', paddingHorizontal: space[4] },
});
