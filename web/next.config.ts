import path from "node:path";
import type { NextConfig } from "next";

// The browser always calls the API on the same origin (/api/...). In production Caddy routes /api to the
// backend directly; in dev and plain `docker compose up` Next.js proxies it to API_INTERNAL_URL.
const apiInternal = process.env.API_INTERNAL_URL ?? "http://localhost:8000";

// Pin the project root to this folder: otherwise a stray lockfile higher up (e.g. in the home directory)
// becomes the root and the standalone server ends up nested under the wrong path.
const projectRoot = path.resolve(process.cwd());

const nextConfig: NextConfig = {
  output: "standalone",
  outputFileTracingRoot: projectRoot,
  cacheComponents: true,
  partialPrefetching: true,
  poweredByHeader: false,
  experimental: {
    // A first lookup of a big card downloads ~1000 reviews from WB; on a slow link that took ~2.5 min.
    proxyTimeout: 600_000,
  },
  turbopack: {
    root: projectRoot,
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
