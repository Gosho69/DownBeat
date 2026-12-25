import Constants from 'expo-constants';
import { useEffect, useState } from 'react';
import { ScrollView, StyleSheet } from 'react-native';
import { BackToCrates } from '@/components/back-link';
import { Button } from '@/components/button';
import { Card, Row } from '@/components/card';
import { ErrorNote } from '@/components/error-note';
import { Screen } from '@/components/screen';
import { Text } from '@/components/text';
import { serverAnswers } from '@/lib/api';
import { API_URL } from '@/lib/config';
import { useSession } from '@/lib/session';
import { getLibrary, logOut, sync, useLibrary } from '@/lib/sync';
import { space } from '@/lib/theme';

const SERVER_TEXT = {
  checking: { text: 'Checking', color: 'muted' },
  yes: { text: 'Answering', color: 'success' },
  no: { text: 'Not answering', color: 'danger' },
} as const;

export default function Settings() {
  const session = useSession();
  const [server, setServer] = useState<keyof typeof SERVER_TEXT>('checking');

  useEffect(() => {
    if (server === 'checking') serverAnswers().then((answers) => setServer(answers ? 'yes' : 'no'));
  }, [server]);

  const { text, color } = SERVER_TEXT[server];
  return (
    <Screen title="Settings" back={<BackToCrates />}>
      <ScrollView contentContainerStyle={styles.content}>
        <Card>
          <Row title="Account" detail={session?.user.email ?? ''} />
          <Row title="Server" detail={API_URL}>
            <Text kind="small" color={color}>
              {text}
            </Text>
          </Row>
          <Row title="Version" detail={Constants.expoConfig?.version ?? ''} last />
        </Card>
        {/* Always here. If it came and went, a double tap on it would hit Log out. */}
        <Button
          title="Check the server again"
          disabled={server === 'checking'}
          onPress={() => setServer('checking')}
        />
        <LogOut />
      </ScrollView>
    </Screen>
  );
}

/**
 * Logging out deletes what is on the phone. If some changes can't be sent first, this asks, because
 * nobody could bring them back.
 */
function LogOut() {
  const { unsent } = useLibrary();
  const [step, setStep] = useState<'start' | 'sending' | 'ask'>('start');

  async function start() {
    if (getLibrary().unsent > 0) {
      setStep('sending');
      await sync();
    }
    if (getLibrary().unsent > 0) setStep('ask');
    else logOut();
  }

  if (step === 'ask' && unsent > 0) {
    const changes = unsent === 1 ? '1 change is' : `${unsent} changes are`;
    return (
      <>
        <ErrorNote
          message={`${changes} not on the server yet. If you log out now, you lose them.`}
        />
        <Button title="Stay logged in" onPress={() => setStep('start')} />
        <Button kind="danger" title="Log out and lose them" onPress={logOut} />
      </>
    );
  }
  const sending = step === 'sending';
  return (
    <Button
      kind="danger"
      title={sending ? 'Sending your changes' : 'Log out'}
      disabled={sending}
      onPress={start}
    />
  );
}

const styles = StyleSheet.create({
  content: { gap: space[4], paddingHorizontal: 20, paddingBottom: space[5] },
});
