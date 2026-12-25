import { StyleSheet, View } from 'react-native';
import Svg, { Rect } from 'react-native-svg';
import { colors, space } from '@/lib/theme';
import { Text } from './text';

/** "Bar of four": four beats, the first one tall. */
export function Logo() {
  return (
    <View style={styles.logo}>
      <Svg width={24} height={24} viewBox="0 0 28 28">
        <Rect x={2} y={2} width={6} height={24} fill={colors.main} />
        <Rect x={10} y={17} width={4} height={9} fill={colors.text} />
        <Rect x={16} y={17} width={4} height={9} fill={colors.text} />
        <Rect x={22} y={17} width={4} height={9} fill={colors.text} />
      </Svg>
      <Text kind="wordmark">downbeat</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  logo: { flexDirection: 'row', alignItems: 'center', gap: space[2] },
});
