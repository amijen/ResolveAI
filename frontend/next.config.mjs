/** @type {import('next').NextConfig} */
const nextConfig = {
  output: "standalone",
  reactStrictMode: true,
  devIndicators: false, // hides the dev-only "N" badge that overlaps the sidebar footer
};
export default nextConfig;
