import type { NextConfig } from "next";
import createNextIntlPlugin from "next-intl/plugin";

const BACKEND_URL = process.env.BACKEND_URL ?? "http://localhost:8000";

const nextConfig: NextConfig = {
  output: "standalone",
  poweredByHeader: false,
  // Django URLs have no trailing slash; keep paths exactly as sent.
  skipTrailingSlashRedirect: true,
  // Same-origin proxy to Django so session and CSRF cookies stay first-party (ADR 0004).
  async rewrites() {
    return [
      { source: "/api/v1/:path*", destination: `${BACKEND_URL}/api/v1/:path*` },
      { source: "/healthz", destination: `${BACKEND_URL}/healthz` },
      // Realtime socket (Architecture §7.4); Next forwards the upgrade to Channels.
      { source: "/ws/", destination: `${BACKEND_URL}/ws/` },
    ];
  },
  async headers() {
    const common = [
      { key: "X-Content-Type-Options", value: "nosniff" },
      { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
    ];
    return [
      // Everything refuses to be framed, except the booking widget (FOH-05), which a restaurant embeds
      // on its own website. Manage links and all staff screens stay unframeable.
      { source: "/:path((?!book/[^/]+$).*)", headers: [...common, { key: "X-Frame-Options", value: "DENY" }] },
      { source: "/book/:slug", headers: common },
    ];
  },
};

export default createNextIntlPlugin("./src/i18n/request.ts")(nextConfig);
