import Constants from 'expo-constants';

// Address of the FastAPI backend. On a real phone this must be the Mac's LAN
// address or the Cloudflare Tunnel URL, never "localhost".
// Set EXPO_PUBLIC_API_URL in the root .env; `make dev-mobile` passes it on.
export const API_URL: string =
  process.env.EXPO_PUBLIC_API_URL ||
  (Constants.expoConfig?.extra?.apiUrl as string | undefined) ||
  'http://localhost:8000';
