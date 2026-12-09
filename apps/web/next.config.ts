import path from "node:path";
import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  reactStrictMode: true,
  turbopack: {
    // Pin the workspace root to this app so stray lockfiles in parent
    // directories cannot confuse module resolution.
    root: path.resolve(__dirname),
  },
};

export default nextConfig;
