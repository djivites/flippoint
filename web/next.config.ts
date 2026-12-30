import type { NextConfig } from "next";

const development = process.env.NODE_ENV === "development";

// The built page is plain files that api.py serves. In development, Next.js passes /api on to it.
const nextConfig: NextConfig = development
  ? {
      rewrites: async () => [
        { source: "/api/:path*", destination: "http://127.0.0.1:8000/api/:path*" },
      ],
    }
  : { output: "export" };

export default nextConfig;
