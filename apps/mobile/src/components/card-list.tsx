import { FlatList, StyleSheet, View, type FlatListProps } from 'react-native';
import { colors } from '@/lib/theme';
import { cardStyle } from './card';

/** A long list in a card. It is as high as its rows, and scrolls when the screen has less room. */
export function CardList<Item>(props: Omit<FlatListProps<Item>, 'style'>) {
  return (
    <View style={styles.card}>
      <FlatList style={styles.list} ItemSeparatorComponent={Line} {...props} />
    </View>
  );
}

const Line = () => <View style={styles.line} />;

const styles = StyleSheet.create({
  card: { ...cardStyle, flexShrink: 1, marginHorizontal: 20 },
  list: { flexGrow: 0 },
  line: { height: 1, backgroundColor: colors.rule },
});
