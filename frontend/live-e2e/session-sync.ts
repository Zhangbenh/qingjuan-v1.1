import type { Page } from "@playwright/test";

export async function requestSessionCheck(page: Page) {
  await page.evaluate(() => {
    const channel = new BroadcastChannel("qingjuan-live-session");
    channel.postMessage({ type: "session-changed" });
    channel.close();
  });
}
