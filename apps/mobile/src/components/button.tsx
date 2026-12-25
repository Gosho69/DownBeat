import { Pressable, StyleSheet } from 'react-native';
import { colors, radius, space } from '@/lib/theme';
import { Text } from './text';

type Props = {
  title: string;
  onPress: () => void;
  kind?: 'primary' | 'secondary' | 'tonal' | 'danger';
  large?: boolean; // for Skip and Keep
  disabled?: boolean;
};

export function Button({ title, onPress, kind = 'secondary', large, disabled = false }: Props) {
  return (
    <Pressable
      role="button"
      onPress={onPress}
      disabled={disabled}
      style={({ pressed }) => [
        styles.button,
        styles[kind],
        large && styles.large,
        pressed && PRESSED[kind],
        disabled && styles.disabled,
      ]}
    >
      <Text
        kind={large ? 'title' : 'action'}
        color={disabled ? 'muted' : TEXT_COLOR[kind]}
        maxFontSizeMultiplier={large ? 1.4 : 2}
        style={styles.text}
      >
        {title}
      </Text>
    </Pressable>
  );
}

const TEXT_COLOR = {
  primary: 'onStrong',
  secondary: 'text',
  tonal: 'onTonal',
  danger: 'danger',
} as const;

const styles = StyleSheet.create({
  button: {
    minHeight: 44,
    alignItems: 'center',
    justifyContent: 'center',
    paddingHorizontal: space[4],
    borderWidth: 1,
    borderRadius: radius.md,
  },
  text: { textAlign: 'center' },
  large: { flex: 1, minHeight: 60, borderRadius: 14 },
  primary: {
    backgroundColor: colors.mainStrong,
    borderColor: colors.mainStrongPressed,
    boxShadow: 'inset 0 1px 0 rgba(255,255,255,0.35), inset 0 -2px 0 rgba(0,0,0,0.18)',
  },
  secondary: {
    backgroundColor: colors.raised,
    borderColor: colors.controlEdge,
    borderBottomColor: colors.controlShade,
  },
  tonal: { backgroundColor: colors.tonal, borderColor: colors.tonalEdge },
  danger: { borderColor: 'transparent' }, // only red text, for things like Log out
  disabled: { backgroundColor: colors.rule, borderColor: colors.rule, boxShadow: 'none' },
});

const PRESSED = StyleSheet.create({
  primary: {
    backgroundColor: colors.mainStrongPressed,
    boxShadow: 'inset 0 2px 3px rgba(0,0,0,0.25)',
  },
  secondary: { backgroundColor: colors.paper },
  tonal: { backgroundColor: colors.tint },
  danger: { backgroundColor: colors.paper },
});
