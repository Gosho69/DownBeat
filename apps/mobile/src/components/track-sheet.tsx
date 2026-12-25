import type { Track } from '@downbeat/shared';
import { Linking, Modal, Pressable, ScrollView, StyleSheet, View } from 'react-native';
import { useReducedMotion } from 'react-native-reanimated';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { formatTime, licenceName, sectionName } from '@/lib/format';
import { useMedia } from '@/lib/media';
import type { Player } from '@/lib/player';
import { colors, radius, space } from '@/lib/theme';
import { Card } from './card';
import { CloseIcon } from './icons';
import { PlayButton } from './play-button';
import { Readout } from './readout';
import { Text } from './text';
import { TrackTitle } from './track-title';
import { Waveform } from './waveform';

const PREVIEW_S = 30; // see analysis/preview.py in the backend
const MIN_S = 2; // of a section in the preview. With less, a tap would play next to nothing.

type Props = {
  track: Track;
  player: Player;
  width: number; // of the screen
  onClose: () => void;
};

/** Everything about one song, above the screen that it was opened from. The preview plays on. */
export function TrackSheet({ track, player, width, onClose }: Props) {
  const { analysis, preview } = useMedia(track.id);
  const calm = useReducedMotion();
  const insets = useSafeAreaInsets();
  const inner = width - 2 * 20 - 2; // inside the console and its edge
  return (
    <Modal animationType={calm ? 'fade' : 'slide'} onRequestClose={onClose}>
      <ScrollView
        style={styles.sheet}
        contentContainerStyle={{ paddingTop: insets.top, paddingBottom: insets.bottom + space[5] }}
      >
        <Pressable role="button" aria-label="Close" onPress={onClose} style={styles.close}>
          <CloseIcon color={colors.muted} size={24} />
        </Pressable>
        <View style={styles.console}>
          <View style={styles.head}>
            <TrackTitle title={track.title} width={inner - 2 * 20} height={200} />
            <Text color="consoleMuted" style={styles.artist}>
              {track.artist}
            </Text>
          </View>
          {analysis && (
            <Waveform analysis={analysis} position={player.position} width={inner} height={64} />
          )}
          <View style={styles.readouts}>
            {track.bpm !== null && <Readout value={track.bpm.toFixed(1)} unit="BPM" />}
            {track.key_camelot && <Readout value={track.key_camelot} unit="Key" />}
            {preview && !player.broken && (
              <View style={styles.play}>
                <PlayButton player={player} />
              </View>
            )}
          </View>
        </View>
        {analysis && (
          <View style={styles.block}>
            <Text kind="title" role="heading">
              Sections
            </Text>
            <Card>
              {analysis.sections.map((section, i) => (
                <SectionRow
                  key={section.start_s}
                  name={sectionName(section.label)}
                  start={section.start_s}
                  inPreview={preview ? section.start_s - analysis.preview_start_s : null}
                  last={i === analysis.sections.length - 1}
                  onJump={player.jump}
                />
              ))}
            </Card>
          </View>
        )}
        <View style={styles.block}>
          <Card>
            {track.duration_s !== null && (
              <Fact name="Length" value={formatTime(track.duration_s)} last={!track.license} />
            )}
            {track.license && <Licence url={track.license} />}
          </Card>
        </View>
      </ScrollView>
    </Modal>
  );
}

type SectionProps = {
  name: string;
  start: number;
  inPreview: number | null; // seconds after the beginning of the preview
  last: boolean;
  onJump: (seconds: number) => void;
};

/** Only the parts that the preview has can be played. The others just show where they are. */
function SectionRow({ name, start, inPreview, last, onJump }: SectionProps) {
  const row = [styles.row, !last && styles.line];
  const texts = (
    <>
      <Text kind="data" style={styles.time}>
        {formatTime(start)}
      </Text>
      <Text kind="title" style={styles.grow}>
        {name}
      </Text>
    </>
  );
  if (inPreview === null || inPreview < 0 || inPreview > PREVIEW_S - MIN_S)
    return <View style={row}>{texts}</View>;
  return (
    <Pressable
      role="button"
      onPress={() => onJump(inPreview)}
      style={({ pressed }) => [row, pressed && styles.pressed]}
    >
      {texts}
      <Text kind="small" color="mainStrong">
        In the preview
      </Text>
    </Pressable>
  );
}

function Fact({ name, value, last }: { name: string; value: string; last: boolean }) {
  return (
    <View style={[styles.row, !last && styles.line]}>
      <Text style={styles.grow}>{name}</Text>
      <Text kind="data">{value}</Text>
    </View>
  );
}

/** Creative Commons asks for the name of the artist, which is above, and a link to the licence. */
function Licence({ url }: { url: string }) {
  return (
    <Pressable role="link" onPress={() => Linking.openURL(url)} style={styles.row}>
      <Text style={styles.grow}>Licence</Text>
      <Text kind="action" color="mainStrong">
        {licenceName(url)}
      </Text>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  sheet: { flex: 1, backgroundColor: colors.canvas },
  close: {
    width: 48,
    height: 48,
    alignSelf: 'flex-end',
    alignItems: 'center',
    justifyContent: 'center',
    marginRight: space[3],
  },
  console: {
    marginHorizontal: 20,
    paddingVertical: 20,
    gap: 20,
    backgroundColor: colors.console,
    borderWidth: 1,
    borderColor: colors.consoleEdge,
    borderRadius: radius.xxl,
    overflow: 'hidden',
  },
  head: { gap: space[2], paddingHorizontal: 20 },
  artist: { fontSize: 17, lineHeight: 22 },
  readouts: { flexDirection: 'row', flexWrap: 'wrap', gap: space[2], paddingHorizontal: 20 },
  play: { marginLeft: 'auto' },
  block: { gap: space[3], marginTop: space[5], marginHorizontal: 20 },
  row: { minHeight: 52, flexDirection: 'row', alignItems: 'center', paddingHorizontal: space[4] },
  line: { borderBottomWidth: 1, borderBottomColor: colors.rule },
  pressed: { backgroundColor: colors.raised },
  time: { width: 64 },
  grow: { flex: 1 },
});
