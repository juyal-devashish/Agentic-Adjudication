"""Record a role's scenes in the demo with Playwright, paced by the narration.

A scene is one recording in a fixed-size window. It is a list of beats: one caption (one or
two sentences) and the actions shown while it is spoken. While the sentence plays, the
pointer moves to the target and outlines it; a click comes when the sentence ends; then a
pause follows. Each beat's start is logged, so the sound and the captions are placed
exactly where the picture is. Every target and every dialog is checked to lie wholly
inside the window when it is acted on, so nothing shown is cut off.
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from playwright.sync_api import Browser, Locator, Page, sync_playwright

from scripts.videos import speech
from scripts.videos.stage import PASSWORD, STUDY, USERS, Demo

WIDTH, HEIGHT = 1440, 900  # the app's window: every recording is exactly this size
SETTLE_MS = 500  # after a click, before the next sentence

POINTER = """
(() => {
  if (window.__ptr) return;
  const mk = (css) => { const d = document.createElement('div'); d.style.cssText = css;
    document.documentElement.appendChild(d); return d; };
  const ptr = mk('position:fixed;left:720px;top:450px;width:22px;height:22px;'
    + 'margin:-11px 0 0 -11px;border-radius:50%;background:rgba(230,57,70,.35);'
    + 'border:3px solid #e63946;z-index:2147483647;pointer-events:none;'
    + 'transition:left .6s ease,top .6s ease;');
  const ring = mk('position:fixed;display:none;border:3px solid #e63946;border-radius:8px;'
    + 'z-index:2147483646;pointer-events:none;box-shadow:0 0 0 4px rgba(230,57,70,.18);');
  window.__ptr = (x, y) => { ptr.style.left = x + 'px'; ptr.style.top = y + 'px'; };
  window.__ring = (x, y, w, h) => { Object.assign(ring.style, {display: 'block',
    left: (x - 5) + 'px', top: (y - 5) + 'px', width: (w + 10) + 'px', height: (h + 10) + 'px'}); };
  window.__unring = () => { ring.style.display = 'none'; };
})();
"""


class CutOff(Exception):
    """Something shown would not fit wholly in the window."""


@dataclass
class Screen:
    page: Page
    demo: Demo | None = None
    checks: list[str] = field(default_factory=list)  # what was checked to be in view
    wide: list[str] = field(default_factory=list)  # pages wider than the window

    def pointer(self) -> None:
        self.page.evaluate(POINTER)

    def in_view(self, loc: Locator, what: str) -> None:
        loc.scroll_into_view_if_needed()
        self.page.wait_for_timeout(150)
        box = loc.bounding_box()
        if box is None:
            raise CutOff(f"{what}: not visible")
        inside = (
            box["x"] >= 0
            and box["y"] >= 0
            and box["x"] + box["width"] <= WIDTH
            and box["y"] + min(box["height"], HEIGHT) <= HEIGHT
        )
        if not inside:
            raise CutOff(f"{what}: {box} is outside the {WIDTH}x{HEIGHT} window")
        self.checks.append(what)
        dialog = self.page.get_by_role("dialog")
        if dialog.count():
            d = dialog.last.bounding_box()
            if d and (d["y"] < 0 or d["y"] + d["height"] > HEIGHT or d["x"] + d["width"] > WIDTH):
                raise CutOff(f"a dialog is outside the window: {d}")
        if self.page.evaluate("document.documentElement.scrollWidth > window.innerWidth + 1"):
            self.wide.append(self.page.url)

    def point(self, loc: Locator, what: str) -> None:
        self.pointer()
        self.in_view(loc, what)
        box = loc.bounding_box()
        assert box is not None
        self.page.evaluate(f"window.__ring({box['x']},{box['y']},{box['width']},{box['height']})")
        self.page.evaluate(
            f"window.__ptr({box['x'] + min(box['width'] / 2, 40)},{box['y'] + box['height'] / 2})"
        )

    def unring(self) -> None:
        self.page.evaluate("window.__unring && window.__unring()")

    def settle(self) -> None:
        try:
            self.page.wait_for_load_state("networkidle", timeout=10_000)
        except Exception:  # noqa: BLE001, S110 - a busy page still shows what it shows
            pass
        self.page.wait_for_timeout(SETTLE_MS)


# -- actions: `during` runs while the sentence plays, `end` when it has been said --------


@dataclass
class Action:
    desc: str  # for the written script
    during: Callable[[Screen], None] | None = None
    end: Callable[[Screen], None] | None = None


def _find(s: Screen, target: Callable[[Page], Locator]) -> Locator:
    loc = target(s.page).first
    loc.wait_for(state="visible", timeout=60_000)
    return loc


def click(desc: str, target: Callable[[Page], Locator]) -> Action:
    held: dict[str, Locator] = {}

    def during(s: Screen) -> None:
        held["loc"] = _find(s, target)
        s.point(held["loc"], desc)

    def end(s: Screen) -> None:
        s.unring()
        held["loc"].click()
        s.settle()

    return Action(f"Click {desc}", during, end)


def button(name: str, *, dialog: bool = False, exact: bool = True) -> Action:
    def target(p: Page) -> Locator:
        scope = p.get_by_role("dialog").last if dialog else p
        return scope.get_by_role("button", name=name, exact=exact)

    return click(f"**{name}**" + (" in the window" if dialog else ""), target)


def link(name: str) -> Action:
    return click(f"**{name}**", lambda p: p.get_by_role("link", name=name, exact=True))


def words(text: str) -> Action:
    """Click the element that shows exactly these words (a person on the sign-in page)."""
    return click(f"**{text}**", lambda p: p.get_by_text(text, exact=True))


def study(name: str) -> Action:
    """The button on a study's card on *Your studies*: *Back to work in this study* for the
    study already chosen (the first one, on signing in), *Work in this study* for the others."""
    return click(
        f"**Back to work in this study** under *{name}*",
        lambda p: p.get_by_role("article", name=name).get_by_role(
            "button", name=re.compile("work in this study", re.I)
        ),
    )


def in_row(row: str, name: str) -> Action:
    """Click the button or link `name` on the row that mentions `row`."""

    def target(p: Page) -> Locator:
        control = p.get_by_role("button", name=name).or_(p.get_by_role("link", name=name))
        return (
            p.locator("tr, li")
            .filter(has_text=row)
            .filter(has=control)
            .last.locator("button, a")
            .filter(has_text=name)
        )

    return click(f"**{name}** next to *{row}*", target)


def tab(name: str) -> Action:
    return click(f"the **{name}** tab", lambda p: p.get_by_role("tab", name=name, exact=True))


def open_task(words: str) -> Action:
    """The Open button on the task whose text contains `words`."""

    def target(p: Page) -> Locator:
        row = (
            p.locator("li, tr, article, div")
            .filter(has_text=words)
            .filter(has=p.get_by_role("button", name="Open"))
        )
        return row.last.get_by_role("button", name="Open")

    return click(f"**Open** on *{words}*", target)


def type_in(
    label: str, text: str, *, dialog: bool = False, shown: str | None = None, exact: bool = True
) -> Action:
    def during(s: Screen) -> None:
        scope = s.page.get_by_role("dialog").last if dialog else s.page
        loc = scope.get_by_label(label, exact=exact).first
        loc.wait_for(state="visible", timeout=60_000)
        s.point(loc, label)
        loc.click()
        loc.press_sequentially(text, delay=60)
        s.unring()

    return Action(f"Type {shown or text!r} in **{label}**", during)


def choose(question: str, option: str) -> Action:
    """Pick an answer to a question shown as a row of options."""
    return click(
        f"*{option}* for *{question}*",
        lambda p: p.get_by_role("radiogroup", name=question).get_by_role(
            "radio", name=option, exact=True
        ),
    )


def option(label: str | re.Pattern[str], desc: str) -> Action:
    """Pick a single option by its label (a decision, a checkbox)."""
    return click(desc, lambda p: p.get_by_label(label))


def date_in(label: str, iso: str, shown: str) -> Action:
    def during(s: Screen) -> None:
        loc = s.page.get_by_label(label, exact=False).first
        loc.wait_for(state="visible", timeout=60_000)
        s.point(loc, label)
        loc.fill(iso)
        s.unring()

    return Action(f"Enter {shown} in **{label}**", during)


def select(label: str, choice: str | None = None, *, dialog: bool = False) -> Action:
    """Open a drop-down by its label and pick `choice` (its first option if None)."""
    held: dict[str, Locator] = {}

    def during(s: Screen) -> None:
        scope = s.page.get_by_role("dialog").last if dialog else s.page
        opts = s.page.get_by_role("option")
        if not opts.first.is_visible():  # a multi-select stays open after its first pick
            box = scope.get_by_role("textbox", name=label).or_(scope.get_by_placeholder(label))
            box = box.first
            box.wait_for(state="visible", timeout=60_000)
            s.point(box, label)
            box.click()
            s.page.wait_for_timeout(400)
        held["opt"] = (opts.filter(has_text=choice) if choice else opts).first
        s.point(held["opt"], choice or "the first option")

    def end(s: Screen) -> None:
        s.unring()
        held["opt"].click()
        s.settle()

    return Action(f"Choose *{choice or 'the first option'}* in **{label}**", during, end)


def upload(folder: str, desc: str) -> Action:
    """Choose every file of a sample folder (under the demo folder) in the upload area, as a
    drop would."""

    def during(s: Screen) -> None:
        zone = _find(s, lambda p: p.get_by_text("Drop the documents here", exact=False))
        s.point(zone, "the upload area")

    def end(s: Screen) -> None:
        s.unring()
        assert s.demo is not None
        files = sorted(str(f) for f in (s.demo.root / folder).iterdir() if f.is_file())
        s.page.locator("input[type=file]").first.set_input_files(files)
        s.settle()

    return Action(f"Drop {desc} on the upload area", during, end)


def show(desc: str, target: Callable[[Page], Locator]) -> Action:
    """Scroll to something and outline it while it is described."""

    def during(s: Screen) -> None:
        s.point(_find(s, target), desc)

    return Action(f"Show {desc}", during, lambda s: s.unring())


def heading(name: str) -> Action:
    return show(f"*{name}*", lambda p: p.get_by_role("heading", name=name, exact=True))


def text(words: str) -> Action:
    return show(f"*{words}*", lambda p: p.get_by_text(words, exact=False))


def sign(button_name: str) -> list[Action]:
    """Open the signature window, type the password, sign."""
    return [
        button(button_name),
        # the window's field reads "Password for <the signer>"
        type_in("Password", PASSWORD, dialog=True, shown="demo", exact=False),
        click(
            f"**{button_name}** in the window",
            lambda p: p.get_by_role("dialog").last.get_by_role("button", name=button_name),
        ),
    ]


@dataclass
class Beat:
    says: str  # the caption, as written; the voice gets speech.spoken()
    do: list[Action] = field(default_factory=list)


@dataclass
class Scene:
    title: str
    person: str | None  # signed in as; None: the sign-in page
    start: str  # the page the recording opens on
    beats: list[Beat]
    before: Callable[[Demo], None] | None = None  # off camera, before the recording


@dataclass
class Take:
    """One recorded scene: its video and where each beat starts in it."""

    scene: Scene
    video: Path
    trim: float  # seconds of blank start to cut
    starts: list[float]  # each beat's start, from the trimmed start
    clips: list[tuple[Path, float]]
    length: float  # seconds, from the trimmed start
    checks: list[str]
    wide: list[str]
    wall: float  # seconds from the page's creation to its close


CLOCK = (
    "<div id=t style='font:bold 200px monospace;padding:120px'>0.0</div><script>"
    "const s=performance.now();setInterval(()=>{document.getElementById('t').textContent="
    "((performance.now()-s)/1000).toFixed(1)},40)</script>"
)


def sync_check(browser: Browser, folder: Path) -> float:
    """Record a page showing its own clock and read it back at known times: how far the
    recording's timeline is from the wall clock the narration is placed by (seconds)."""
    import subprocess  # noqa: S404, PLC0415 - ffmpeg with fixed arguments

    import pytesseract  # noqa: PLC0415
    from PIL import Image  # noqa: PLC0415

    folder.mkdir(parents=True, exist_ok=True)
    ctx = browser.new_context(
        viewport={"width": WIDTH, "height": HEIGHT},
        record_video_dir=str(folder),
        record_video_size={"width": WIDTH, "height": HEIGHT},
    )
    page = ctx.new_page()
    born = time.monotonic()
    page.set_content(CLOCK)
    shown_at = time.monotonic() - born
    page.wait_for_timeout(8000)
    video = page.video
    assert video is not None
    page.close()
    path = video.path()
    ctx.close()
    worst = 0.0
    for t in (2.0, 6.0):
        png = folder / f"clock{t:.0f}.png"
        cmd = ["ffmpeg", "-v", "error", "-y", "-ss", str(t), "-i", str(path), "-frames:v", "1"]
        subprocess.run([*cmd, str(png)], check=True)  # noqa: S603
        read = pytesseract.image_to_string(Image.open(png).convert("L"), config="--psm 7")
        m = re.search(r"\d+\.\d", read)
        if not m:
            raise RuntimeError(f"could not read the clock at {t} s: {read!r}")
        worst = max(worst, abs(float(m[0]) + shown_at - t))
    return worst


def record(demo: Demo, scenes: list[Scene], out: Path) -> tuple[list[Take], float]:
    takes: list[Take] = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(timeout=600_000)
        try:
            offset = sync_check(browser, out / "sync")
            for i, scene in enumerate(scenes, start=1):
                if scene.before:
                    scene.before(demo)
                takes.append(_take(demo, browser, scene, out / f"scene{i:02d}"))
        finally:
            browser.close()
    return takes, offset


def _take(demo: Demo, browser: Browser, scene: Scene, folder: Path) -> Take:
    folder.mkdir(parents=True, exist_ok=True)
    clips = [(folder / f"beat{j:02d}.aiff", 0.0) for j in range(len(scene.beats))]
    clips = [(p, speech.render(b.says, p)) for (p, _), b in zip(clips, scene.beats, strict=True)]
    ctx = browser.new_context(
        viewport={"width": WIDTH, "height": HEIGHT},
        device_scale_factor=1,
        record_video_dir=str(folder),
        record_video_size={"width": WIDTH, "height": HEIGHT},
        accept_downloads=True,
    )
    ctx.add_init_script(POINTER)
    if scene.person:
        ok = ctx.request.post(
            f"{demo.base}/api/session", data={"user_id": USERS[scene.person], "password": PASSWORD}
        )
        assert ok.ok, ok.text()
        ctx.request.post(f"{demo.base}/api/studies/{STUDY}/open")
    page = ctx.new_page()
    born = time.monotonic()
    page.goto(demo.base + scene.start)
    s = Screen(page, demo)
    s.settle()
    s.pointer()
    page.wait_for_timeout(300)
    ready = time.monotonic()
    starts: list[float] = []
    for beat, (_clip, secs) in zip(scene.beats, clips, strict=True):
        t0 = time.monotonic()
        starts.append(t0 - ready)
        # in order; only the last action's click waits for the sentence to be said
        for k, a in enumerate(beat.do):
            if a.during:
                a.during(s)
            last = k == len(beat.do) - 1
            if last:
                left = secs - (time.monotonic() - t0)
                if left > 0:
                    page.wait_for_timeout(left * 1000)
            if a.end:
                if not last:
                    page.wait_for_timeout(500)
                a.end(s)
        if not beat.do:
            page.wait_for_timeout(secs * 1000)
        page.wait_for_timeout(speech.PAUSE_MS)
    page.wait_for_timeout(600)
    length = time.monotonic() - ready
    video = page.video
    assert video is not None
    page.close()
    wall = time.monotonic() - born
    ctx.close()
    return Take(
        scene, Path(video.path()), ready - born, starts, clips, length, s.checks, s.wide, wall
    )
