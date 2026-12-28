"""Optional real browser smoke test. Run after uv sync and npm run build.

Requires Playwright in the Python environment used to run this script, a Chromium
executable/browser installation, and FFmpeg, FFprobe, MKVMerge on PATH.
"""
from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--chromium", help="Optional explicit Chromium executable")
    parser.add_argument("--screenshots", type=Path, help="Optional directory for local screenshots")
    args = parser.parse_args()
    repo = Path(__file__).resolve().parents[1]
    launcher = repo / ".venv" / ("Scripts/batchmuxer-server.exe" if os.name == "nt" else "bin/batchmuxer-server")
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory).resolve()
        media = root / "media"
        media.mkdir()
        source = media / "Demo.mkv"
        subprocess.run(["ffmpeg","-hide_banner","-loglevel","error","-f","lavfi","-i","color=c=black:s=64x48:r=5",
                        "-f","lavfi","-i","anullsrc=r=48000:cl=mono","-t","0.8","-c:v","ffv1","-c:a","pcm_s16le",
                        "-metadata:s:a:0","language=eng",str(source)],check=True,timeout=20)
        before = source.read_bytes()
        with socket.socket() as sock:
            sock.bind(("127.0.0.1",0))
            port = sock.getsockname()[1]
        url = f"http://127.0.0.1:{port}"
        token = "local-test-token-123456"
        env = {**os.environ, "BATCHMUXER_TOKEN":token, "BATCHMUXER_ROOTS":str(media), "BATCHMUXER_DATA_DIR":str(root/"state"),
               "BATCHMUXER_FRONTEND":str(repo/"apps/frontend/dist")}
        errors = []
        with (root/"service.log").open("wb") as log:
            process = subprocess.Popen([str(launcher),"--port",str(port)],env=env,stdout=log,stderr=subprocess.STDOUT)
            try:
                for _ in range(80):
                    try:
                        urllib.request.urlopen(url+"/health",timeout=.5).close()
                        break
                    except OSError:
                        time.sleep(.2)
                else:
                    raise RuntimeError("service failed to start")
                with sync_playwright() as p:
                    launch = {"headless":True,"args":["--disable-dev-shm-usage"]}
                    if args.chromium:
                        launch["executable_path"]=args.chromium
                    browser=p.chromium.launch(**launch)
                    page=browser.new_page(viewport={"width":1440,"height":1000})
                    page.on("pageerror",lambda err:errors.append(str(err)))
                    def screenshot(name):
                        if args.screenshots:
                            args.screenshots.mkdir(parents=True,exist_ok=True)
                            page.screenshot(path=args.screenshots/f"{name}.png",full_page=True)
                    page.goto(url+"/")
                    expect(page.get_by_role("heading",name="Connect to your workspace")).to_be_visible()
                    page.get_by_label("Access token").fill(token)
                    page.get_by_role("button",name="Connect",exact=True).click()
                    expect(page.get_by_role("heading",name="Home / Sessions")).to_be_visible(timeout=15000)
                    page.get_by_role("navigation",name="Workspaces").get_by_role("button",name="Sources",exact=True).click()
                    page.get_by_label("Session name").fill("Demo")
                    page.get_by_role("button",name="Movie",exact=True).click()
                    page.get_by_label("Media paths").fill(str(source))
                    page.get_by_role("button",name="Inspect & match").click()
                    expect(page.get_by_role("button",name="Select tracks")).to_be_visible(timeout=15000)
                    screenshot("sources")
                    page.get_by_role("button",name="Select tracks").click()
                    expect(page.get_by_role("heading",name="Multiplexer")).to_be_visible()
                    page.get_by_role("button",name="#1",exact=True).click()
                    page.get_by_label("Audio action for stream 1").select_option("opus")
                    screenshot("tracks")
                    page.get_by_role("button",name="Save reference template").click()
                    expect(page.get_by_text("Reference template saved.")).to_be_visible(timeout=15000)
                    page.get_by_role("button",name="Resolve batch selection").click()
                    expect(page.get_by_text("Ready to plan",exact=True)).to_be_visible(timeout=15000)
                    page.get_by_role("button",name="Configure outputs").click()
                    page.get_by_role("button",name="Generate reviewable plan").click()
                    expect(page.get_by_role("heading",name="Review exact plan")).to_be_visible(timeout=15000)
                    page.get_by_text("I reviewed the exact output paths and track choices in this plan.").click()
                    page.get_by_role("button",name="Approve exact plan").click()
                    expect(page.get_by_role("button",name="Enqueue approved jobs")).to_be_visible(timeout=15000)
                    screenshot("plan")
                    page.get_by_role("button",name="Enqueue approved jobs").click()
                    expect(page.get_by_role("heading",name="Queue",exact=True)).to_be_visible(timeout=15000)
                    try:
                        expect(page.get_by_text("succeeded",exact=True)).to_be_visible(timeout=30000)
                    except Exception:
                        print(page.locator("body").inner_text())
                        screenshot("queue-failed")
                        raise
                    screenshot("queue")
                    out=media/"outputs"/"Demo.mkv"
                    assert out.is_file()
                    raw=json.loads(subprocess.check_output(["ffprobe","-v","error","-show_streams","-show_format","-of","json",str(out)]))
                    assert [s["codec_name"] for s in raw["streams"]]==["ffv1","opus"],raw
                    assert raw["format"]["tags"]["title"]=="Demo"
                    assert source.read_bytes()==before
                    page.get_by_role("button",name="View log").click()
                    expect(page.get_by_role("dialog",name="Job log")).to_be_visible()
                    page.get_by_role("button",name="Close log").click()
                    page.set_viewport_size({"width":390,"height":844})
                    screenshot("mobile")
                    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth+1"),"mobile horizontal overflow"
                    assert not errors,errors
                    browser.close()
                print("Browser full workflow passed: real video copy, Opus encode, MKVMerge publication, logs and responsive queue.")
            finally:
                process.terminate()
                try: process.wait(timeout=45)
                except subprocess.TimeoutExpired:
                    process.kill();process.wait()
                if process.returncode not in (0,-15):
                    print((root/"service.log").read_text(errors="replace"))

if __name__ == "__main__":
    main()
