"""Browser coverage of season files, mixed qualities, exports and cancellation."""
import os
import tempfile
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect, sync_playwright

from media_flow_regression_check import make_video, verify_saved

ROOT = Path(__file__).resolve().parent
ORIGIN = "https://lazyus.test"


def check_layout(page, width):
    page.set_viewport_size({"width": width, "height": 830})
    assert page.evaluate("""() => [document.body, document.querySelector('#mainModal'),
        document.querySelector('#modalList'), ...document.querySelectorAll('.season-row, .season-actions')]
        .every(el => el.scrollWidth <= el.clientWidth + 1)"""), width
    assert page.evaluate("""() => [...document.querySelectorAll(
        '#mainModal .btn-icon, #mainModal .close-modal')].filter(el => el.offsetWidth).every(el => {
            const b = el.getBoundingClientRect(), svg = el.querySelector('svg').getBoundingClientRect();
            return b.width === b.height && getComputedStyle(el).borderRadius === '50%' &&
              Math.abs((svg.left + svg.right) - (b.left + b.right)) < 1.5 &&
              Math.abs((svg.top + svg.bottom) - (b.top + b.bottom)) < 1.5;
        })"""), width


def run():
    with tempfile.TemporaryDirectory() as folder, sync_playwright() as pw:
        directory = Path(folder)
        make_video(directory)
        video = (directory / "film.mp4").read_bytes()
        browser = pw.chromium.launch()
        page = browser.new_page(accept_downloads=True)
        page.set_default_timeout(5500)
        errors, requests, held, saved, checked = [], [], [], [], []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("download", lambda d: saved.append(d))
        page.add_init_script("""Object.defineProperty(navigator, 'clipboard', {value: {
            writeText: async s => { window.copiedLinks = s }
        }})""")
        episodes = [{"episode": n, "name": f"Episode {n}", "url": f"https://akwam.ss/episode/{n}/example"}
                    for n in range(1, 7)]
        pause = False
        retry = False
        fail = False

        def respond(route):
            url = urlsplit(route.request.url)
            if url.hostname != "lazyus.test":
                return route.abort()
            if not url.path.startswith("/api/"):
                return route.fulfill(path=ROOT / (url.path[1:] or "index.html"))
            if url.path == "/api/episodes":
                return route.fulfill(json={"episodes": episodes})
            if url.path == "/api/download-options/akwam":
                n = int(urlsplit(route.request.post_data_json["url"]).path.split("/")[2])
                checked.append(n)
                if pause:
                    held.append(route)
                    return
                if n == 3 and not retry:
                    return route.fulfill(status=502, json={"detail": "Try later"})
                levels = {1: [480, 720, 1080], 2: [480, 1080], 3: [720],
                          4: [1080], 5: [720, 480], 6: [0]}[n]
                choices = [{"quality": f"{p}p" if p else "Original", "size": "483 MB",
                            "url": f"/api/akwam-stream?url=https://akwam.ss/download/{n}/file&quality={p}"}
                           for p in levels]
                if n == 2:
                    choices.append({"quality": "720p", "url": "https://publisher.example/download-page"})
                return route.fulfill(json={"qualities": choices})
            if url.path == "/api/akwam-stream":
                params = parse_qs(url.query)
                requests.append((params["download"][0], params["quality"][0]))
                if fail:
                    return route.fulfill(status=502, json={"detail": "This file is unavailable."})
                return route.fulfill(body=video, content_type="video/mp4",
                                     headers={"Content-Disposition": 'attachment; filename="saved.mp4"'})
            return route.fulfill(status=404, json={})

        page.route("**/*", respond)
        page.goto(ORIGIN)
        expect(page.locator(".pick")).to_have_count(34)
        assert page.locator(".pick > .provider-badge").count() == page.locator(".pick").count()
        expect(page.locator(".feature .provider-badge")).to_have_text("Akwam")
        page.get_by_role("button", name="Open Severance", exact=True).click()
        expect(page.locator(".episode-item")).to_have_count(6)
        page.get_by_role("button", name="Download season").click()
        expect(page.locator(".season-progress")).to_contain_text("5 of 6 available")
        expect(page.locator(".season-row")).to_have_count(6)
        expect(page.locator(".season-row.file-missing")).to_contain_text("Episode 3")
        expect(page.locator(".season-row.file-missing input")).to_be_disabled()
        expect(page.locator(".season-row").nth(1)).to_contain_text("No 720p")
        expect(page.locator(".season-row").nth(1)).to_contain_text("1080p · 480p")
        expect(page.get_by_label("Episode 2 quality")).to_have_value("480p")
        expect(page.get_by_label("Episode 4 quality")).to_have_value("1080p")
        expect(page.locator(".selection-count")).to_have_text("5 selected · 3 at a different quality")
        assert not requests
        for width in (320, 375, 390, 768, 1440):
            check_layout(page, width)
            if output := os.environ.get("SCREENSHOT_DIR"):
                page.screenshot(path=Path(output) / f"mixed-season-{width}.png")
        if axe := os.environ.get("AXE_JS"):
            page.add_script_tag(path=axe)
            issues = page.evaluate("""async () => (await axe.run('#mainModal')).violations
              .map(v => [v.id, v.impact, v.nodes[0]?.target])""")
            print("Season accessibility", issues)
            assert not [v for v in issues if v[1] in ("critical", "serious")], issues
        preference = page.get_by_label("Preferred quality")
        preference.select_option("best")
        expect(page.get_by_label("Episode 1 quality")).to_have_value("1080p")
        preference.select_option("720p")
        page.get_by_label("Episode 2 quality").select_option("1080p")
        retry = True
        page.get_by_role("button", name="Retry missing").click()
        expect(page.locator(".season-progress")).to_contain_text("6 of 6 available")
        assert sorted(checked) == [1, 2, 3, 3, 4, 5, 6], checked
        expect(page.get_by_label("Episode 2 quality")).to_have_value("1080p")
        page.get_by_label("Select all").uncheck()
        expect(page.locator(".download-selected")).to_be_disabled()
        page.get_by_label("From", exact=True).select_option(label="2")
        page.get_by_label("To", exact=True).select_option(label="4")
        expect(page.locator(".selection-count")).to_contain_text("3 selected")
        page.locator(".season-row").nth(3).locator("input").uncheck()
        page.get_by_role("button", name="Copy links").click()
        copied = page.evaluate("window.copiedLinks").splitlines()
        assert len(copied) == 2 and all(s.startswith(ORIGIN + "/api/akwam-stream?") for s in copied)
        assert [parse_qs(urlsplit(s).query)["download"][0] for s in copied] == [
            "Severance - E02 - 1080p", "Severance - E03 - 720p"]
        with page.expect_download() as event:
            page.get_by_role("button", name="Save TXT").click()
        assert event.value.path().read_text().splitlines() == copied
        assert not requests
        page.locator(".download-selected").click()
        expect(page.locator(".season-footer .file-message")).to_contain_text("Requested 2 of 2")
        expect(page.locator(".stop-downloads")).to_be_hidden()
        page.wait_for_function("() => document.querySelectorAll('iframe[title=\"Video download\"]').length >= 2")
        if len(saved) < 3:
            page.wait_for_event("download")
        assert len(saved) == 3
        assert requests == [("Severance - E02 - 1080p", "1080"), ("Severance - E03 - 720p", "720")]
        for item in saved[1:]:
            assert item.failure() is None
            verify_saved(item.path())
        assert len(page.context.pages) == 1
        fail = True
        row = page.locator(".season-row").first
        row.get_by_role("button").click()
        expect(row.locator(".file-message")).to_have_text("This file is unavailable.")
        fail = False
        page.get_by_label("Select all").check()
        with page.expect_download():
            page.locator(".download-selected").click()
        page.locator(".stop-downloads").click()
        expect(page.locator(".season-footer .file-message")).to_contain_text("Queue stopped")
        page.get_by_role("button", name="Go back", exact=True).click()
        expect(page.locator(".episode-item")).to_have_count(6)
        pause = True
        with page.expect_request("**/api/download-options/akwam"):
            page.get_by_role("button", name="Download season").click()
        expect(page.locator(".season-row small").filter(has_text="Checking…")).to_have_count(3)
        page.keyboard.press("Escape")
        for pending in held:
            pending.abort()
        page.wait_for_timeout(1400)
        assert len(held) == 3 and len(requests) == 4, (len(held), requests)
        assert not page.locator(".season-files").count() and not errors, errors
        browser.close()
        print("Mixed qualities, partial failure, retry, range, links, TXT, video queue and cancellation OK")


if __name__ == "__main__":
    run()
