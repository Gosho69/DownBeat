import type { Track } from '@downbeat/shared';
import { useEffect } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';
import Animated, {
  Easing,
  interpolate,
  useAnimatedStyle,
  useSharedValue,
  withTiming,
} from 'react-native-reanimated';
import { describe, previewNote } from '@/lib/format';
import { useMedia } from '@/lib/media';
import type { Player } from '@/lib/player';
import { useLibrary } from '@/lib/sync';
import { colors, radius, shadow, space } from '@/lib/theme';
import { PlayButton } from './play-button';
import { Text } from './text';
import { TrackTitle } from './track-title';
import { Waveform } from './waveform';

const PADDING = 20;
const NUMBERS = 64; // width of BPM and key
const NAMES = 72; // height of title and artist
const PLAY = 48;

export const CARD_HEIGHT = 2 + PADDING + NAMES + space[2] + PLAY + space[4];

type Props = {
  track: Track;
  width: number;
  player?: Player; // a card that flies away has none
  onOpen?: () => void;
  onLater?: () => void;
};

/** The song that is being organised. The card is always equally high, so the crates never move. */
export function SongCard({ track, width, player, onOpen, onLater }: Props) {
  const media = useMedia(track.id);
  const { offline } = useLibrary();
  const note = previewNote(media, player?.broken ?? false, offline);
  const inner = width - 2 * PADDING - 2;
  return (
    <View style={styles.card}>
      <Pressable
        role="button"
        aria-label={note ? `${describe(track)}. ${note}` : describe(track)}
        accessibilityHint="Shows the sections of the song"
        accessibilityActions={onLater && [{ name: 'later', label: 'Later' }]}
        onAccessibilityAction={onLater}
        onPress={onOpen}
      >
        <View style={styles.top}>
          <View style={styles.names}>
            <TrackTitle title={track.title} width={inner - NUMBERS} height={44} largest={28} />
            <Text
              color="consoleMuted"
              numberOfLines={1}
              maxFontSizeMultiplier={1.2}
              style={styles.artist}
            >
              {track.artist}
            </Text>
          </View>
          <View style={styles.numbers}>
            <Text kind="data" maxFontSizeMultiplier={1.2} style={styles.number}>
              {track.bpm !== null && Math.round(track.bpm)}
            </Text>
            <Text kind="data" maxFontSizeMultiplier={1.2} style={styles.number}>
              {track.key_camelot}
            </Text>
          </View>
        </View>
        <View style={styles.sound}>
          {note ? (
            <Text kind="small" color="consoleMuted" maxFontSizeMultiplier={1.2}>
              {note}
            </Text>
          ) : (
            media.analysis && (
              <Waveform
                analysis={media.analysis}
                position={player?.position}
                width={inner - PLAY - space[3]}
                height={40}
              />
            )
          )}
        </View>
      </Pressable>
      {/* Next to the pressable and not in it, or a screen reader would not find it. */}
      {player && !note && (
        <View style={styles.play}>
          <PlayButton player={player} />
        </View>
      )}
    </View>
  );
}

export const FLIGHT_MS = 300;

export type Flight = { x: number; y: number; scale: number }; // from the card to the tile

/** A copy of the card that shrinks into the tile of a crate. Only for the eye. */
export function FlyingCard({ track, width, to }: { track: Track; width: number; to: Flight }) {
  const progress = useSharedValue(0);
  useEffect(() => {
    const easing = Easing.bezier(0.2, 0, 0, 1);
    progress.set(withTiming(1, { duration: FLIGHT_MS, easing }));
  }, [progress]);
  const flying = useAnimatedStyle(() => ({
    opacity: interpolate(progress.get(), [0, 0.95, 1], [1, 1, 0]),
    transform: [
      { translateX: to.x * progress.get() },
      { translateY: to.y * progress.get() },
      { scale: 1 + (to.scale - 1) * progress.get() },
    ],
  }));
  return (
    <Animated.View
      pointerEvents="none"
      aria-hidden
      importantForAccessibility="no-hide-descendants"
      style={[styles.flying, flying]}
    >
      <SongCard track={track} width={width} />
    </Animated.View>
  );
}

const styles = StyleSheet.create({
  card: {
    backgroundColor: colors.console,
    borderWidth: 1,
    borderColor: colors.consoleEdge,
    borderRadius: radius.xxl,
    boxShadow: shadow.raised,
  },
  top: { flexDirection: 'row', paddingTop: PADDING, paddingHorizontal: PADDING },
  names: { flex: 1, height: NAMES },
  artist: { marginTop: 6 },
  numbers: { width: NUMBERS, alignItems: 'flex-end' },
  number: { color: colors.white, fontSize: 18, lineHeight: 23 },
  // The place of the play button is empty here.
  sound: {
    height: PLAY,
    justifyContent: 'center',
    marginTop: space[2],
    marginBottom: space[4],
    marginHorizontal: PADDING,
    paddingLeft: PLAY + space[3],
  },
  play: { position: 'absolute', left: PADDING, bottom: space[4] },
  flying: { position: 'absolute', left: 0, right: 0, top: 0 },
});
