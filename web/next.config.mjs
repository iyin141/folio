/** @type {import('next').NextConfig} */
export default {
  output: "standalone",
  reactStrictMode: true,
  poweredByHeader: false,
  // a parent directory may hold another lockfile on dev PCs; pin tracing to web/
  outputFileTracingRoot: import.meta.dirname,
};
