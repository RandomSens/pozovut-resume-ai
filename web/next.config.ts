import type { NextConfig } from "next";

const backend = process.env.BACKEND_URL || "http://localhost:8000";

const config: NextConfig = {
  output: "standalone",
  // В проде /api/* маршрутизирует Caddy; rewrite — для локальной разработки и доступа к web напрямую.
  // Адрес фиксируется на этапе сборки (next build).
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${backend}/api/:path*` }];
  },
};

export default config;
