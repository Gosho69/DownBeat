import { Link } from 'expo-router';
import { useEffect, useRef, useState } from 'react';
import {
  AccessibilityInfo,
  Keyboard,
  KeyboardAvoidingView,
  Platform,
  Pressable,
  ScrollView,
  StyleSheet,
  View,
  type ScrollViewInstance,
  type TextInputInstance,
} from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { login, register } from '@/lib/api';
import { hasEnded } from '@/lib/session';
import { colors, space, type } from '@/lib/theme';
import { Button } from './button';
import { ErrorNote } from './error-note';
import { Field } from './field';
import { Logo } from './logo';
import { Text } from './text';

const TEXT = {
  login: {
    title: 'Log in',
    busy: 'Logging in',
    question: 'No account yet?',
    link: 'Create one',
    href: '/register',
  },
  register: {
    title: 'Create account',
    busy: 'Creating account',
    question: 'Already have an account?',
    link: 'Log in',
    href: '/login',
  },
} as const;

type Mode = keyof typeof TEXT;
type FieldName = 'email' | 'password';
type Problems = Partial<Record<FieldName, string>>;

/** The same rules as the API, so a mistake is shown next to its field without asking the server. */
function findProblems(mode: Mode, email: string, password: string): Problems {
  const problems: Problems = {};
  if (!/^\S+@\S+$/.test(email)) problems.email = 'Enter your email address';
  if (!password) problems.password = 'Enter your password';
  else if (mode === 'register' && password.length < 8) problems.password = 'At least 8 characters';
  else if (password.length > 128) problems.password = 'At most 128 characters';
  return problems;
}

export function AuthScreen({ mode }: { mode: Mode }) {
  const text = TEXT[mode];
  const insets = useSafeAreaInsets();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [passwordShown, setPasswordShown] = useState(false);
  const [problems, setProblems] = useState<Problems>({});
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const keyboardOpen = useKeyboardOpen();
  const emailField = useRef<TextInputInstance>(null);
  const passwordField = useRef<TextInputInstance>(null);
  const scroll = useRef<ScrollViewInstance>(null);
  const tops = useRef({ email: 0, password: 0 }); // where the fields start in the scroll view
  const focused = useRef<FieldName>(null);
  // A ref changes at once. `busy` would still be false for a very quick second tap.
  const sending = useRef(false);
  const registered = useRef(''); // the email, if only the login after it went wrong

  /** On a small phone the keyboard and an error leave little room, so bring the field to the top. */
  function showField() {
    if (!focused.current) return;
    scroll.current?.scrollTo({ y: tops.current[focused.current] - space[2], animated: false });
  }

  function onFocus(name: FieldName) {
    focused.current = name;
    showField();
  }

  /** Take the user to the first mistake, and let a screen reader say what is wrong. */
  function pointAt(found: Problems) {
    (found.email ? emailField : passwordField).current?.focus();
    // After the field itself, which says nothing if it already had the focus.
    const message = Object.values(found).join('. ');
    AccessibilityInfo.announceForAccessibilityWithOptions(message, { queue: true });
  }

  async function submit() {
    if (sending.current) return;
    const address = email.trim(); // keyboards like to add a space after a suggestion
    const found = findProblems(mode, address, password);
    setProblems(found);
    setError('');
    if (found.email || found.password) return pointAt(found);

    sending.current = true;
    setBusy(true);
    try {
      if (mode === 'register' && registered.current !== address) {
        await register(address, password);
        registered.current = address;
      }
      await login(address, password); // then app/_layout.tsx swaps this screen for the tabs
    } catch (reason) {
      setError((reason as Error).message);
      setBusy(false);
      sending.current = false;
    }
  }

  return (
    // The button is outside the scroll view, so it always stands right above the keyboard.
    <KeyboardAvoidingView behavior="padding" style={[styles.screen, { paddingTop: insets.top }]}>
      <ScrollView
        ref={scroll}
        onLayout={showField} // the keyboard or an error has changed the height
        style={styles.scroll}
        contentContainerStyle={styles.form}
        keyboardShouldPersistTaps="handled"
      >
        <Logo />
        <Text kind="display" role="heading" style={styles.title}>
          {text.title}
        </Text>
        {mode === 'login' && hasEnded() && (
          <Text color="muted">
            Your login has ended, so please log in again. Your changes are kept on this phone.
          </Text>
        )}
        <Field
          ref={emailField}
          onFocus={() => onFocus('email')}
          onLayout={(event) => (tops.current.email = event.nativeEvent.layout.y)}
          label="Email"
          value={email}
          onChangeText={setEmail}
          error={problems.email}
          keyboardType="email-address"
          autoCapitalize="none"
          autoCorrect={false}
          autoComplete="email"
          textContentType="username" // iOS saves and fills in the password only next to a username
          returnKeyType="next"
          submitBehavior="submit"
          onSubmitEditing={() => passwordField.current?.focus()}
        />
        <Field
          ref={passwordField}
          onFocus={() => onFocus('password')}
          onLayout={(event) => (tops.current.password = event.nativeEvent.layout.y)}
          label="Password"
          value={password}
          onChangeText={setPassword}
          error={problems.password}
          hint={mode === 'register' ? 'At least 8 characters' : undefined}
          secureTextEntry={!passwordShown}
          autoCapitalize="none"
          autoCorrect={false}
          autoComplete={mode === 'register' ? 'new-password' : 'current-password'}
          returnKeyType="go"
          submitBehavior="submit"
          onSubmitEditing={submit}
        >
          <Pressable
            role="button"
            aria-label={passwordShown ? 'Hide password' : 'Show password'}
            onPress={() => setPasswordShown(!passwordShown)}
            style={styles.show}
          >
            <Text kind="action" color="mainStrong">
              {passwordShown ? 'Hide' : 'Show'}
            </Text>
          </Pressable>
        </Field>
      </ScrollView>
      <View
        testID="footer"
        style={[styles.footer, { paddingBottom: space[2] + (keyboardOpen ? 0 : insets.bottom) }]}
      >
        {error !== '' && <ErrorNote message={error} />}
        <Button
          kind="primary"
          title={busy ? text.busy : text.title}
          onPress={submit}
          disabled={busy}
        />
        <View style={styles.question}>
          <Text color="muted">{text.question}</Text>
          <Link href={text.href} replace style={styles.link}>
            {text.link}
          </Link>
        </View>
      </View>
    </KeyboardAvoidingView>
  );
}

/** The keyboard covers the home bar, so the space for that bar is not needed above it. */
function useKeyboardOpen(): boolean {
  const [open, setOpen] = useState(false);
  useEffect(() => {
    // Android only has the "did" events. On iOS "will" comes first, in time for the animation.
    const ios = Platform.OS === 'ios';
    const listeners = [
      Keyboard.addListener(ios ? 'keyboardWillShow' : 'keyboardDidShow', () => setOpen(true)),
      Keyboard.addListener(ios ? 'keyboardWillHide' : 'keyboardDidHide', () => setOpen(false)),
    ];
    return () => listeners.forEach((listener) => listener.remove());
  }, []);
  return open;
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.canvas },
  scroll: { flex: 1 },
  form: { gap: 20, padding: space[5] },
  title: { marginVertical: space[2] },
  show: { minWidth: 60, minHeight: 44, alignItems: 'center', justifyContent: 'center' },
  footer: { gap: space[3], paddingTop: space[3], paddingHorizontal: space[5] },
  question: { flexDirection: 'row', justifyContent: 'center', alignItems: 'center' },
  // The padding makes the link 44 high, enough for a thumb.
  link: { ...type.action, color: colors.mainStrong, paddingVertical: 12, paddingHorizontal: 6 },
});
