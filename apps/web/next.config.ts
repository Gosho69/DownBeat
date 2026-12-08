import type { NextConfig } from 'next';

// FastAPI is the only backend. The browser calls /api/* on the Next.js origin
// and Next forwards it to FastAPI, so cookies stay same-origin and no CORS is needed.
const API_URL = process.env.API_URL ?? 'http://localhost:8000';

const nextConfig: NextConfig = {
  async rewrites() {
    return [{ source: '/api/:path*', destination: `${API_URL}/:path*` }];
  },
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
