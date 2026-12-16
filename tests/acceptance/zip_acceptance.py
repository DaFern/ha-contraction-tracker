"""Disposable GitHub runner only. No external HA URL, credentials or phone."""

import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import time
import zipfile

import requests
from playwright.sync_api import expect, sync_playwright


assert os.environ.get("GITHUB_ACTIONS") == "true"
version, scenario = sys.argv[1:]
assert version in ("2026.11.0", "2026.11.3") and scenario in ("clean", "upgrade")
name = "tracker-" + secrets.token_hex(6)
client = requests.Session()
client.trust_env = False
candidate = "dist/contraction_tracker-0.5.0.zip"


def docker(*args):
    return subprocess.check_output(["docker", *args], text=True).strip()


def install(config, archive):
    with zipfile.ZipFile(archive) as package:
        assert len(package.namelist()) == 27 and package.testzip() is None
        for path in package.namelist():
            assert path.startswith("custom_components/contraction_tracker/")
            assert ".." not in Path(path).parts
        package.extractall(config)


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
    flow = "/api/config/config_entries/flow"
    form = api(flow, {"handler": "contraction_tracker"})
    assert form["type"] == "form"
    result = api(flow + "/" + form["flow_id"], {
        "name": "Synthetic tracker", "notification_service": "none",
        "home_path": "/lovelace/0", "public_lock_screen": False,
        "acknowledge_limitations": True,
    })
    assert result["type"] == "create_entry"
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


def panel(browser, expected):
    context = browser.new_context(storage_state={"cookies": [], "origins": [{
        "origin": base, "localStorage": [{"name": "hassTokens", "value": json.dumps(auth)}],
    }]}, service_workers="block")
    page = context.new_page()
    page.add_init_script("""window.sockets = [];
      window.WebSocket = class extends WebSocket {
        constructor(...args) { super(...args); window.sockets.push(this); }
      };""")
    page.goto(base + "/contractions-" + entry.lower(), wait_until="domcontentloaded")
    page.locator("contraction-tracker-panel [data-command]").first.wait_for(timeout=45000)
    assert page.evaluate("""v => performance.getEntriesByType('resource').some(
        r => r.name.includes('/contraction_tracker_static/tracker.js?v=' + v + '&'))""", expected)
    return page


def button(command):
    return page.locator(f'contraction-tracker-panel [data-command="{command}"]')


def press(command, phase):
    button(command).click(timeout=15000)
    wait_until(lambda: current()["p"] == phase, command, timeout=15)


def restart(upgrade=False):
    page.context.close()
    docker("stop", "-t", "45", name)
    assert docker("inspect", "-f", "{{.State.ExitCode}}", name) == "0"
    if upgrade:
        install(config, candidate)
    docker("start", name)
    wait_until(lambda: client.get(base + "/api/config", timeout=5).ok, "HA startup")
    wait_until(session, "entry setup")
    assert api("/api/config")["version"] == version
    return panel(browser, "0.5.0")


with tempfile.TemporaryDirectory() as directory, sync_playwright() as pw:
    config = Path(directory)
    config.joinpath("configuration.yaml").write_text(
        'homeassistant:\n  time_zone: "UTC"\nfrontend:\nperson:\n'
    )
    upgrade = scenario == "upgrade"
    install(config, "dist/beta.zip" if upgrade else candidate)
    docker("run", "-d", "--name", name, "-p", "127.0.0.1:18123:8123",
           "-v", f"{config}:/config", "--entrypoint", "python3",
           "--user", f"{os.getuid()}:{os.getgid()}", "-e", "HOME=/config",
           f"ghcr.io/home-assistant/home-assistant:{version}",
           "-m", "homeassistant", "--config", "/config")
    try:
        base = "http://" + docker("port", name, "8123/tcp")
        assert base.startswith("http://127.0.0.1:")
        auth = onboard()
        entry = wait_until(session, "first setup")["entry_id"]
        assert current()["records_count"] == 0 and current()["p"] == "off"
        browser = pw.chromium.launch()
        page = panel(browser, "0.5.0b2" if upgrade else "0.5.0")
        print("PASS: empty installation, config flow, phone disabled and panel loaded")
        press("show", "rest")
        press("start", "active")
        page.wait_for_timeout(1500)
        press("stop", "rate")
        press("Mild", "rest")
        first = current()["last_record"]
        assert first["intensity"] == "Mild" and first["duration"] > 0
        print("PASS: browser recording and rating")
        page.wait_for_timeout(1100)
        press("start", "active")
        before = current()
        page = restart(upgrade)
        restored = current()
        assert restored["restored"] and restored["p"] == "active"
        assert restored["records_count"] == 1 and restored["last_record"] == first
        assert restored["s"] == before["s"] and restored["k"] == before["k"]
        expect(button("stop")).to_be_enabled()
        print("PASS: process recovery with same entry, record, active start and revision",
              "after beta upgrade" if upgrade else "on candidate")
        page.context.set_offline(True)
        page.evaluate("window.sockets.forEach(socket => socket.close())")
        expect(page.get_by_text("Offline · last known state.", exact=False)).to_be_visible(timeout=20000)
        expect(button("stop")).to_be_disabled()
        button("stop").evaluate("b => b.click()")
        assert current()["k"] == restored["k"] and current()["p"] == "active"
        page.context.set_offline(False)
        expect(button("stop")).to_be_enabled(timeout=60000)
        assert current()["k"] == restored["k"] and current()["records_count"] == 1
        print("PASS: offline status, disabled control and reconnect without replay")
        press("stop", "rate")
        press("Moderate", "rest")
        second = current()["last_record"]
        assert second["start"] == before["s"] and second["intensity"] == "Moderate"
        assert second["id"] != first["id"] and current()["records_count"] == 2
        press("end", "off")
        page = restart()
        assert current()["p"] == "off" and current()["records_count"] == 2
        assert current()["last_record"] == second
        for record in (first, second):
            expect(page.locator(f'[data-record="{record["id"]}"]')).to_have_count(1, timeout=15000)
        print("PASS: completed recovery, session closed, both records in browser after restart")
        browser.close()
    finally:
        docker("rm", "-f", name)
