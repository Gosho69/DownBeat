// Android blocks plain http in a finished app. This allows it, but only when the app is built for
// a server without https, such as a Mac on the same Wi-Fi. Expo Go and iOS don't need it.
const { withAndroidManifest, AndroidConfig } = require('expo/config-plugins');

module.exports = function allowHttp(config) {
  if (!process.env.EXPO_PUBLIC_API_URL?.startsWith('http://')) return config;
  return withAndroidManifest(config, (mod) => {
    const app = AndroidConfig.Manifest.getMainApplicationOrThrow(mod.modResults);
    app.$['android:usesCleartextTraffic'] = 'true';
    return mod;
  });
};
