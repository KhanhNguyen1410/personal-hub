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

/** What is read without JavaScript: no scripts, no attributes (an island repeats its props there). */
function text(): string {
  return html()
    .replace(/<(script|style)[\s\S]*?<\/\1>/g, "")
    .replace(/<[^>]*>/g, " ");
}

test("built html contains all text without javascript", () => {
  const shown = text();

  for (const words of [
    profile.name,
    profile.tagline,
    ...profile.origin.map((panel) => panel.text),
    ...profile.powers.flatMap((power) => [power.name, power.line, power.body, power.state]),
    ...profile.traits.flatMap((trait) => [trait.label, trait.text]),
  ]) {
    expect(shown).toContain(words);
  }
  expect(profile.powers).toHaveLength(4);
});

test("nothing of the design's placeholders is left", () => {
  const page = html();

  for (const leftover of ["claude.ai", "[email", "Bảy năm", "fonts.googleapis"]) {
    expect(page).not.toContain(leftover);
  }
  expect(page).not.toMatch(/\bKhanh\b/);
});

test("both ways into the hub lead to /hub/", () => {
  expect(html().match(/href="\/hub\/"/g)).toHaveLength(2);
});

test("without javascript all four powers are shown", () => {
  expect(html()).toMatch(/<noscript>[\s\S]*\[hidden\][\s\S]*<\/noscript>/);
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
  expect(page).toContain('rel="icon" href="/favicon.svg"');
  expect(existsSync(join(DIST, "favicon.svg"))).toBe(true);
});

test("sitemap and robots are published", () => {
  expect(existsSync(join(DIST, "sitemap-index.xml"))).toBe(true);
  expect(existsSync(join(DIST, "robots.txt"))).toBe(true);
});

test("the picture of the hero is in the html, so weak devices still see him", () => {
  expect(html()).toMatch(/<img[^>]+hero[^>]+\.webp[^>]+alt="Siêu anh hùng/);
});

test("no font is written into the css as data:, which the gateway would block", () => {
  const css = readdirSync(join(DIST, "_astro")).filter((name) => name.endsWith(".css"));

  expect(css.length).toBeGreaterThan(0);
  for (const name of css) {
    expect(readFileSync(join(DIST, "_astro", name), "utf8")).not.toContain("url(data:");
  }
});

test("three is loaded later, never by the page itself", () => {
  const dir = join(DIST, "_astro");
  const heavy = readdirSync(dir).filter(
    (name) =>
      name.endsWith(".js") && readFileSync(join(dir, name), "utf8").includes("WebGLRenderer"),
  );

  expect(heavy.length).toBeGreaterThan(0);
  for (const name of heavy) expect(html()).not.toContain(name);
});

test("3d assets stay under 5 MB", () => {
  const dir = join(DIST, "_astro");
  const total = readdirSync(dir)
    .filter((name) => name.endsWith(".js"))
    .reduce((sum, name) => sum + statSync(join(dir, name)).size, 0);

  expect(total).toBeLessThan(FIVE_MB);
});
