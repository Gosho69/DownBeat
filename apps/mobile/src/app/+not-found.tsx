import { useRouter } from 'expo-router';
import { Message } from '@/components/message';
import { Screen } from '@/components/screen';

/** For a link to a page that the app doesn't have. */
export default function NotFound() {
  const router = useRouter();
  return (
    <Screen title="Page not found">
      <Message
        title="There is nothing here"
        text="The link may be old or mistyped."
        button={{ title: 'Go to the start', onPress: () => router.replace('/') }}
      />
    </Screen>
  );
}
