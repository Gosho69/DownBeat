// Native libraries that every screen needs and that don't run under Jest.
jest.mock('react-native-gesture-handler', () => ({
  GestureDetector: ({ children }: { children: React.ReactNode }) => children,
  usePanGesture: () => ({}),
}));
jest.mock('react-native-worklets', () =>
  jest.requireActual('react-native-worklets/lib/module/mock'),
);
// The mock of the library itself does not load under Jest. Here every animation is over at once.
jest.mock('react-native-reanimated', () => {
  const { useState } = jest.requireActual<typeof import('react')>('react');
  const { View, Text } = jest.requireActual('react-native');
  return {
    __esModule: true,
    default: { View, Text, createAnimatedComponent: (component: unknown) => component },
    ReduceMotion: {},
    Easing: { bezier: () => {} },
    interpolate: () => 0,
    useAnimatedStyle: () => ({}),
    useReducedMotion: () => false,
    useSharedValue: (first: unknown) =>
      useState(() => {
        let value = first;
        return { get: () => value, set: (next: unknown) => void (value = next) };
      })[0],
    withTiming: (value: unknown) => value,
    withSequence: () => {},
  };
});
jest.mock(
  'react-native-safe-area-context',
  () => jest.requireActual('react-native-safe-area-context/jest/mock').default,
);
