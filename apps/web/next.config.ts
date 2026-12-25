import type { NextConfig } from 'next';

// FastAPI is the only backend. The browser calls /api/* on the Next.js origin
// and Next forwards it to FastAPI, so cookies stay same-origin and no CORS is needed.
const API_URL = process.env.API_URL || 'http://localhost:8000';

const nextConfig: NextConfig = {
  agentRules: false, // this and agentUpgrade: or `next dev` writes extra files into this folder
  async rewrites() {
    return [{ source: '/api/:path*', destination: `${API_URL}/:path*` }];
  },
  // Next cuts forwarded request bodies off at 10 MB by default. Uploads can be 50 MB, and the
  // limit here is a bit higher so that FastAPI is the one to refuse a file that is too large.
  experimental: { agentUpgrade: false, proxyClientMaxBodySize: '60mb' },
  turbopack: {
    rules: {
      '*.css': {
        loaders: ['@tailwindcss/turbopack'],
        as: '*.css',
      },
    },
  },
};

export default nextConfig;
