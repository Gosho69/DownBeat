import { Text as NativeText, type TextProps } from 'react-native';
import { colors, type } from '@/lib/theme';

type Props = TextProps & { kind?: keyof typeof type; color?: keyof typeof colors };

/** All text goes through here, because React Native has no font for the whole app. */
export function Text({ kind = 'body', color = 'text', style, ...props }: Props) {
  return <NativeText style={[type[kind], { color: colors[color] }, style]} {...props} />;
}
