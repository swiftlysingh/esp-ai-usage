// This runs in the isolated content-script world, using the app's own controls.
const musicPlayer = (() => {
  // The app window reports minimal-ui (YouTube Music's manifest), standalone, or
  // fullscreen when full screen. Leave regular tabs alone, including pending playback.
  if (matchMedia("(display-mode: browser)").matches) return null;

  const videoID = /^[a-zA-Z0-9_-]{11}$/;
  const listID = /^[a-zA-Z0-9_-]{2,100}$/;
  const bar = () => document.querySelector("ytmusic-player-bar");
  const video = () => document.querySelector("#movie_player video, ytmusic-player video");
  const text = (root, selector) => root?.querySelector(selector)?.textContent.trim() || "";
  // Songs with a video version keep a hidden copy in #counterpart-renderer. Skip it.
  const rows = () => Array.from(document.querySelectorAll(
    "ytmusic-player-queue ytmusic-player-queue-item")).filter(el => !el.closest("#counterpart-renderer")).slice(0, 200);
  const url = () => new URL(location.href);
  const pending = "music-dial-play";
  let blocked = false;

  function read(root, queue = false) {
    if (!root) return null;
    const title = text(root, ".song-title, .title, a[href*='watch?v=']");
    const artist = text(root, ".byline, .secondary-flex-columns .flex-column, .secondary-flex-columns")
      .split(/\s+[•·]\s+/)[0];
    const link = root.querySelector("a[href*='watch?v=']");
    const image = root.querySelector("img.image, img#img, img");
    const art = image?.currentSrc || image?.src || "";
    const value = root.getAttribute("video-id") || root.getAttribute("data-video-id") ||
      (link && new URL(link.href).searchParams.get("v")) ||
      art.match(/\.ytimg\.com\/vi(?:_webp)?\/([\w-]{11})\//)?.[1];
    const id = videoID.test(value) ? value : "";
    return title && (queue || id) ? {id, title, artist, art} : null;
  }

  function snapshot() {
    const player = video();
    const list = rows();
    const index = list.findIndex(el => el.hasAttribute("selected"));
    const queue = list.map(el => read(el, true));
    const track = read(bar(), true) || queue[index] || null;
    const playing = !!player && !player.paused && !player.ended;
    const ad = !!document.querySelector("#movie_player.ad-showing");
    if (playing) blocked = false;
    if (track && !ad) {
      const link = document.querySelector("#movie_player a.ytp-title-link[href]");
      const id = track.id || queue[index]?.id || (link && new URL(link.href).searchParams.get("v"))
        || url().searchParams.get("v");
      if (videoID.test(id)) track.id = id;
      const meta = navigator.mediaSession?.metadata;
      if (meta?.title === track.title) {
        track.artist ||= meta.artist;
        track.art = meta.artwork.at(-1)?.src || track.art;
      }
      if (!track.art && track.id) track.art = "https://i.ytimg.com/vi/" + track.id + "/hqdefault.jpg";
    }
    return {
      track: ad ? null : track, playing, queue, index,
      pos: Math.floor(player?.currentTime || 0), duration: Math.round(player?.duration || 0),
      status: ad ? "Ad playing" : blocked ? "Press Play on Mac" : ""
    };
  }

  function playlist() {
    const id = url().searchParams.get("list");
    if (location.pathname !== "/playlist" || !id || !listID.test(id)) return null;
    const shelf = Array.from(document.querySelectorAll("ytmusic-playlist-shelf-renderer"))
      .find(el => !el.closest("[hidden]") && el.getClientRects().length);
    if (!shelf) return null;
    const actual = shelf.getAttribute("playlist-id");
    if (actual && actual !== id && actual !== "VL" + id) return null;
    const root = shelf.closest("ytmusic-browse-response") || document;
    const title = text(root, "ytmusic-responsive-header-renderer .title, ytmusic-detail-header-renderer .title")
      || document.title.replace(/\s*-\s*YouTube Music$/, "");
    const tracks = Array.from(shelf.querySelectorAll("ytmusic-responsive-list-item-renderer:not([unplayable])"))
      .slice(0, 200).map(el => read(el)).filter(Boolean);
    return {id, title, tracks};
  }

  async function play() {
    const media = video();
    if (!media?.currentSrc) {
      const button = bar()?.querySelector("#play-pause-button");
      if (!button || button.disabled) return "Choose a song on Mac";
      button.click();
      return "";
    }
    try {
      await media.play();
      return "";
    } catch {
      blocked = true;
      return "Press Play on Mac";
    }
  }

  async function command({cmd, id, list, index, title, artist}) {
    if (cmd === "play") return play();
    if (cmd === "pause") {
      video()?.pause();
      return "";
    }
    if (cmd === "next" || cmd === "prev") {
      const button = bar()?.querySelector(cmd === "next" ? ".next-button" : ".previous-button");
      if (!button || button.hasAttribute("disabled")) return "Track unavailable";
      button.click();
      return "";
    }
    if (cmd !== "select") return "Unknown command";
    if (Number.isInteger(index)) {
      // Queue rows often omit links. Recheck the exact displayed row before clicking.
      const row = rows()[index];
      const item = read(row, true);
      if (!item || (id ? id !== item.id : title !== item.title || artist !== item.artist))
        return "Queue changed";
      if (row.hasAttribute("selected")) return play();
      // The app ignores clicks on the row or the button host, only this inner node plays.
      const button = row.querySelector("ytmusic-play-button-renderer .content-wrapper");
      if (!button) return "Track unavailable";
      button.click();
      return "";
    }
    if (!videoID.test(id) || (list && !listID.test(list))) return "Invalid selection";
    if (snapshot().track?.id === id && (!list || url().searchParams.get("list") === list)) return play();
    const target = new URL("/watch", "https://music.youtube.com");
    target.searchParams.set("v", id);
    if (list) target.searchParams.set("list", list);
    sessionStorage.setItem(pending, JSON.stringify({id, time: Date.now()}));
    location.assign(target.href);
    return "";
  }

  // Only a recent explicit selection can trigger playback after navigation.
  try {
    const target = JSON.parse(sessionStorage.getItem(pending));
    sessionStorage.removeItem(pending);
    if (target?.id && target.id === url().searchParams.get("v") && Date.now() - target.time < 15000) {
      const deadline = Date.now() + 8000;
      const ready = setInterval(() => {
        if (Date.now() > deadline || url().searchParams.get("v") !== target.id) clearInterval(ready);
        else if (video()?.readyState >= 1) {
          clearInterval(ready);
          if (video().paused) play();
        }
      }, 250);
    }
  } catch { /* Storage can be disabled. The app still handles watch links. */ }

  return {snapshot, playlist, command};
})();
