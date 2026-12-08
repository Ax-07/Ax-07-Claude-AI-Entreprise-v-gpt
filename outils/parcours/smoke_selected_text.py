"""Parcours propriétaire individuel dans Chromium réel, fournisseur fictif uniquement."""
import json
import os
import tempfile
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright, expect
from ai_studio import auth
from ai_studio.config import load_config
from ai_studio.db import DB
from ai_studio.server import serve_in_thread


class ScriptedProvider:
    provider = "anthropic"

    def __init__(self):
        self.calls = []

    def complete(self, model, system, messages, tools=None, max_tokens=2000):
        self.calls.append({"model": model, "messages": messages, "tools": tools})
        return {"content": [{"type": "text", "text": "Résultat fictif conservé <b>texte littéral</b>."}],
                "stop_reason": "end_turn", "usage": {"input_tokens": 1000, "output_tokens": 200}}


def start(cfg):
    srv = serve_in_thread(cfg, 0)
    return srv, f"http://127.0.0.1:{srv.server_port}"


def stop(srv):
    srv.shutdown()
    srv.server_close()


def main():
    fake = ScriptedProvider()
    out = Path("artifacts/ux-smoke")
    out.mkdir(parents=True, exist_ok=True)
    evidence = {}
    with tempfile.TemporaryDirectory(prefix="selected-browser-") as root, patch.dict(os.environ, {}, clear=False):
        for key in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "BRAVE_API_KEY", "OPENAI_BASE_URL", "STRIPE_SECRET_KEY"):
            os.environ.pop(key, None)
        os.environ["ANTHROPIC_API_KEY"] = "fixture-only-never-sent"
        cfg = load_config(Path(root))
        cfg.data["provider"] = "anthropic"
        cfg.data["runtime"]["selected_text_enabled"] = True
        cfg.data["budget"].update(monthly_usd=1.0, daily_usd=0.5, per_task_usd=0.05)
        db = DB(cfg.db_path)
        srv = None
        try:
            other = db.add_task("Tâche non sélectionnée", "data")
            with patch("ai_studio.llm.make_llm", return_value=fake), patch(
                    "ai_studio.orchestrator.Studio._cycle_locked", side_effect=AssertionError("cycle interdit")), patch(
                    "ai_studio.runner._tools_for", side_effect=AssertionError("outils interdits")), sync_playwright() as pw:
                browser = pw.chromium.launch()
                blocked = []
                errors = []
                try:
                    srv, base = start(cfg)
                    context = browser.new_context()
                    def restrict(route):
                        u = urlsplit(route.request.url)
                        if u.scheme != "http" or u.hostname != "127.0.0.1" or u.port != urlsplit(base).port:
                            blocked.append("unexpected destination")
                            route.abort()
                        else:
                            route.continue_()
                    context.route("**/*", restrict)
                    page = context.new_page()
                    page.on("pageerror", lambda exc: errors.append(str(exc)))
                    assert page.goto(base + "/").status == 401
                    assert page.goto(auth.login_url(cfg, base)).status == 200
                    expect(page.locator("#agent option[value=data]")).to_have_count(1)
                    expect(page.locator("#create-button")).to_be_enabled()
                    page.locator("#agent").select_option("data")
                    page.locator("#title").fill("Note de recette")
                    page.locator("#description").fill("Rédige une note fictive, sans données réelles.")
                    page.locator("#create-button").click()
                    expect(page.locator("#message")).to_have_text("Tâche enregistrée localement.")
                    expect(page.locator("#execute")).to_be_visible()
                    expect(page.locator("#execute-button")).to_be_enabled()
                    tid = int(page.locator("#tasks").input_value())
                    assert tid != other and db.task(tid)["status"] == "pending"
                    assert db.one("SELECT COUNT(*) FROM budget_operations")[0] == 0 and not fake.calls
                    page.locator("#budget").fill("0.05")
                    page.locator("#execute-button").click()
                    assert not fake.calls and db.task(tid)["attempts"] == 0
                    page.locator("#consent").check()
                    with page.expect_response(lambda r: r.request.method == "POST" and r.url.endswith(f"/api/tasks/{tid}/execute-text")) as response:
                        page.locator("#execute-button").click()
                    reply = response.value
                    assert reply.status == 200
                    sent = reply.request.post_data_json
                    assert sent["confirm"] is True and sent["max_micros"] == 50000
                    expect(page.locator("#task-result")).to_have_text("Résultat fictif conservé <b>texte littéral</b>.")
                    expect(page.locator("#task-result b")).to_have_count(0)
                    expect(page.locator("#execute")).to_be_hidden()
                    expect(page.locator("#message")).to_have_text("État enregistré : done")
                    expect(page.locator("#refresh")).to_be_enabled()
                    row = db.task(tid)
                    assert row["status"] == "done" and row["outcome"] == "answered" and row["attempts"] == 1
                    assert row["cost_usd"] > 0 and len(fake.calls) == 1 and fake.calls[0]["tools"] == []
                    assert "Rédige une note fictive" in repr(fake.calls[0]["messages"])
                    assert db.task(other)["status"] == "pending"
                    assert db.one("SELECT COUNT(*) FROM budget_operations")[0] == 1
                    assert db.one("SELECT reserved_usd FROM budget_operations")[0] <= 0.05
                    replay = page.evaluate("""async ({id,body}) => (await fetch('/api/tasks/'+id+'/execute-text',
                        {method:'POST',headers:{'Content-Type':'application/json','X-AI-Studio':'1'},
                        body:JSON.stringify(body)})).status""", {"id": tid, "body": sent})
                    assert replay == 409 and len(fake.calls) == 1
                    page.screenshot(path=str(out / "selected-text-result.png"), full_page=True)
                    page.locator("#logout").click()
                    expect(page.locator("#create")).to_have_count(0)
                    assert context.request.get(base + "/api/tasks").status == 401
                    context.close()
                    stop(srv)
                    srv = None
                    # Nouvelle connexion SQLite et nouveau serveur sur le même profil.
                    db.conn.close()
                    db = DB(cfg.db_path)
                    srv, base = start(cfg)
                    context = browser.new_context()
                    context.route("**/*", restrict)
                    page = context.new_page()
                    page.on("pageerror", lambda exc: errors.append(str(exc)))
                    assert page.goto(auth.login_url(cfg, base)).status == 200
                    expect(page.locator(f"#tasks option[value='{tid}']")).to_have_count(1)
                    expect(page.locator("#open")).to_be_enabled()
                    page.locator("#tasks").select_option(str(tid))
                    page.locator("#open").click()
                    expect(page.locator("#task-result")).to_have_text("Résultat fictif conservé <b>texte littéral</b>.")
                    expect(page.locator("#execute")).to_be_hidden()
                    assert db.task(other)["status"] == "pending"
                    assert len(fake.calls) == 1 and db.one("SELECT COUNT(*) FROM budget_operations")[0] == 1
                    assert not errors and not blocked, (errors, blocked)
                    evidence = {"anonymous": 401, "created_without_transport": True, "explicit_consent": True,
                                "reservation_limit_micros": 50000, "provider_calls": 1, "tools": 0,
                                "replay": replay, "revoked": 401, "persistent_result": True,
                                "other_task_untouched": True, "external_browser_requests": 0,
                                "javascript_errors": 0, "real_provider": False}
                    context.close()
                finally:
                    browser.close()
        finally:
            if srv is not None:
                stop(srv)
            db.conn.close()
    (out / "selected-text-browser.json").write_text(json.dumps(evidence, sort_keys=True), encoding="utf-8")
    print("COMMANDHQ SELECTED TEXT OWNER CHROMIUM OK")


if __name__ == "__main__":
    main()
