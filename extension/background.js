// The app window owns a single connection for its lifetime. A navigation or
// an extension reload can close either end first.
chrome.runtime.onConnect.addListener(page => {
  if (page.name !== "dial" || page.sender.origin !== "https://music.youtube.com" ||
      page.sender.frameId !== 0) return page.disconnect();
  const host = chrome.runtime.connectNative("com.esp_ai_usage.music");
  page.onMessage.addListener(message => host.postMessage(message));
  host.onMessage.addListener(message => page.postMessage(message));
  page.onDisconnect.addListener(() => host.disconnect());
  host.onDisconnect.addListener(() => {
    if (chrome.runtime.lastError) console.warn(chrome.runtime.lastError.message);
    page.disconnect();
  });
});
