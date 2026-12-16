"""Disposable GitHub runner only. No external HA URL, credentials or phone."""

import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import time
from urllib.parse import parse_qs, urlparse

import requests
from playwright.sync_api import expect, sync_playwright


assert os.environ.get("GITHUB_ACTIONS") == "true"
version, scenario = sys.argv[1:]
assert version == "2026.11.3" and scenario == "marketplace"
name = "tracker-" + secrets.token_hex(6)
client = requests.Session()
client.trust_env = False
link = ("https://my.home-assistant.io/redirect/marketplace_repository/"
        "?owner=DaFern&repository=ha-contraction-tracker&category=integration")

# Replace only the interactive GitHub device grant with the CI job credential.
# The Marketplace, directory discovery, GitHub reads and installer are real.
bootstrap = """
import aiogithubapi, asyncio, os, runpy, sys
from types import SimpleNamespace as Obj
access = os.environ.pop("CI_PUBLIC_READ")
async def register(self):
    return Obj(data=Obj(device_code="fixture", user_code="fixture", interval=1))
async def activation(self, **kwargs):
    await asyncio.sleep(1)
    return Obj(data=Obj(access_token=access))
aiogithubapi.GitHubDeviceAPI.register = register
aiogithubapi.GitHubDeviceAPI.activation = activation
sys.argv = ["homeassistant", "--config", "/config"]
runpy.run_module("homeassistant", run_name="__main__", alter_sys=True)
"""


def docker(*args):
    return subprocess.check_output(["docker", *args], text=True).strip()


def wait_until(fn, label, timeout=90):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            value = fn()
            if value:
                return value
        except requests.ConnectionError:
            pass
        time.sleep(0.5)
    raise AssertionError(f"Timed out: {label}")


def api(path, data=None):
    response = client.request("GET" if data is None else "POST", base + path,
                              json=data, timeout=30, allow_redirects=False)
    assert response.ok, (path, response.status_code)
    return response.json()


def onboard():
    wait_until(lambda: client.get(base + "/api/onboarding", timeout=5).ok, "onboarding")
    code = api("/api/onboarding/users", {
        "name": "Synthetic", "username": "synthetic", "language": "en",
        "password": secrets.token_urlsafe(32), "client_id": base + "/",
    })["auth_code"]
    auth = client.post(base + "/auth/token", data={
        "grant_type": "authorization_code", "code": code, "client_id": base + "/",
    }, timeout=15).json()
    client.headers["Authorization"] = "Bearer " + auth["access_token"]
    auth.update(hassUrl=base, clientId=base + "/",
                expires=(time.time() + auth["expires_in"]) * 1000)
    api("/api/onboarding/core_config", {})
    api("/api/onboarding/analytics", {})
    api("/api/onboarding/integration", {"client_id": base + "/", "redirect_uri": base + "/"})
    assert api("/api/config")["version"] == version
    wait_until(lambda: "marketplace" in api("/api/config")["components"], "Marketplace startup")
    wait_until(lambda: any(e["domain"] == "marketplace" and e["state"] == "loaded"
                           for e in api("/api/config/config_entries/entry")), "Marketplace entry")
    return auth


def session():
    matches = [s for s in api("/api/states") if s["attributes"].get("contraction_tracker")]
    if not matches:
        return None
    assert len(matches) == 1
    attrs = matches[0]["attributes"]
    assert attrs["notifications_enabled"] is False
    return attrs


def current():
    attrs = session()
    assert attrs["entry_id"] == entry
    return attrs["current"]


def marketplace(browser):
    context = browser.new_context(storage_state={"cookies": [], "origins": [{
        "origin": base, "localStorage": [{"name": "hassTokens", "value": json.dumps(auth)}],
    }, {
        "origin": "https://my.home-assistant.io",
        "localStorage": [{"name": "hassUrl", "value": base}],
    }]}, service_workers="block")
    page = context.new_page()
    page.set_default_timeout(35000)
    response = page.goto(link, wait_until="domcontentloaded")
    print("My Home Assistant:", response.status, page.title())
    target = page.locator('a[href*="_my_redirect/"]').first.get_attribute("href")
    print("Generated redirect path:", urlparse(target).path)
    assert target.split("?")[0] in {
        base + "/_my_redirect/marketplace_repository", base + "/_my_redirect/hacs_repository"
    }
    assert parse_qs(urlparse(target).query) == parse_qs(urlparse(link).query)
    print("PASS: official My link produces the correct Marketplace redirect")
    page.goto(target)
    page.locator("ha-marketplace-warning ha-checkbox").click()
    page.locator('ha-marketplace-warning ha-button[slot="primaryAction"]').click()
    page.get_by_text("Connect GitHub", exact=True).first.wait_for()
    print("PASS: disconnected GitHub prompt")
    page.get_by_text("Continue", exact=True).last.click()
    wait_until(lambda: page.evaluate("""async () => {
        const hass = document.querySelector("home-assistant").hass;
        try { return (await hass.callWS({type:"marketplace/info"})).github_connected === true; }
        catch { return false; }
    }"""), "Marketplace entry reload after GitHub grant", 30)
    print("PASS: connected using read-only CI grant")
    page.goto(target)
    page.get_by_text("Add custom repository", exact=True).first.wait_for()
    page.get_by_text("Add", exact=True).last.click()
    print("PASS: added custom repository via My link")
    page.locator("ha-marketplace-repository-dashboard ha-button").filter(has_text="Install").first.click()
    dialog = page.locator("dialog-marketplace-install")
    expect(dialog).to_contain_text("0.5.0", timeout=20000)
    dialog.locator('ha-button[slot="primaryAction"]').click()
    page.get_by_text("Set up Contraction Tracker", exact=True).first.wait_for(timeout=60000)
    print("PASS: Install opened setup immediately without a restart")
    folder = Path("custom_components/contraction_tracker")
    files = [f for f in folder.rglob("*") if f.is_file() and "__pycache__" not in f.parts]
    assert len(files) == 27 and all((config / f).read_bytes() == f.read_bytes() for f in files)
    print("PASS: all 27 installed files match the accepted release")
    switches = page.locator("ha-selector-boolean ha-switch:visible")
    expect(switches).to_have_count(2)
    expect(switches.last).to_contain_text("I understand the medical")
    switches.last.click()
    page.get_by_text("Submit", exact=True).last.click()
    attrs = wait_until(session, "setup via UI", 30)
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto(base + "/contractions-" + attrs["entry_id"].lower())
    page.locator("contraction-tracker-panel [data-command]").first.wait_for()
    print("PASS: setup with no phone and sidebar panel loaded")
    return page


def button(command):
    return page.locator(f'contraction-tracker-panel [data-command="{command}"]')


def press(command, phase):
    button(command).click(timeout=15000)
    wait_until(lambda: current()["p"] == phase, command, timeout=15)


with tempfile.TemporaryDirectory() as directory, sync_playwright() as pw:
    config = Path(directory)
    config.joinpath("configuration.yaml").write_text(
        'homeassistant:\n  time_zone: "UTC"\nfrontend:\nperson:\nmy:\n'
    )
    assert not (config / "custom_components").exists()
    docker("run", "-d", "--name", name, "-p", "127.0.0.1:18123:8123",
           "-v", f"{config}:/config", "--entrypoint", "python3",
           "--user", f"{os.getuid()}:{os.getgid()}", "-e", "HOME=/config",
           "-e", "CI_PUBLIC_READ", f"ghcr.io/home-assistant/home-assistant:{version}",
           "-c", bootstrap)
    try:
        base = "http://" + docker("port", name, "8123/tcp")
        assert base.startswith("http://127.0.0.1:")
        auth = onboard()
        browser = pw.chromium.launch()
        page = marketplace(browser)
        entry = session()["entry_id"]
        assert current()["records_count"] == 0 and current()["p"] == "off"
        press("show", "rest")
        press("start", "active")
        page.wait_for_timeout(41000)
        press("stop", "rate")
        press("Mild", "rest")
        first = current()["last_record"]
        assert first["intensity"] == "Mild" and first["duration"] > 0
        print("PASS: browser recording and rating")
        # Let the clock advance so the example shows an actual start-to-start interval.
        page.wait_for_timeout(140000)
        press("start", "active")
        page.wait_for_timeout(46000)
        press("stop", "rate")
        press("Moderate", "rest")
        expect(page.locator("tr[data-edit]")).to_have_count(2)
        expect(button("start")).to_be_enabled()
        page.wait_for_timeout(2000)
        page.locator("contraction-tracker-panel .page").evaluate(
            "el => el.scrollIntoView({block:'start', behavior:'instant'})")
        expect(page.locator("[data-timer]")).to_be_in_viewport(ratio=1)
        expect(page.locator("tr[data-edit]").last).to_be_in_viewport(ratio=1)
        page.screenshot(path="tracker-phone.png")
        browser.close()
    except Exception:
        if "browser" in globals():
            for context in browser.contexts:
                for tab in context.pages:
                    print("Stage:", urlparse(tab.url).path)
                    print("Visible controls:", tab.locator("ha-button:visible").all_text_contents()[:12])
        raise
    finally:
        docker("rm", "-f", name)
