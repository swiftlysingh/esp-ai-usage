// Ignore ordinary YouTube Music tabs, even if another one is playing.
if (matchMedia("(display-mode: standalone)").matches) {
  let port, timer, previous, lastSent = 0, pins = [], pin;
  function updatePin() {
    const id = new URL(location.href).searchParams.get("list");
    if (location.pathname !== "/playlist" || !id) {
      pin?.remove();
      pin = null;
      return;
    }
    if (!pin) {
      pin = document.createElement("button");
      pin.style.cssText = "position:fixed;right:20px;bottom:94px;z-index:1200;padding:10px 16px;" +
        "border:1px solid #ffffff55;border-radius:30px;background:#222;color:white;cursor:pointer;font:14px system-ui";
      pin.onclick = event => {
        if (!event.isTrusted || !port) return;
        const playlist = musicPlayer.playlist();
        if (!playlist?.tracks.length) {
          pin.textContent = "Wait for songs to load";
          return;
        }
        port.postMessage({type: pins.includes(playlist.id) ? "unpin" : "pin", playlist});
      };
      document.body.append(pin);
    }
    const label = pins.includes(id) ? "Unpin from dial" : "Pin to dial";
    if (pin.textContent !== label) pin.textContent = label;
  }
  function sync() {
    clearTimeout(timer);
    if (!port) return;
    try {
      const state = musicPlayer.snapshot();
      const now = Date.now();
      const key = JSON.stringify({...state, pos: Math.floor(state.pos / 5)});
      if (key !== previous || now - lastSent >= 5000) {
        port.postMessage({type: "state", ...state});
        previous = key;
        lastSent = now;
      }
      updatePin();
    } finally {
      timer = setTimeout(sync, 1800);
    }
  }
  function connect() {
    if (!chrome.runtime?.id) return;
    port = chrome.runtime.connect({name: "dial"});
    previous = null;
    port.onDisconnect.addListener(() => {
      port = null;
      pin?.remove();
      pin = null;
      clearTimeout(timer);
      setTimeout(connect, 4000);
    });
    port.onMessage.addListener(async message => {
      if (message.pins) {
        pins = message.pins;
        updatePin();
        return;
      }
      try {
        const status = await musicPlayer.command(message);
        if (status) port?.postMessage({type: "error", status});
      } catch {
        port?.postMessage({type: "error", status: "Check YouTube Music"});
      }
      sync();
    });
    sync();
  }
  for (const event of ["playing", "pause", "seeked", "loadedmetadata", "yt-navigate-finish"]) {
    document.addEventListener(event, sync, true);
  }
  connect();
}
