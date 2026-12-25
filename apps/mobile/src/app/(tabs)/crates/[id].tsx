import type { Track } from '@downbeat/shared';
import { useFocusEffect, useIsFocused, useLocalSearchParams, useRouter } from 'expo-router';
import { memo, useCallback, useState } from 'react';
import { AccessibilityInfo, Pressable, StyleSheet, useWindowDimensions, View } from 'react-native';
import { BackToCrates } from '@/components/back-link';
import { Button } from '@/components/button';
import { CardList } from '@/components/card-list';
import { CloseIcon } from '@/components/icons';
import { Message } from '@/components/message';
import { NameForm } from '@/components/name-form';
import { OfflineBanner } from '@/components/offline-banner';
import { PlayButton } from '@/components/play-button';
import { Screen } from '@/components/screen';
import { Sheet } from '@/components/sheet';
import { Text } from '@/components/text';
import { ToastArea, type ToastContent } from '@/components/toast';
import { TrackLine } from '@/components/track-line';
import { TrackSheet } from '@/components/track-sheet';
import type { Crate } from '@/lib/actions';
import { deleteCrate, putBack } from '@/lib/crates';
import { countTracks, describe, previewNote } from '@/lib/format';
import { useKeepReady } from '@/lib/keep-ready';
import { useMedia } from '@/lib/media';
import { usePlayer } from '@/lib/player';
import { act, getLibrary, useLibrary } from '@/lib/sync';
import { colors, space } from '@/lib/theme';

const STEP = 10; // rows, so that not every row that scrolls by starts new downloads

export default function CratePage() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const router = useRouter();
  const { width } = useWindowDimensions();
  const { state, offline } = useLibrary();
  const [deleted, setDeleted] = useState<Crate | null>(null); // while this page slides away
  const crate = deleted ?? state.crates.find((other) => other.id === id);
  const tracks = crate?.tracks ?? [];

  const [chosen, setChosen] = useState<{ id: number; play: boolean } | null>(null);
  const [open, setOpen] = useState(false); // the sheet of the chosen song
  const [renaming, setRenaming] = useState(false);
  const [toast, setToast] = useState<ToastContent | null>(null);
  const [first, setFirst] = useState(0); // the row at the top, in steps

  const track = tracks.find((other) => other.id === chosen?.id);
  const media = useMedia(track?.id ?? 0);
  const player = usePlayer(media.preview, useIsFocused(), chosen?.play);
  const note = track && previewNote(media, player.broken, offline);

  // Not all of a big crate, which could be 240 MB: the chosen song, the rows around and the next.
  const near = [...tracks.slice(first, first + 2 * STEP), ...tracks.slice(first - STEP, first)];
  useKeepReady(
    'Crate',
    (track ? [track, ...near] : near).map((other) => other.id),
  );

  // Undo is only for a moment. On another tab the crate may change.
  useFocusEffect(useCallback(() => () => setToast(null), []));

  const onViewableItemsChanged = useCallback(
    ({ viewableItems: [top] }: { viewableItems: { index?: number | null }[] }) =>
      setFirst(Math.floor((top?.index ?? 0) / STEP) * STEP),
    [],
  );

  if (!crate) {
    return (
      <Screen title="Crate" back={<BackToCrates />}>
        <OfflineBanner />
        {state.deck && <Message title="This crate is gone" text="It was deleted." />}
      </Screen>
    );
  }

  function play(other: Track) {
    if (other.id === track?.id) player.toggle();
    else setChosen({ id: other.id, play: true });
  }

  function show(other: Track) {
    if (other.id !== track?.id) setChosen({ id: other.id, play: false });
    setOpen(true);
  }

  function remove(removed: Track) {
    const place = tracks.findIndex((other) => other.id === removed.id);
    if (place === -1) return;
    act({ type: 'removeFromCrate', crateId: id, trackId: removed.id });
    setToast({
      text: `Removed ${removed.title}`,
      undo: () => {
        // Other songs may have come or gone meanwhile.
        const now = getLibrary().state.crates.find((other) => other.id === id);
        if (now) act(...putBack(now, removed, place));
        setToast(null);
      },
    });
    AccessibilityInfo.announceForAccessibility(`Removed ${removed.title}`);
  }

  function rename(name: string) {
    act({ type: 'saveCrate', crateId: id, name });
    setRenaming(false);
  }

  function deleteIt(crate: Crate) {
    setDeleted(crate);
    deleteCrate(crate);
    router.dismissTo('/crates');
    AccessibilityInfo.announceForAccessibility(`Deleted ${crate.name}`);
  }

  return (
    <Screen title={crate.name} back={<BackToCrates />}>
      <View style={styles.actions}>
        <Text kind="data" color="muted" style={styles.count}>
          {countTracks(tracks.length)}
        </Text>
        <Button title="Rename" onPress={() => setRenaming(true)} />
        <Button kind="danger" title="Delete" onPress={() => deleteIt(crate)} />
      </View>
      <OfflineBanner />
      {tracks.length === 0 ? (
        <Message title="Nothing in here yet" text="Put songs into this crate in Organise." />
      ) : (
        <CardList
          data={tracks}
          keyExtractor={(other) => String(other.id)}
          onViewableItemsChanged={onViewableItemsChanged}
          renderItem={({ item }) => (
            <TrackRow
              track={item}
              playing={item.id === track?.id && player.playing}
              note={item.id === track?.id ? note : undefined}
              onPlay={play}
              onOpen={show}
              onRemove={remove}
            />
          )}
        />
      )}
      <ToastArea toast={toast} />
      {renaming && (
        <Sheet title="Rename crate" onClose={() => setRenaming(false)}>
          <NameForm name={crate.name} button="Save name" onSave={rename} />
        </Sheet>
      )}
      {open && track && (
        <TrackSheet track={track} player={player} width={width} onClose={() => setOpen(false)} />
      )}
    </Screen>
  );
}

type RowProps = {
  track: Track;
  playing: boolean;
  note?: string;
  onPlay: (track: Track) => void;
  onOpen: (track: Track) => void;
  onRemove: (track: Track) => void;
};

const TrackRow = memo(function TrackRow(props: RowProps) {
  const { track, playing, note, onPlay, onOpen, onRemove } = props;
  return (
    <View style={styles.row}>
      <PlayButton player={{ playing, toggle: () => onPlay(track) }} title={track.title} />
      <Pressable
        role="button"
        aria-label={note ? `${describe(track)}. ${note}` : describe(track)}
        accessibilityHint="Shows the sections of the song"
        accessibilityActions={[
          { name: 'play', label: playing ? 'Pause' : 'Play' },
          { name: 'remove', label: 'Remove from the crate' },
        ]}
        onAccessibilityAction={({ nativeEvent: { actionName } }) => {
          if (actionName === 'play') onPlay(track);
          if (actionName === 'remove') onRemove(track);
        }}
        onPress={() => onOpen(track)}
        style={({ pressed }) => [styles.track, pressed && styles.pressed]}
      >
        <TrackLine track={track} note={note} />
      </Pressable>
      <Pressable
        role="button"
        aria-label={`Remove ${track.title}`}
        onPress={() => onRemove(track)}
        style={({ pressed }) => [styles.remove, pressed && styles.pressed]}
      >
        <CloseIcon color={colors.muted} />
      </Pressable>
    </View>
  );
});

const styles = StyleSheet.create({
  actions: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space[1],
    paddingLeft: space[5],
    paddingRight: 20,
    paddingBottom: space[4],
  },
  count: { flex: 1 },
  row: { minHeight: 68, flexDirection: 'row', alignItems: 'center', paddingLeft: space[3] },
  track: { flex: 1, alignSelf: 'stretch', justifyContent: 'center', paddingLeft: space[3] },
  remove: { width: 48, alignSelf: 'stretch', alignItems: 'center', justifyContent: 'center' },
  pressed: { backgroundColor: colors.raised },
});
