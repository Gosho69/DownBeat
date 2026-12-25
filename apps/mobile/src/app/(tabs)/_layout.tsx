import { Tabs } from 'expo-router/js-tabs';
import { useEffect } from 'react';
import type { ColorValue } from 'react-native';
import { StyleSheet, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { CratesIcon, DiscoverIcon, OrganiseIcon } from '@/components/icons';
import { Text } from '@/components/text';
import { deleteMedia } from '@/lib/media';
import { useLibrary, useSync } from '@/lib/sync';
import { colors } from '@/lib/theme';

export default function TabsLayout() {
  useSync();
  useEffect(() => deleteMedia, []); // when the user logs out
  const { inbox } = useLibrary().state;
  const insets = useSafeAreaInsets();
  const bottom = Math.max(insets.bottom, 26); // phones without a home bar get the same look
  return (
    <Tabs
      screenOptions={{
        headerShown: false,
        sceneStyle: { backgroundColor: colors.canvas },
        tabBarStyle: [styles.bar, { height: 66 + bottom, paddingBottom: bottom }],
        tabBarIconStyle: styles.icon,
        tabBarLabelPosition: 'below-icon',
        tabBarActiveTintColor: colors.mainStrong,
        tabBarInactiveTintColor: colors.muted,
      }}
    >
      <Tabs.Screen name="index" options={tab('Discover', DiscoverIcon)} />
      <Tabs.Screen
        name="organise"
        // Not lazy: it keeps the previews of the kept songs, also before it is opened.
        options={{ ...tab('Organise', OrganiseIcon, inbox.length), lazy: false }}
      />
      <Tabs.Screen name="crates" options={tab('Crates', CratesIcon)} />
    </Tabs>
  );
}

type TabState = { focused: boolean; color: ColorValue };

function tab(title: string, Icon: typeof DiscoverIcon, waiting = 0) {
  return {
    title,
    tabBarAccessibilityLabel: waiting > 0 ? `${title}, ${waiting} waiting` : title,
    tabBarIcon: ({ focused, color }: TabState) => (
      <View style={[styles.pill, focused && styles.activePill]}>
        <Icon color={color} size={22} />
        {waiting > 0 && (
          <View style={styles.badge}>
            <Text kind="label" color="console" allowFontScaling={false} style={styles.count}>
              {waiting > 99 ? '99+' : waiting}
            </Text>
          </View>
        )}
      </View>
    ),
    tabBarLabel: ({ focused }: TabState) => (
      <Text
        kind="label"
        color={focused ? 'mainStrong' : 'muted'}
        maxFontSizeMultiplier={1.2} // the bar can't grow with the text
        style={!focused && styles.label}
      >
        {title}
      </Text>
    ),
  };
}

const styles = StyleSheet.create({
  bar: {
    paddingTop: 9,
    backgroundColor: colors.paper,
    borderTopWidth: 1,
    borderColor: colors.cardEdge,
    elevation: 0,
  },
  icon: { width: 56, height: 32, marginBottom: 4 },
  pill: {
    width: 56,
    height: 32,
    borderRadius: 16,
    alignItems: 'center',
    justifyContent: 'center',
  },
  activePill: { backgroundColor: colors.tint },
  badge: {
    position: 'absolute',
    top: -4,
    left: 48, // so a longer number grows away from the icon
    minWidth: 20,
    height: 20,
    alignItems: 'center',
    justifyContent: 'center',
    paddingHorizontal: 5,
    backgroundColor: colors.accent,
    borderRadius: 10,
  },
  count: { lineHeight: 18 },
  label: { fontFamily: 'IBMPlexSans-Medium' },
});
