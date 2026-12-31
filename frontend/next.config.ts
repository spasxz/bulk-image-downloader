import type { NextConfig } from "next";

// Read at build time. In Docker, Caddy sends /api straight to the backend, so this
// only matters for local development and for running without a reverse proxy.
const backend = process.env.BACKEND_URL ?? "http://127.0.0.1:8000";

const exported = process.env.NEXT_OUTPUT === "export";

const config: NextConfig = {
  // "standalone": the Docker image. "export": plain files that the backend serves itself
  // (phones). Unset: `npm start`.
  output: process.env.NEXT_OUTPUT as NextConfig["output"],
  trailingSlash: exported,
  poweredByHeader: false,
  devIndicators: false,
  outputFileTracingRoot: import.meta.dirname,
  ...(!exported && {
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${backend}/api/:path*` }];
  },
  async headers() {
    return [
      {
        source: "/:path*",
        headers: [
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "X-Frame-Options", value: "DENY" },
          { key: "Referrer-Policy", value: "same-origin" },
        ],
      },
    ];
  },
  }),
};

export default config;
