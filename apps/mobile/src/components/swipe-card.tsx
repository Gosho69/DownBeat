import type { Track } from '@downbeat/shared';
import { useEffect } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';
import { GestureDetector, usePanGesture } from 'react-native-gesture-handler';
import Animated, {
  interpolate,
  ReduceMotion,
  useAnimatedStyle,
  useReducedMotion,
  useSharedValue,
  withTiming,
} from 'react-native-reanimated';
import { scheduleOnRN } from 'react-native-worklets';
import { describe, previewNote } from '@/lib/format';
import { useMedia } from '@/lib/media';
import type { Player } from '@/lib/player';
import { colors, radius, shadow, space } from '@/lib/theme';
import { PlayButton } from './play-button';
import { Readout } from './readout';
import { Text } from './text';
import { TrackTitle } from './track-title';
import { Waveform } from './waveform';

export const EXIT_MS = 250;

const TILT = 12; // degrees at the edge of the screen
const FAR_ENOUGH = 0.3; // of the width of the card
const FAST_ENOUGH = 800; // points per second
const FLICK = 40; // points that a fast swipe needs, or flicking the card back could go past the middle

const WAVEFORM = 44;

export type Side = 'left' | 'right';

type Props = {
  track: Track;
  width: number;
  height: number;
  player?: Player; // only the card on top has it
  leaving?: Side; // decided, on its way out
  comingFrom?: Side; // back after an undo
  offline: boolean;
  onOpen: () => void;
  onDecide: (liked: boolean) => boolean; // false if it didn't count
};

export function SwipeCard({
  track,
  width,
  height,
  player,
  leaving,
  comingFrom,
  offline,
  onOpen,
  onDecide,
}: Props) {
  const media = useMedia(track.id);
  const { analysis, preview } = media;
  const calm = useReducedMotion(); // then the card fades instead of flying and tilting
  const outside = (side: Side) => (side === 'left' ? -1.5 : 1.5) * width;
  const x = useSharedValue(comingFrom && !calm ? outside(comingFrom) : 0);
  const opacity = useSharedValue(comingFrom && calm ? 0 : 1);
  const onTop = player !== undefined;

  const target = leaving ? outside(leaving) : 0;
  useEffect(() => {
    // Reanimated would skip the fade too, because it knows about reduced motion.
    const fade = { duration: 150, reduceMotion: ReduceMotion.Never };
    if (calm) opacity.set(withTiming(target === 0 ? 1 : 0, fade));
    else x.set(withTiming(target, { duration: EXIT_MS }));
  }, [calm, target, opacity, x]);

  function swiped(liked: boolean) {
    if (!onDecide(liked)) x.set(withTiming(0));
  }

  const pan = usePanGesture({
    enabled: onTop,
    activeOffsetX: [-12, 12],
    failOffsetY: [-20, 20],
    onUpdate: (event) => {
      x.set(event.translationX);
    },
    onDeactivate: ({ canceled, translationX, velocityX }) => {
      const distance = Math.abs(translationX);
      const far = distance > FAR_ENOUGH * width;
      const outwards = velocityX * translationX > 0;
      const fast = outwards && Math.abs(velocityX) > FAST_ENOUGH && distance > FLICK;
      if (!canceled && (far || fast)) scheduleOnRN(swiped, translationX > 0);
      else x.set(withTiming(0));
    },
  });

  const moving = useAnimatedStyle(() => {
    const tilt = calm ? 0 : interpolate(x.get(), [-width, 0, width], [-TILT, 0, TILT]);
    return {
      opacity: opacity.get(),
      transform: [{ translateX: x.get() }, { rotate: `${tilt}deg` }],
    };
  });

  const note = previewNote(media, player?.broken ?? false, offline);
  const small = height < 380; // the phone has less room, so everything moves together
  // What is left for the title: without the artist, the readouts, the play button and the waveform.
  const titleHeight = height - (small ? 230 : 280);
  return (
    <GestureDetector gesture={pan}>
      <Animated.View
        style={[StyleSheet.absoluteFill, styles.card, moving]}
        pointerEvents={onTop ? 'auto' : 'none'}
        aria-hidden={!onTop}
        importantForAccessibility={onTop ? 'auto' : 'no-hide-descendants'}
      >
        <Pressable
          role="button"
          aria-label={note ? `${describe(track)}. ${note}` : describe(track)}
          accessibilityHint="Shows the sections of the song"
          accessibilityActions={[
            { name: 'keep', label: 'Keep' },
            { name: 'skip', label: 'Skip' },
          ]}
          onAccessibilityAction={({ nativeEvent: { actionName } }) => {
            if (actionName === 'keep' || actionName === 'skip') onDecide(actionName === 'keep');
          }}
          onPress={() => {
            if (x.get() === 0) onOpen(); // not when it was a short swipe
          }}
          style={[styles.content, small && { paddingTop: 18 }]}
        >
          <View style={styles.title}>
            <TrackTitle title={track.title} width={width - 2 * space[5] - 2} height={titleHeight} />
          </View>
          <Text
            numberOfLines={1}
            color="consoleMuted"
            maxFontSizeMultiplier={1.2}
            style={[styles.artist, small && { marginTop: space[2] }]}
          >
            {track.artist}
          </Text>
          <View style={[styles.readouts, small && { marginTop: 14 }]}>
            {track.bpm !== null && <Readout value={String(Math.round(track.bpm))} unit="BPM" />}
            {track.key_camelot && <Readout value={track.key_camelot} unit="Key" />}
          </View>
          <View style={styles.bottom}>
            {note !== '' && (
              <Text
                kind="small"
                color="consoleMuted"
                maxFontSizeMultiplier={1.2}
                style={styles.note}
              >
                {note}
              </Text>
            )}
            <View style={[styles.waveform, small && styles.lowWaveform]}>
              {analysis && (
                <Waveform
                  analysis={analysis}
                  position={player?.position}
                  width={width - 2}
                  height={WAVEFORM}
                />
              )}
            </View>
          </View>
        </Pressable>
        {/* Next to the pressable and not in it, or a screen reader would not find it. */}
        {player && preview && !player.broken && (
          <View style={[styles.play, small && styles.lowPlay]}>
            <PlayButton player={player} />
          </View>
        )}
      </Animated.View>
    </GestureDetector>
  );
}

const styles = StyleSheet.create({
  card: {
    backgroundColor: colors.console,
    borderWidth: 1,
    borderColor: colors.consoleEdge,
    borderRadius: radius.xxl,
    boxShadow: shadow.raised,
    overflow: 'hidden',
  },
  content: { flex: 1, paddingTop: 28 },
  title: { paddingHorizontal: space[5] },
  artist: { fontSize: 17, lineHeight: 22, marginTop: space[3], paddingHorizontal: space[5] },
  readouts: {
    flexDirection: 'row',
    gap: space[2],
    marginTop: space[5],
    paddingHorizontal: space[5],
  },
  bottom: { marginTop: 'auto' },
  note: { paddingHorizontal: space[5], marginBottom: space[2] },
  waveform: { height: WAVEFORM, marginTop: 18, marginBottom: 26 },
  lowWaveform: { marginTop: 0, marginBottom: space[3] },
  play: { position: 'absolute', right: space[5], bottom: WAVEFORM + 26 + 14 },
  lowPlay: { right: space[3], bottom: WAVEFORM + space[3] + 6 },
});
