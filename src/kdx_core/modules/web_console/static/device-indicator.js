// A red dot while a page uses the camera, the microphone, the screen or the location - like
// the dot a phone shows. The daemon allows a device only when a module asked for it in its
// manifest ([ui] permissions); the browser still asks the person first. This script watches
// a window (the console, an embed frame of the same origin, or an app page that includes
// <script src="/ui/device-indicator.js">) and draws one dot in the top window listing what is
// in use; a click stops every device at once.
(function () {
  "use strict";
  const top = (() => { try { return window.top.document ? window.top : window; } catch (_) { return window; } })();
  const state = top.__kdxDevices || (top.__kdxDevices = { tracks: new Set(), watches: new Set(), dot: null });
  const say = (text) => (typeof top.t === "function" ? top.t(text) : text);
  const NAMES = { audio: "microphone", video: "camera", screen: "screen", location: "location" };

  function live() {
    const kinds = new Set();
    state.tracks.forEach((entry) => { if (entry.track.readyState === "live") kinds.add(entry.kind); else state.tracks.delete(entry); });
    if (state.watches.size) kinds.add("location");
    return [...kinds];
  }

  function draw() {
    const kinds = live();
    const doc = top.document;
    if (!kinds.length) { if (state.dot) { state.dot.remove(); state.dot = null; } return; }
    if (!state.dot) {
      const dot = doc.createElement("button");
      dot.type = "button";
      dot.className = "kdx-device-dot";
      dot.setAttribute("aria-live", "polite");
      Object.assign(dot.style, { position: "fixed", top: "8px", right: "8px", zIndex: "2147483647", display: "flex", alignItems: "center", gap: "6px", padding: "4px 10px", borderRadius: "999px", border: "0", background: "rgba(20,20,20,.85)", color: "#fff", font: "12px system-ui, sans-serif", cursor: "pointer" });
      dot.addEventListener("click", stopAll);
      doc.body.appendChild(dot);
      state.dot = dot;
    }
    const label = kinds.map((kind) => say(NAMES[kind])).join(", ");
    state.dot.textContent = "";
    const light = doc.createElement("span");
    Object.assign(light.style, { width: "8px", height: "8px", borderRadius: "50%", background: "#e5484d", boxShadow: "0 0 6px #e5484d" });
    state.dot.append(light, doc.createTextNode(`${say("in use")}: ${label}`));
    state.dot.title = say("Click to stop");
  }

  function stopAll() {
    state.tracks.forEach((entry) => entry.track.stop());
    state.watches.forEach((stop) => stop());
    state.tracks.clear(); state.watches.clear();
    draw();
  }

  function track(stream, screen) {
    stream.getTracks().forEach((item) => {
      const entry = { track: item, kind: screen ? "screen" : item.kind };
      state.tracks.add(entry);
      item.addEventListener("ended", draw);
      const stop = item.stop.bind(item);
      item.stop = () => { stop(); draw(); };
    });
    draw();
    return stream;
  }

  function watch(win) {
    if (!win || win.__kdxDevicesWatched) return;
    win.__kdxDevicesWatched = true;
    const media = win.navigator && win.navigator.mediaDevices;
    if (media && media.getUserMedia) {
      const ask = media.getUserMedia.bind(media);
      media.getUserMedia = (wanted) => ask(wanted).then((stream) => track(stream, false));
    }
    if (media && media.getDisplayMedia) {
      const share = media.getDisplayMedia.bind(media);
      media.getDisplayMedia = (wanted) => share(wanted).then((stream) => track(stream, true));
    }
    const geo = win.navigator && win.navigator.geolocation;
    if (geo && geo.watchPosition) {
      const follow = geo.watchPosition.bind(geo);
      const clear = geo.clearWatch.bind(geo);
      geo.watchPosition = (...args) => {
        const id = follow(...args);
        const stop = () => { clear(id); state.watches.delete(stop); draw(); };
        state.watches.add(stop);
        draw();
        return id;
      };
    }
    win.addEventListener("pagehide", () => setTimeout(draw, 0));
  }

  top.kdxDevices = { watch, stopAll, inUse: live };
  watch(window);
  if (window !== top) watch(top);
})();
