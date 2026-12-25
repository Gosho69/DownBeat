import { StyleSheet, View, type ViewStyle } from 'react-native';
import { colors, radius, shadow, space } from '@/lib/theme';
import { Text } from './text';

export function Card({ children }: { children: React.ReactNode }) {
  return <View style={cardStyle}>{children}</View>;
}

type RowProps = {
  title: string;
  detail: string;
  last?: boolean; // no line below the last row
  children?: React.ReactNode; // at the end of the row
};

export function Row({ title, detail, last = false, children }: RowProps) {
  return (
    <View style={[styles.row, !last && styles.line]}>
      <View style={styles.texts}>
        <Text kind="title">{title}</Text>
        <Text kind="small" color="muted">
          {detail}
        </Text>
      </View>
      {children}
    </View>
  );
}

/** Also for a list that scrolls inside a card. */
export const cardStyle: ViewStyle = {
  backgroundColor: colors.paper,
  borderWidth: 1,
  borderColor: colors.cardEdge,
  borderRadius: radius.xl,
  boxShadow: shadow.card,
  overflow: 'hidden',
};

const styles = StyleSheet.create({
  row: {
    minHeight: 72,
    flexDirection: 'row',
    alignItems: 'center',
    gap: space[3],
    paddingVertical: space[3],
    paddingHorizontal: space[4],
  },
  line: { borderBottomWidth: 1, borderBottomColor: colors.rule },
  texts: { flex: 1, gap: 2 },
});
