import type { NextConfig } from "next";
// poweredByHeader: do not tell visitors which framework/version runs the site
const nextConfig: NextConfig = { reactStrictMode: true, poweredByHeader: false };
export default nextConfig;
