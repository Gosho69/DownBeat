import { StyleSheet, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { titleFont } from '@/lib/format';
import { colors, space } from '@/lib/theme';
import { Text } from './text';

type Props = {
  title: string;
  back?: React.ReactNode; // a link above the title
  action?: React.ReactNode; // to the right of the title
  children?: React.ReactNode;
};

/** A page with its title. The space at the top keeps it out of the way of the clock and camera. */
export function Screen({ title, back, action, children }: Props) {
  const insets = useSafeAreaInsets();
  return (
    <View style={[styles.screen, { paddingTop: insets.top }]}>
      {back}
      <View style={styles.header}>
        <Text
          kind="display"
          role="heading"
          numberOfLines={2}
          maxFontSizeMultiplier={1.2}
          style={[styles.title, titleFont(title)]}
        >
          {title}
        </Text>
        {action}
      </View>
      {children}
    </View>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.canvas },
  header: {
    minHeight: 64,
    flexDirection: 'row',
    alignItems: 'center',
    paddingHorizontal: space[5],
    paddingBottom: space[3],
  },
  title: { flex: 1 },
});
