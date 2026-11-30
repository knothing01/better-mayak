import type { NextConfig } from "next";

// The browser always calls the API on the same origin (/api/...). In production Caddy routes /api to the
// backend directly; in dev and plain `docker compose up` Next.js proxies it to API_INTERNAL_URL.
const apiInternal = process.env.API_INTERNAL_URL ?? "http://localhost:8000";

const nextConfig: NextConfig = {
  output: "standalone",
  cacheComponents: true,
  partialPrefetching: true,
  poweredByHeader: false,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
  async rewrites() {
    return [
      { source: "/api/:path*", destination: `${apiInternal}/api/:path*` },
      { source: "/health", destination: `${apiInternal}/health` },
    ];
  },
};

export default nextConfig;
