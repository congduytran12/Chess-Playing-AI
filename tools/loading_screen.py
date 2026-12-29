"""A loading screen for the web page, added after pygbag has written it (run by `npm run build`).

pygbag's page shows a plain green box "Loading, please wait ..." while the Python runtime and the game are fetched,
which takes several seconds the first time, and nothing on the page moves. This adds to that page, and only there:

  * CSS: the box becomes a card that stays centred when its text changes, with a bar that moves;
  * JS: the seconds spent so far under the card, in the language of the browser (Vietnamese or English, as the
    game's own texts), a hint to reload when it takes very long, and a line to click when the page only waits for
    a click. All of it goes away when pygbag hides the box, which is when the game starts.

The page is not told how much of the download is done, so the bar only moves: it is not a percentage, and the
screen does not pretend to know one. The 45 seconds after which the hint to reload appears is a judgement, not a
measured time.

    python3 tools/loading_screen.py game/build/web/index.html

Running it twice changes nothing the second time. A file that does not look like pygbag's page (no box, or no single
</head> and </body>) is left as it is, with a warning, and the build goes on.
"""
import sys

STYLE_ID = "loading-screen-style"
SCRIPT_ID = "loading-screen-script"

CSS = """
/* the loading screen: tools/loading_screen.py */
#infobox {
  left: 50% !important;  /* pygbag sets left and top in pixels once; this keeps the card centred as its text changes */
  top: 50% !important;
  transform: translate(-50%, -50%);
  box-sizing: border-box;
  width: max-content;  /* as wide as its text, up to max-width: left at 50% would otherwise leave it half the screen */
  min-width: 240px;
  max-width: 80vw;
  padding: 16px 28px 20px;
  text-align: center;
  font: 600 16px/1.4 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
  color: #f5f7fa;
  background: #1f2933;
  border-radius: 10px;
  box-shadow: 0 6px 24px rgba(0, 0, 0, .35);
}
#infobox::after {  /* a pseudo-element survives pygbag replacing the text of the box */
  content: "";
  display: block;
  height: 4px;
  margin-top: 14px;
  border-radius: 2px;
  background: linear-gradient(90deg, transparent, #7bd88f, transparent) -40% 0 / 40% 100% no-repeat, rgba(255, 255, 255, .18);
  animation: loading-screen-slide 1.2s ease-in-out infinite;
}
#infobox.waiting::after { display: none; }  /* the page waits for a click: nothing is being loaded */
@keyframes loading-screen-slide {
  from { background-position: -40% 0; }
  to { background-position: 140% 0; }
}
#loading-note {
  position: fixed;
  left: 50%;
  top: 60%;
  transform: translateX(-50%);
  z-index: 999998;
  box-sizing: border-box;
  width: max-content;
  max-width: min(80vw, 480px);
  padding: 6px 14px;
  text-align: center;
  font: 14px/1.4 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
  color: #f5f7fa;
  background: rgba(31, 41, 51, .85);
  border-radius: 14px;
}
@media (prefers-reduced-motion: reduce) {
  #infobox::after { animation: none; background: rgba(255, 255, 255, .18); }
}
"""

JS = """
(function () {
  var box = document.getElementById("infobox");
  if (!box) { return; }
  var vi = /^vi/i.test(navigator.language || "");
  var words = vi ? {
    box: "Đang tải, vui lòng chờ ...",
    loading: "Đang tải trò chơi… ",
    unit: " giây",
    slow: "Vẫn đang tải. Mạng chậm có thể mất lâu hơn: nếu không thấy gì thay đổi, hãy tải lại trang.",
    ready: "Nhấn hoặc chạm vào trang để bắt đầu."
  } : {
    box: "Loading, please wait ...",
    loading: "Loading the game… ",
    unit: " s",
    slow: "Still loading. A slow connection can take longer: if nothing changes, reload the page.",
    ready: "Click or tap the page to start."
  };
  if (vi && /^Loading, please wait/.test(box.textContent)) { box.textContent = words.box; }
  box.setAttribute("role", "status");
  var note = document.createElement("div");
  note.id = "loading-note";
  document.body.appendChild(note);
  var started = Date.now();
  var timer = 0;
  function tick() {
    if (!box.isConnected || box.style.display === "none") {  // pygbag hides the box when the game starts
      clearInterval(timer);
      if (note.parentNode) { note.parentNode.removeChild(note); }
      return;
    }
    var waiting = /click\\/touch/i.test(box.textContent);
    box.classList.toggle("waiting", waiting);
    var seconds = Math.floor((Date.now() - started) / 1000);
    note.textContent = waiting ? words.ready : (seconds >= 45 ? words.slow : words.loading + seconds + words.unit);
    note.style.top = Math.round(box.getBoundingClientRect().bottom + 10) + "px";
  }
  timer = setInterval(tick, 500);
  tick();
})();
"""


def patch(html):
    """The page with the loading screen added, or None when the page is not the one pygbag writes."""
    if STYLE_ID in html:
        return html  # already done
    if html.count("</head>") != 1 or html.count("</body>") != 1 or 'id="infobox"' not in html:
        return None
    html = html.replace("</head>", '<style id="%s">%s</style>\n</head>' % (STYLE_ID, CSS), 1)
    return html.replace("</body>", '<script id="%s">%s</script>\n</body>' % (SCRIPT_ID, JS), 1)


def main(argv):
    if len(argv) != 2:
        print("usage: python3 tools/loading_screen.py game/build/web/index.html", file=sys.stderr)
        return 2
    path = argv[1]
    try:
        with open(path, encoding="utf-8") as f:
            html = f.read()
    except OSError as error:
        print("loading screen not added: %s" % error, file=sys.stderr)
        return 0  # a missing screen is not a reason to fail the build
    patched = patch(html)
    if patched is None:
        print("loading screen not added: %s does not look like the page pygbag writes" % path, file=sys.stderr)
        return 0
    if patched != html:
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(patched)
        print("loading screen added to %s" % path)
    else:
        print("loading screen already in %s" % path)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
