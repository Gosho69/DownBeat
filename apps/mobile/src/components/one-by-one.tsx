import type { Track } from '@downbeat/shared';
import { uuid } from 'expo';
import { useIsFocused, useRouter } from 'expo-router';
import { useEffect, useRef, useState } from 'react';
import {
  AccessibilityInfo,
  Pressable,
  ScrollView,
  StyleSheet,
  useWindowDimensions,
  View,
  type ScrollViewInstance,
  type ViewInstance,
} from 'react-native';
import { useReducedMotion } from 'react-native-reanimated';
import type { Action, Crate } from '@/lib/actions';
import { newCrateProblem, roomProblem } from '@/lib/crates';
import { describe } from '@/lib/format';
import { useKeepReady } from '@/lib/keep-ready';
import { useMedia } from '@/lib/media';
import { usePlayer } from '@/lib/player';
import { suggestCrate } from '@/lib/suggest';
import { act, getLibrary, useLibrary } from '@/lib/sync';
import { useTapPause } from '@/lib/tap-pause';
import { space } from '@/lib/theme';
import { CrateTile, NewCrateTile } from './crate-tile';
import { Message } from './message';
import { NameForm } from './name-form';
import { Sheet } from './sheet';
import { FLIGHT_MS, CARD_HEIGHT, FlyingCard, SongCard, type Flight } from './song-card';
import { Text } from './text';
import type { ToastContent } from './toast';
import { TrackSheet } from './track-sheet';

const AHEAD = 30; // songs whose previews are on the phone
const MARGIN = 20;

type Props = {
  later: number[]; // ids of the songs that wait at the end
  onLater: (later: number[]) => void;
  onToast: (toast: ToastContent | null) => void;
};

/** The songs that wait, one at a time, with the crates below. A tap on a crate files the song. */
export function OneByOne({ later, onLater, onToast }: Props) {
  const { inbox, crates } = useLibrary().state;
  const waiting = inbox.filter(({ id }) => !later.includes(id));
  // The song stays the same until the user does something, also when a sync brings another order.
  const [currentId, setCurrentId] = useState<number | null>(null);
  const track = inbox.find(({ id }) => id === currentId) ?? waiting[0] ?? inbox[0];
  if (track && track.id !== currentId) setCurrentId(track.id);

  const [filedId, setFiledId] = useState<number | null>(null); // the last one, for Undo
  const [flying, setFlying] = useState<{
    track: Track;
    crateId: string;
    suggestedId?: string;
    to: Flight;
  } | null>(null);
  // Each sheet belongs to one song, which a sync can take away while the sheet is open.
  const [openId, setOpenId] = useState<number | null>(null);
  if (openId !== null && openId !== track?.id) setOpenId(null);
  const [naming, setNaming] = useState<Track | null>(null);
  const { width: screenWidth } = useWindowDimensions();
  const width = screenWidth - 2 * MARGIN;
  const tileWidth = (width - space[3]) / 2;
  const calm = useReducedMotion();
  const card = useRef<ViewInstance>(null);
  const tiles = useRef<ScrollViewInstance>(null);
  const tooSoon = useTapPause();

  // Quiet until the user presses play. From then on the next songs play too, until pause.
  const [listening, setListening] = useState(false);
  const preview = usePlayer(useMedia(track?.id ?? 0).preview, useIsFocused(), listening);
  const player = {
    ...preview,
    toggle: () => {
      setListening(!preview.playing);
      preview.toggle();
    },
    jump: (seconds: number) => {
      setListening(true);
      preview.jump(seconds);
    },
  };

  const queue = [...(track ? [track] : []), ...waiting, ...inbox].map(({ id }) => id);
  const next = [...new Set(queue)].slice(0, AHEAD);
  useKeepReady('Organise', filedId === null ? next : [...next, filedId]);

  // While a card flies, the tiles stay where they were for that song.
  const shown = flying?.track ?? track;
  const withRoom = crates.filter((crate) => !roomProblem(crate, 1));
  const suggestedId = flying ? flying.suggestedId : track && suggestCrate(track, withRoom)?.id;
  const isSuggested = (crate: Crate) => crate.id === suggestedId;
  const sorted = [...crates.filter(isSuggested), ...crates.filter((crate) => !isSuggested(crate))];

  const shownId = shown?.id;
  useEffect(() => tiles.current?.scrollTo({ y: 0, animated: false }), [shownId]);

  useEffect(() => {
    if (!flying) return;
    const timer = setTimeout(() => setFlying(null), FLIGHT_MS);
    return () => clearTimeout(timer);
  }, [flying]);

  /** File the song that the user sees. False if it isn't there any more. */
  function file(track: Track, crate: Crate, first: Action[] = []): boolean {
    if (!getLibrary().state.inbox.some(({ id }) => id === track.id)) {
      onToast({ text: `${track.title} isn’t waiting any more` });
      return false;
    }
    if (!act(...first, { type: 'addToCrate', crateId: crate.id, track })) return false;
    setFiledId(track.id);
    onToast({
      text: `Filed in ${crate.name}`,
      undo: () => {
        if (!act({ type: 'removeFromCrate', crateId: crate.id, trackId: track.id })) return;
        setCurrentId(track.id);
        setFlying(null);
        onToast(null);
      },
    });
    const next = waiting.find(({ id }) => id !== track.id) ?? inbox.find((t) => t.id !== track.id);
    AccessibilityInfo.announceForAccessibility(
      `Filed in ${crate.name}. ${next ? `Next: ${describe(next)}` : 'That was the last song'}`,
    );
    return true;
  }

  function tapCrate(crate: Crate, tile: ViewInstance | null) {
    if (tooSoon() || !track) return;
    const problem = roomProblem(crate, 1);
    if (problem) return onToast({ text: problem });
    if (!file(track, crate) || calm || !tile || !card.current) return;
    const from = card.current.getBoundingClientRect();
    const to = tile.getBoundingClientRect();
    setFlying({
      track,
      crateId: crate.id,
      suggestedId,
      to: {
        x: to.x + to.width / 2 - (from.x + from.width / 2),
        y: to.y + to.height / 2 - (from.y + from.height / 2),
        scale: 0.3,
      },
    });
  }

  function create(name: string) {
    setNaming(null);
    if (!naming) return;
    const crate = { id: uuid.v4(), name, tracks: [] };
    file(naming, crate, [{ type: 'saveCrate', crateId: crate.id, name }]);
  }

  function putOff() {
    if (tooSoon() || !track) return;
    onLater([...later, track.id]);
    setCurrentId(null);
    onToast(null);
  }

  if (!shown) return <NothingToOrganise />;
  return (
    <View style={styles.page}>
      <View ref={card} style={styles.card}>
        {track && (
          <SongCard
            track={track}
            width={width}
            player={player}
            onOpen={() => setOpenId(track.id)}
            onLater={inbox.length > 1 ? putOff : undefined}
          />
        )}
        {flying && (
          <FlyingCard key={flying.track.id} track={flying.track} width={width} to={flying.to} />
        )}
      </View>
      <Text kind="action" color="muted" role="heading" style={styles.label}>
        {crates.length > 0 ? 'Choose a crate' : 'Make your first crate for it'}
      </Text>
      <ScrollView ref={tiles} style={styles.scroll} contentContainerStyle={styles.tiles}>
        {sorted.map((crate) => (
          <CrateTile
            key={crate.id}
            crate={crate}
            width={tileWidth}
            suggested={isSuggested(crate)}
            receiving={crate.id === flying?.crateId}
            onPress={(tile) => tapCrate(crate, tile)}
          />
        ))}
        <NewCrateTile width={tileWidth} onPress={() => track && setNaming(track)} />
      </ScrollView>
      {inbox.length > 1 && (
        <Pressable role="button" onPress={putOff} style={styles.later}>
          <Text kind="action" color="muted">
            Later
          </Text>
        </Pressable>
      )}
      {naming && (
        <Sheet title="New crate" onClose={() => setNaming(null)}>
          <NameForm
            button="Create and add the song"
            problem={newCrateProblem(crates)}
            onSave={create}
          />
        </Sheet>
      )}
      {track && openId === track.id && (
        <TrackSheet
          track={track}
          player={player}
          width={screenWidth}
          onClose={() => setOpenId(null)}
        />
      )}
    </View>
  );
}

export function NothingToOrganise() {
  const router = useRouter();
  return (
    <Message
      title="Nothing to organise"
      text="The songs that you keep in Discover wait here for a crate."
      button={{ title: 'Find songs', onPress: () => router.navigate('/') }}
    />
  );
}

const styles = StyleSheet.create({
  page: { flexShrink: 1 },
  // Above the crates, for the flight. The height keeps them in place when the last song is gone.
  card: { zIndex: 1, minHeight: CARD_HEIGHT, marginHorizontal: MARGIN },
  label: { paddingTop: space[5], paddingHorizontal: space[5] },
  scroll: { flexGrow: 0 },
  // The space at the top is for the tag, which sticks out of its tile.
  tiles: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    gap: space[3],
    paddingTop: 14,
    paddingBottom: space[2],
    paddingHorizontal: MARGIN,
  },
  later: {
    minHeight: 44,
    alignSelf: 'center',
    justifyContent: 'center',
    marginTop: space[2],
    paddingHorizontal: space[5],
  },
});
