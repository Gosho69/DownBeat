import { Pressable, StyleSheet } from 'react-native';
import type { Player } from '@/lib/player';
import { colors, radius } from '@/lib/theme';
import { PauseIcon, PlayIcon } from './icons';

type Props = {
  player: Pick<Player, 'playing' | 'toggle'>;
  title?: string; // where there is more than one song to play
};

export function PlayButton({ player, title = '' }: Props) {
  const Icon = player.playing ? PauseIcon : PlayIcon;
  return (
    <Pressable
      role="button"
      aria-label={`${player.playing ? 'Pause' : 'Play'} ${title}`.trim()}
      onPress={player.toggle}
      style={({ pressed }) => [styles.button, pressed && styles.pressed]}
    >
      <Icon color={colors.mainStrong} size={22} />
    </Pressable>
  );
}

const styles = StyleSheet.create({
  button: {
    width: 48,
    height: 48,
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: colors.console2,
    borderWidth: 1,
    borderColor: colors.controlEdge,
    borderRadius: radius.md + 2,
  },
  pressed: { backgroundColor: colors.tint },
});
