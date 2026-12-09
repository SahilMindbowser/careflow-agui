import type { NextConfig } from "next";
const config: NextConfig = {
  reactStrictMode: true,
  eslint: { ignoreDuringBuilds: true }, // eslint 9 + next preset mismatch; POC, tsc covers types
};
export default config;
