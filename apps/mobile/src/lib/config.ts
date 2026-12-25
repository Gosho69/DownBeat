// Address of the FastAPI backend. On a real phone this must be the Mac's LAN
// address or the Cloudflare Tunnel URL, never "localhost".
// Set EXPO_PUBLIC_API_URL in the root .env; `make dev-mobile` passes it on.
export const API_URL = (process.env.EXPO_PUBLIC_API_URL || 'http://localhost:8000').replace(
  /\/$/,
  '',
);
