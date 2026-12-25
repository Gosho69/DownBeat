import { act, render, screen, userEvent } from '@testing-library/react-native';
import { login, register } from '@/lib/api';
import { AuthScreen } from './auth-screen';

jest.mock('@/lib/api', () => ({ login: jest.fn(), register: jest.fn() }));
jest.mock('expo-router', () => ({ Link: 'Text' }));
jest.mock(
  'react-native-safe-area-context',
  () => jest.requireActual('react-native-safe-area-context/jest/mock').default,
);

const mockLogin = jest.mocked(login);
const mockRegister = jest.mocked(register);
const user = userEvent.setup();
const button = (name: string) => screen.getByRole('button', { name });

async function fillIn(email: string, password: string) {
  await user.type(screen.getByLabelText('Email'), email);
  await user.type(screen.getByLabelText('Password'), password);
}

beforeEach(() => {
  mockLogin.mockReset().mockResolvedValue();
  mockRegister.mockReset().mockResolvedValue();
});

test('sends the email without spaces, and the password as it is', async () => {
  await render(<AuthScreen mode="login" />);
  await fillIn(' ana@mail.com ', ' secret ');
  await user.press(button('Log in'));
  expect(mockLogin).toHaveBeenCalledWith('ana@mail.com', ' secret ');
});

test('shows the error and can be sent again', async () => {
  mockLogin.mockRejectedValueOnce(new Error('Wrong email or password'));
  await render(<AuthScreen mode="login" />);
  await fillIn('ana@mail.com', 'wrong');
  await user.press(button('Log in'));
  expect(await screen.findByText('Wrong email or password')).toBeOnTheScreen();
  await user.press(button('Log in'));
  expect(mockLogin).toHaveBeenCalledTimes(2);
  expect(screen.queryByText('Wrong email or password')).toBeNull();
});

test('sends the form once, however often it is submitted', async () => {
  mockLogin.mockReturnValue(new Promise(() => {}));
  await render(<AuthScreen mode="login" />);
  await fillIn('ana@mail.com', 'secret12');
  const { onSubmitEditing } = screen.getByLabelText('Password').props;
  await act(async () => {
    onSubmitEditing();
    onSubmitEditing(); // before the screen could be drawn again
  });
  expect(button('Logging in')).toBeDisabled();
  await user.press(button('Logging in'));
  expect(mockLogin).toHaveBeenCalledTimes(1);
});

test('empty fields and a short new password are not sent', async () => {
  await render(<AuthScreen mode="register" />);
  await user.press(button('Create account'));
  expect(screen.getByText('Enter your email address')).toBeOnTheScreen();
  expect(screen.getByText('Enter your password')).toBeOnTheScreen();
  await fillIn('ana@mail.com', 'short');
  await user.press(button('Create account'));
  expect(screen.getByText('At least 8 characters')).toBeOnTheScreen();
  expect(mockRegister).not.toHaveBeenCalled();
});

test('if only the login after registering fails, trying again does not register twice', async () => {
  mockLogin.mockRejectedValueOnce(new Error('The server is not answering'));
  await render(<AuthScreen mode="register" />);
  await fillIn('ana@mail.com', 'secret12');
  await user.press(button('Create account'));
  await user.press(button('Create account'));
  expect(mockRegister).toHaveBeenCalledTimes(1);
  expect(mockLogin).toHaveBeenCalledTimes(2);
});

test('the password can be shown', async () => {
  await render(<AuthScreen mode="login" />);
  expect(screen.getByLabelText('Password').props.secureTextEntry).toBe(true);
  await user.press(button('Show password'));
  expect(screen.getByLabelText('Password').props.secureTextEntry).toBe(false);
});
