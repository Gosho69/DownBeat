import { StyleSheet, View } from 'react-native';
import { space } from '@/lib/theme';
import { Button } from './button';
import { Text } from './text';

type Props = {
  title: string;
  text?: string;
  button?: { title: string; onPress: () => void };
};

/** In the middle of a screen that has nothing else to show. */
export function Message({ title, text, button }: Props) {
  return (
    <View style={styles.message}>
      <Text kind="title" role="heading">
        {title}
      </Text>
      {text && (
        <Text color="muted" style={styles.text}>
          {text}
        </Text>
      )}
      {button && (
        <View style={styles.button}>
          <Button kind="primary" {...button} />
        </View>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  message: { flex: 1, alignItems: 'center', justifyContent: 'center', padding: space[5] },
  text: { maxWidth: 280, marginTop: space[2], textAlign: 'center' },
  button: { minWidth: 180, marginTop: space[5] },
});
