import { KeyboardAvoidingView, Modal, Pressable, StyleSheet, View } from 'react-native';
import { useReducedMotion } from 'react-native-reanimated';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { colors, radius, space } from '@/lib/theme';
import { CloseIcon } from './icons';
import { Text } from './text';

type Props = { title: string; onClose: () => void; children: React.ReactNode };

/** A small sheet at the bottom of the screen. The back button of Android closes it too. */
export function Sheet({ title, onClose, children }: Props) {
  const insets = useSafeAreaInsets();
  const calm = useReducedMotion();
  return (
    <Modal transparent animationType={calm ? 'none' : 'fade'} onRequestClose={onClose}>
      <KeyboardAvoidingView behavior="padding" style={styles.screen}>
        {/* A screen reader has the button with the cross, so it can skip the space above. */}
        <Pressable onPress={onClose} accessible={false} style={styles.outside} />
        <View style={[styles.sheet, { paddingBottom: insets.bottom + space[4] }]}>
          <View style={styles.head}>
            <Text kind="title" role="heading" style={styles.title}>
              {title}
            </Text>
            <Pressable role="button" aria-label="Close" onPress={onClose} style={styles.close}>
              <CloseIcon color={colors.muted} size={24} />
            </Pressable>
          </View>
          {children}
        </View>
      </KeyboardAvoidingView>
    </Modal>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.scrim },
  outside: { flex: 1, minHeight: 80 },
  sheet: {
    flexShrink: 1,
    paddingTop: space[2],
    backgroundColor: colors.canvas,
    borderWidth: 1,
    borderBottomWidth: 0,
    borderColor: colors.cardEdge,
    borderTopLeftRadius: radius.xxl,
    borderTopRightRadius: radius.xxl,
  },
  head: { flexDirection: 'row', alignItems: 'center', paddingLeft: 20, paddingRight: space[2] },
  title: { flex: 1 },
  close: { width: 48, height: 48, alignItems: 'center', justifyContent: 'center' },
});
