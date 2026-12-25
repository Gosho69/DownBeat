import { useEffect, useRef } from 'react';
import { Pressable, StyleSheet, View, type ViewInstance } from 'react-native';
import Animated, {
  useAnimatedStyle,
  useSharedValue,
  withSequence,
  withTiming,
} from 'react-native-reanimated';
import type { Crate } from '@/lib/actions';
import { countTracks } from '@/lib/format';
import { colors, radius, shadow, space } from '@/lib/theme';
import { PlusIcon } from './icons';
import { Text } from './text';

type Props = {
  crate: Crate;
  width: number;
  suggested: boolean;
  receiving: boolean; // a card is flying to it
  onPress: (tile: ViewInstance | null) => void;
};

/** A crate to file a song into. */
export function CrateTile({ crate, width, suggested, receiving, onPress }: Props) {
  const tile = useRef<ViewInstance>(null);
  const size = useSharedValue(1);
  const bump = useAnimatedStyle(() => ({ transform: [{ scale: size.get() }] }));

  // The count goes up when the card has arrived.
  const count = countTracks(crate.tracks.length - (receiving ? 1 : 0));
  useEffect(() => {
    if (!receiving) return;
    return () => {
      size.set(withSequence(withTiming(1.25, { duration: 100 }), withTiming(1)));
    };
  }, [receiving, size]);

  return (
    <Pressable
      ref={tile}
      role="button"
      aria-label={`${crate.name}, ${count}${suggested ? ', suggested' : ''}`}
      onPress={() => onPress(tile.current)}
      style={({ pressed }) => [
        styles.tile,
        { width },
        suggested && styles.suggested,
        pressed && styles.pressed,
      ]}
    >
      {suggested && (
        <View style={styles.tag}>
          <Text kind="label" color="onStrong" maxFontSizeMultiplier={1.2}>
            Suggested
          </Text>
        </View>
      )}
      <Text kind="title" numberOfLines={2} maxFontSizeMultiplier={1.2} style={styles.name}>
        {crate.name}
      </Text>
      <Animated.View style={[styles.count, bump]}>
        <Text
          kind="dataSmall"
          color={suggested ? 'mainStrongPressed' : 'muted'}
          maxFontSizeMultiplier={1.2}
          style={styles.number}
        >
          {count}
        </Text>
      </Animated.View>
    </Pressable>
  );
}

export function NewCrateTile({ width, onPress }: { width: number; onPress: () => void }) {
  return (
    <Pressable
      role="button"
      aria-label="New crate"
      onPress={onPress}
      style={({ pressed }) => [styles.tile, styles.new, { width }, pressed && styles.pressed]}
    >
      <PlusIcon color={colors.mainStrong} />
      <Text kind="title" color="mainStrong" maxFontSizeMultiplier={1.2} style={styles.name}>
        New crate
      </Text>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  tile: {
    height: 96,
    justifyContent: 'space-between',
    padding: 13,
    backgroundColor: colors.paper,
    borderWidth: 1,
    borderColor: colors.cardEdge,
    borderRadius: 14,
    boxShadow: shadow.card,
  },
  suggested: { backgroundColor: colors.tint, borderColor: colors.mainStrong },
  pressed: { backgroundColor: colors.raised },
  tag: {
    position: 'absolute',
    top: -11,
    right: 12,
    paddingVertical: 2,
    paddingHorizontal: space[2],
    backgroundColor: colors.mainStrong,
    borderRadius: radius.sm,
  },
  name: { fontSize: 16, lineHeight: 21 },
  count: { alignSelf: 'flex-start' },
  number: { fontSize: 13, lineHeight: 17 },
  new: {
    height: 56,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    gap: space[2],
    paddingVertical: 0,
    backgroundColor: 'transparent',
    borderStyle: 'dashed',
    borderColor: colors.controlEdge,
    boxShadow: 'none',
  },
});
