import react from "@astrojs/react";
import sitemap from "@astrojs/sitemap";
import { defineConfig } from "astro/config";

// LEARN: Astro render trang thành HTML tĩnh; React chỉ chạy trong "island" (HeroScene). Mọi chữ
// nằm trong HTML nên SEO và trình đọc màn hình không cần JavaScript.
export default defineConfig({
  // Dev origin; P6 đổi sang domain thật.
  site: "https://localhost:8443",
  integrations: [react(), sitemap()],
});
