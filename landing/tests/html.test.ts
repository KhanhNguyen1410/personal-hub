import { existsSync, readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { expect, test } from "vitest";
import { profile } from "../src/content/profile";

// These tests read the built site: `npm test` runs `astro build` first.
const DIST = join(__dirname, "..", "dist");
const FIVE_MB = 5 * 1024 * 1024;

function html(): string {
  return readFileSync(join(DIST, "index.html"), "utf8");
}

test("built html contains all text without javascript", () => {
  const text = html().replace(/<script[\s\S]*?<\/script>/g, "");

  expect(text).toContain(profile.name);
  expect(text).toContain(profile.intro);
  for (const section of profile.sections) expect(text).toContain(section.title);
  expect(profile.sections.map((section) => section.title)).toEqual(["Kỹ năng", "Dự án", "Liên hệ"]);
});

test("html has lang, description and og tags", () => {
  const page = html();

  expect(page).toContain('<html lang="vi"');
  expect(page).toMatch(/<title>[^<]+<\/title>/);
  expect(page).toMatch(/<meta name="description" content="[^"]{20,}"/);
  for (const tag of ["og:title", "og:description", "og:image", "og:type"]) {
    expect(page).toContain(`property="${tag}"`);
  }
  expect(existsSync(join(DIST, "og.png"))).toBe(true);
  expect(existsSync(join(DIST, "fallback.webp"))).toBe(true);
});

test("sitemap and robots are published", () => {
  expect(existsSync(join(DIST, "sitemap-index.xml"))).toBe(true);
  expect(existsSync(join(DIST, "robots.txt"))).toBe(true);
});

test("the 2d fallback is in the html, so weak devices still see a picture", () => {
  expect(html()).toContain("fallback.webp");
});

test("3d assets stay under 5 MB", () => {
  const dir = join(DIST, "_astro");
  const total = readdirSync(dir)
    .filter((name) => name.endsWith(".js"))
    .reduce((sum, name) => sum + statSync(join(dir, name)).size, 0);

  expect(total).toBeLessThan(FIVE_MB);
});
