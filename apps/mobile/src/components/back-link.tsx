import { Link } from 'expo-router';
import { Pressable, StyleSheet } from 'react-native';
import { colors, space } from '@/lib/theme';
import { ChevronLeftIcon } from './icons';
import { Text } from './text';

/** Above the title of a page that was opened from Crates. */
export function BackToCrates() {
  return (
    <Link href="/crates" dismissTo asChild>
      <Pressable style={styles.back}>
        <ChevronLeftIcon color={colors.mainStrong} />
        <Text kind="title" color="mainStrong">
          Crates
        </Text>
      </Pressable>
    </Link>
  );
}

const styles = StyleSheet.create({
  back: {
    minHeight: 44,
    alignSelf: 'flex-start',
    flexDirection: 'row',
    alignItems: 'center',
    gap: space[2],
    paddingHorizontal: space[4],
  },
});
