import { memo } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';
import type { Crate } from '@/lib/actions';
import { crateColor } from '@/lib/crates';
import { countTracks } from '@/lib/format';
import { colors, space } from '@/lib/theme';
import { ChevronRightIcon } from './icons';
import { Text } from './text';

type Props = { crate: Crate; place: number; onPress: (crate: Crate) => void };

export const CrateRow = memo(function CrateRow({ crate, place, onPress }: Props) {
  const count = countTracks(crate.tracks.length);
  return (
    <Pressable
      role="button"
      aria-label={`${crate.name}, ${count}`}
      onPress={() => onPress(crate)}
      style={({ pressed }) => [styles.row, pressed && styles.pressed]}
    >
      <View style={[styles.tile, { backgroundColor: crateColor(place) }]} />
      <View style={styles.texts}>
        <Text kind="title" numberOfLines={1}>
          {crate.name}
        </Text>
        <Text kind="small" color="muted">
          {count}
        </Text>
      </View>
      <ChevronRightIcon color={colors.muted} />
    </Pressable>
  );
});

const styles = StyleSheet.create({
  row: {
    minHeight: 72,
    flexDirection: 'row',
    alignItems: 'center',
    gap: 14,
    paddingVertical: space[2],
    paddingHorizontal: space[4],
  },
  pressed: { backgroundColor: colors.raised },
  tile: { width: 40, height: 40, borderRadius: 10, boxShadow: 'inset 0 -2px 0 rgba(0,0,0,0.12)' },
  texts: { flex: 1, gap: 2 },
});
