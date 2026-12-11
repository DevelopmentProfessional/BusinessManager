import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const source = await readFile(new URL("./mobileEnvironment.js", import.meta.url), "utf8");
const { getMobileEnvironment } = await import(`data:text/javascript;base64,${Buffer.from(source).toString("base64")}`);
const iphoneSafari = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Version/18.0 Mobile/15E148 Safari/604.1";

function environment(userAgent, { mediaStandalone = false, navigatorStandalone = false, touch = true } = {}) {
  globalThis.window = {
    navigator: { userAgent, maxTouchPoints: touch ? 5 : 0, standalone: navigatorStandalone },
    innerWidth: 390,
    matchMedia: () => ({ matches: mediaStandalone }),
    ...(touch ? { ontouchstart: null } : {}),
  };
  Object.defineProperty(globalThis, "navigator", { configurable: true, value: window.navigator });
  return getMobileEnvironment();
}

test("iPhone Safari browser mode gets toolbar clearance and installation guidance", () => {
  const env = environment(iphoneSafari);
  assert.equal(env.isIPhoneSafariBrowser, true);
  assert.equal(env.isMobileViewport, true);
  assert.equal(env.isStandalone, false);
  assert.match(env.installHint, /Share.*Add to Home Screen/);
});

test("either standalone signal disables iPhone Safari browser clearance", () => {
  for (const options of [{ mediaStandalone: true }, { navigatorStandalone: true }]) {
    const env = environment(iphoneSafari, options);
    assert.equal(env.isStandalone, true);
    assert.equal(env.isIPhoneSafariBrowser, false);
  }
});

test("other iPhone browsers and embedded webviews do not receive Safari clearance", () => {
  for (const browserToken of ["CriOS/130.0", "FxiOS/130.0", "EdgiOS/130.0", "OPiOS/130.0"]) {
    assert.equal(environment(`${iphoneSafari} ${browserToken}`).isIPhoneSafariBrowser, false);
  }
  assert.equal(environment(iphoneSafari.replace("Safari/604.1", "")).isIPhoneSafariBrowser, false);
});

test("iPad, desktop Safari and Android retain normal footer placement", () => {
  for (const ua of [
    iphoneSafari.replaceAll("iPhone", "iPad"),
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15) Version/18.0 Safari/605.1.15",
    "Mozilla/5.0 (Linux; Android 14) Chrome/130.0 Mobile Safari/537.36",
  ]) {
    assert.equal(environment(ua).isIPhoneSafariBrowser, false);
  }
});
