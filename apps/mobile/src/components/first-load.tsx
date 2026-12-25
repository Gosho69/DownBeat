import { sync, useLibrary } from '@/lib/sync';
import { Message } from './message';

/** Before the first good answer of the server, the phone can't know if a list is empty. */
export function FirstLoad() {
  const { offline } = useLibrary();
  if (!offline) return <Message title="Loading" />;
  return (
    <Message
      title="No connection"
      text="The first time, your songs and crates have to come from the server."
      button={{ title: 'Try again', onPress: sync }}
    />
  );
}
