import { useState } from 'react';
import {
  StyleSheet,
  TextInput,
  View,
  type TextInputInstance,
  type TextInputProps,
} from 'react-native';
import { colors, radius, space } from '@/lib/theme';
import { Text } from './text';

type Props = Omit<TextInputProps, 'style'> & {
  label: string;
  error?: string;
  hint?: string;
  ref?: React.Ref<TextInputInstance>;
  children?: React.ReactNode; // a button at the end of the field
};

export function Field({ label, error, hint, children, onFocus, onLayout, ...props }: Props) {
  const [focused, setFocused] = useState(false);
  const note = error ?? hint;
  return (
    <View style={styles.field} onLayout={onLayout}>
      <Text kind="action">{label}</Text>
      <View style={[styles.box, focused && styles.focused, error !== undefined && styles.wrong]}>
        <TextInput
          accessibilityLabel={label}
          accessibilityHint={note}
          placeholderTextColor={colors.muted}
          selectionColor={colors.mainStrong}
          keyboardAppearance="dark"
          onFocus={(event) => {
            setFocused(true);
            onFocus?.(event);
          }}
          onBlur={() => setFocused(false)}
          style={styles.input}
          {...props}
        />
        {children}
      </View>
      {note && (
        <Text kind="small" color={error ? 'danger' : 'muted'}>
          {note}
        </Text>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  field: { gap: space[2] },
  box: {
    flexDirection: 'row',
    alignItems: 'center',
    backgroundColor: colors.paper2,
    borderWidth: 1,
    borderColor: colors.inputEdge,
    borderRadius: radius.md,
  },
  focused: { borderColor: colors.mainStrong },
  wrong: { borderColor: colors.danger },
  // No line height here: with one, iOS moves the text down.
  input: {
    flex: 1,
    minHeight: 46,
    paddingHorizontal: space[3],
    color: colors.text,
    fontFamily: 'IBMPlexSans-Regular',
    fontSize: 16,
  },
});
