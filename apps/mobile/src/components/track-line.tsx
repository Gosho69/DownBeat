import type { Track } from '@downbeat/shared';
import { StyleSheet, View } from 'react-native';
import { space } from '@/lib/theme';
import { Text } from './text';

/** A song in a list: title and artist, BPM and key. A note takes the place of the artist. */
export function TrackLine({ track, note }: { track: Track; note?: string }) {
  return (
    <View style={styles.line}>
      <View style={styles.texts}>
        <Text kind="title" numberOfLines={1}>
          {track.title}
        </Text>
        <Text kind="small" color="muted" numberOfLines={1}>
          {note || track.artist}
        </Text>
      </View>
      <View style={styles.numbers}>
        <Text kind="dataSmall">{track.bpm !== null && Math.round(track.bpm)}</Text>
        <Text kind="dataSmall" color="muted">
          {track.key_camelot}
        </Text>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  line: { flex: 1, flexDirection: 'row', alignItems: 'center', gap: space[3] },
  texts: { flex: 1, gap: 2 },
  numbers: { minWidth: 28, alignItems: 'flex-end', gap: 2 },
});
