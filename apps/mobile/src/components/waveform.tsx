import type { Analysis } from '@downbeat/shared';
import { StyleSheet, View } from 'react-native';
import Animated, { useAnimatedStyle, type SharedValue } from 'react-native-reanimated';
import Svg, { Path } from 'react-native-svg';
import { colors } from '@/lib/theme';
import { bandsFromBars, barsPath } from '@/lib/waveform';

const STEP = 5; // from one bar to the next
const BAR = 3.6;

// Drawn in this order, each one in front of the last, with different heights as in the web app.
const LAYERS = [
  { band: 'low', color: colors.mainDeep, height: 1 },
  { band: 'mid', color: colors.main, height: 0.66 },
  { band: 'high', color: colors.accent, height: 0.4 },
] as const;

type Props = {
  analysis: Analysis;
  position?: SharedValue<number>; // in the preview, in seconds; a card that waits has none
  width: number;
  height: number;
};

/**
 * The whole song. What lies before the playhead is dark.
 *
 * The bars are drawn twice, dark and bright. The bright ones are in a window whose left edge is the
 * playhead. Only the window moves, so the bars are never drawn again while the sound plays.
 */
export function Waveform({ analysis, position, width, height }: Props) {
  const { preview_start_s: start, duration_s: duration } = analysis;
  const pixelsPerSecond = width / duration;
  const window = useAnimatedStyle(() => ({
    transform: [{ translateX: (start + (position?.get() ?? 0)) * pixelsPerSecond }],
  }));
  // Moves the other way, so the bars stay where they are.
  const bright = useAnimatedStyle(() => ({
    transform: [{ translateX: -(start + (position?.get() ?? 0)) * pixelsPerSecond }],
  }));

  const bands = bandsFromBars(analysis, Math.ceil(width / STEP));
  const bars = (
    <Svg width={width} height={height}>
      {LAYERS.map((layer) => (
        <Path
          key={layer.band}
          fill={layer.color}
          d={barsPath(bands[layer.band], { step: STEP, bar: BAR, height, size: layer.height })}
        />
      ))}
    </Svg>
  );
  return (
    <View aria-hidden style={[styles.waveform, { width, height }]}>
      <View style={styles.played}>{bars}</View>
      <Animated.View style={[StyleSheet.absoluteFill, styles.waveform, window]}>
        <Animated.View style={bright}>{bars}</Animated.View>
      </Animated.View>
    </View>
  );
}

const styles = StyleSheet.create({
  waveform: { overflow: 'hidden' },
  played: { opacity: 0.35 },
});
