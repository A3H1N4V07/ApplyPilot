"""Synthetic account/navigation check against a running frontend. No real services used."""
import json
import os
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright


def main():
    url = os.environ.get("APPLYPILOT_UI_URL", "http://localhost:5173")
    if urlsplit(url).hostname not in {"localhost", "127.0.0.1"}:
        raise ValueError("Run this smoke test against a local frontend only.")
    account = {"name": "Demo User", "email": "demo@example.com"}
    calls = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(viewport={"width":1280,"height":900})
        def route(r):
            path = urlsplit(r.request.url).path
            calls.append(path)
            if path == "/v1/config": data = {"demo":False}
            elif path == "/v1/account/login": data = {"authorization_url":"https://accounts.example.test/authorize", "ticket":"synthetic-ticket"}
            elif path == "/v1/account/complete": data = {"pending":False,"token":"synthetic-session","user":account}
            elif path == "/v1/account/me" or path == "/v1/profile": data = account
            elif path == "/v1/profile/templates": data = []
            elif path == "/v1/account/logout": data = {"logged_out":True}
            else:
                r.fulfill(status=404,content_type="application/json",body='{"detail":"Unexpected mock request"}')
                return
            r.fulfill(status=200,content_type="application/json",body=json.dumps(data))
        context.route("**/v1/**", route)
        context.route("https://accounts.example.test/**", lambda r:r.fulfill(status=200,content_type="text/html",body="Synthetic authorization completed"))
        page = context.new_page()
        errors = []
        page.on("pageerror",lambda e: errors.append(str(e)))
        page.goto(url)
        page.get_by_role("link",name="Register",exact=True).click()
        page.get_by_role("button",name="Continue with Google").click()
        page.get_by_label("User menu").wait_for()
        assert page.get_by_role("navigation").get_by_role("link").count() == 4
        assert page.get_by_role("button",name="Connect Gmail").count() == 0
        page.get_by_label("User menu").click()
        page.get_by_role("link",name="Templates",exact=True).click()
        page.get_by_text("Saved role templates",exact=True).wait_for()
        assert not page.get_by_label("Your email address").is_visible()
        page.get_by_label("User menu").click()
        page.get_by_role("link",name="Profile & résumé",exact=True).click()
        page.get_by_label("Your email address").wait_for()
        assert page.get_by_label("Your email address").input_value() == account["email"]
        assert page.get_by_label("Your email address").get_attribute("readonly") is not None
        assert not page.get_by_label("Template name").is_visible()
        page.set_viewport_size({"width":390,"height":844})
        page.get_by_label("User menu").click()
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        page.get_by_role("button",name="Logout",exact=True).click()
        page.get_by_role("link",name="Log in",exact=True).wait_for()
        assert page.evaluate("sessionStorage.getItem('applypilot-session')") is None
        assert "/v1/account/login" in calls and "/v1/account/complete" in calls
        assert not any("send-approved" in x for x in calls)
        assert not errors, errors
        # A stale backend must close the placeholder popup and explain the restart.
        context.route("**/v1/account/login", lambda r:r.fulfill(status=404,content_type="application/json",body='{"detail":"Not Found"}'))
        page.get_by_role("link",name="Log in",exact=True).click()
        with page.expect_popup() as opened:
            page.get_by_role("button",name="Continue with Google").click()
        placeholder = opened.value
        page.get_by_text("Your backend is running an older version.",exact=False).wait_for()
        assert placeholder.is_closed()
        assert page.get_by_role("button",name="Continue with Google").is_enabled()
        browser.close()
    print("Synthetic login, navigation, logout, and stale-backend popup recovery passed. No real Google requests or email sends.")


if __name__ == "__main__":
    main()
