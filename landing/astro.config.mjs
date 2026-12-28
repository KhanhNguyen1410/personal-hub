import react from "@astrojs/react";
import sitemap from "@astrojs/sitemap";
import { defineConfig } from "astro/config";

// LEARN: Astro render trang thành HTML tĩnh; React chỉ chạy trong "island" (HeroScene). Mọi chữ
// nằm trong HTML nên SEO và trình đọc màn hình không cần JavaScript.
export default defineConfig({
  // Always the dev origin: nginx.conf.template replaces it with the one of the environment.
  site: "https://localhost:8443",
  integrations: [react(), sitemap()],
  // A font below 4 kB would be written into the CSS as data:, which the CSP of the gateway blocks.
  vite: { build: { assetsInlineLimit: 0 } },
});
