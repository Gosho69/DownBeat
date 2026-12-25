import type { Track } from '@downbeat/shared';
import { useFocusEffect, useIsFocused } from 'expo-router';
import { useCallback, useEffect, useState } from 'react';
import { AccessibilityInfo, StyleSheet, useWindowDimensions, View } from 'react-native';
import { Button } from '@/components/button';
import { Counter } from '@/components/counter';
import { Message } from '@/components/message';
import { OfflineBanner } from '@/components/offline-banner';
import { Screen } from '@/components/screen';
import { EXIT_MS, SwipeCard, type Side } from '@/components/swipe-card';
import { ToastArea } from '@/components/toast';
import { TrackSheet } from '@/components/track-sheet';
import { topOf } from '@/lib/actions';
import { describe } from '@/lib/format';
import { useKeepReady } from '@/lib/keep-ready';
import { useMedia } from '@/lib/media';
import { usePlayer } from '@/lib/player';
import { act, askForDeck, getLibrary, sync, useLibrary } from '@/lib/sync';
import { useTapPause } from '@/lib/tap-pause';
import { colors, radius, space } from '@/lib/theme';

const AHEAD = 10; // songs that are ready to play

type Decision = { track: Track; liked: boolean };

export default function Discover() {
  const { state, offline } = useLibrary();
  const deck = state.deck ?? [];
  const place = topOf(deck);
  const top = deck[place]?.track;
  const next = deck.slice(place + 1).find((card) => !card.decided)?.track;

  const [last, setLast] = useState<Decision | null>(null); // can be undone
  const [leaving, setLeaving] = useState<Decision | null>(null); // still flying off the screen
  const [back, setBack] = useState<Decision | null>(null); // came back with Undo
  const [openId, setOpenId] = useState<number | null>(null); // the song whose sheet is open
  if (openId !== null && openId !== top?.id) setOpenId(null);
  const [height, setHeight] = useState(450);
  const { width: screenWidth, height: screenHeight } = useWindowDimensions();
  const small = screenHeight < 700;
  const width = screenWidth - 2 * 20;

  const focused = useIsFocused();
  const player = usePlayer(useMedia(top?.id ?? 0).preview, focused);

  // The cards from the top, and the one before, which can come back.
  const ready = [...deck.slice(place, place + AHEAD), ...deck.slice(Math.max(0, place - 1), place)];
  useKeepReady(
    'Discover',
    ready.map((card) => card.track.id),
  );

  /** Decide about the card that the user sees. False if that is not the card on top any more. */
  function decide(track: Track, liked: boolean): boolean {
    const { deck: now } = getLibrary().state;
    if (now?.[topOf(now)]?.track.id !== track.id) return false;
    // Saved first, everything below is only for the eye.
    if (!act({ type: liked ? 'keep' : 'skip', track })) return false;
    setLeaving({ track, liked });
    setLast({ track, liked });
    setBack(null);
    AccessibilityInfo.announceForAccessibility(
      `${liked ? 'Kept' : 'Skipped'}. ${next ? `Next: ${describe(next)}` : 'That was the last song'}`,
    );
    return true;
  }

  const tooSoon = useTapPause();
  function tap(liked: boolean) {
    if (!tooSoon() && top) decide(top, liked);
  }

  function undo() {
    if (!last) return;
    if (!act({ type: 'undoSwipe', trackId: last.track.id })) return;
    setLeaving(null);
    setBack(last);
    setLast(null);
    AccessibilityInfo.announceForAccessibility(`Undone. ${describe(last.track)}`);
  }

  // Undo is only for a moment. On another tab the song may already be put into a crate.
  useFocusEffect(useCallback(() => () => setLast(null), []));

  useEffect(() => {
    if (!leaving) return;
    const timer = setTimeout(() => setLeaving(null), EXIT_MS);
    return () => clearTimeout(timer);
  }, [leaving]);

  // Every card keeps its key from "next" to "top" to "leaving", so it is never drawn from nothing.
  const cards = [
    next && { track: next },
    top && { track: top, player },
    leaving && { track: leaving.track, leaving: sideOf(leaving) },
  ].filter((card) => !!card);
  // The deck can be a new one by now. Then the last card is not in it and can't come back.
  const canUndo = last && deck.some((card) => card.decided && card.track.id === last.track.id);

  return (
    <Screen title="Discover" action={top && <Counter place={place + 1} of={deck.length} />}>
      <OfflineBanner />
      <View style={styles.stack} onLayout={(event) => setHeight(event.nativeEvent.layout.height)}>
        {place + 2 < deck.length && <View style={[styles.below, styles.third]} />}
        {place + 1 < deck.length && <View style={[styles.below, styles.second]} />}
        {!top && <NoCards />}
        {cards.map((card) => (
          <SwipeCard
            key={card.track.id}
            {...card}
            width={width}
            height={height}
            comingFrom={back?.track.id === card.track.id ? sideOf(back) : undefined}
            offline={offline}
            onOpen={() => setOpenId(card.track.id)}
            onDecide={(liked) => decide(card.track, liked)}
          />
        ))}
      </View>
      {top && (
        <View style={[styles.buttons, small && { paddingTop: 20 }]}>
          <Button large title="Skip" onPress={() => tap(false)} />
          <Button large kind="primary" title="Keep" onPress={() => tap(true)} />
        </View>
      )}
      <ToastArea
        toast={
          canUndo ? { text: `${last.liked ? 'Kept' : 'Skipped'} ${last.track.title}`, undo } : null
        }
      />
      {top && openId === top.id && (
        <TrackSheet
          track={top}
          player={player}
          width={screenWidth}
          onClose={() => setOpenId(null)}
        />
      )}
    </Screen>
  );
}

const sideOf = (decision: Decision): Side => (decision.liked ? 'right' : 'left');

function NoCards() {
  const { state, offline, wantsDeck } = useLibrary();
  const { deck, inbox } = state;
  if (wantsDeck && offline) {
    return (
      <Message
        title="No connection"
        text="New songs need the server. Once they are here, you can swipe without a connection."
        button={{ title: 'Try again', onPress: sync }}
      />
    );
  }
  if (wantsDeck || !deck) return <Message title="Loading songs" />;
  if (deck.length === 0) {
    return (
      <Message
        title="No new songs"
        text="The library has nothing that you haven’t swiped yet."
        button={{ title: 'Look again', onPress: askForDeck }}
      />
    );
  }
  return (
    <Message
      title="That was the last one"
      text={inbox.length > 0 ? 'The songs that you kept are waiting in Organise.' : undefined}
      button={{ title: 'Get more songs', onPress: askForDeck }}
    />
  );
}

const styles = StyleSheet.create({
  stack: { flex: 1, marginHorizontal: 20 },
  below: { position: 'absolute', borderRadius: radius.xxl },
  second: { left: 8, right: 8, top: 8, bottom: -6, backgroundColor: colors.stack },
  third: { left: 16, right: 16, top: 16, bottom: -12, backgroundColor: colors.stackBack },
  buttons: { flexDirection: 'row', gap: space[3], paddingTop: space[6], paddingHorizontal: 20 },
});
