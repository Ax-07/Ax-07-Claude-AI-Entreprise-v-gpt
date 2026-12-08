"""Recette P2 : configuration et composition fictives, aucune API métier."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ai_studio.config import ConfigVersionError, load_config, prepare_config
from ai_studio.llm import AnthropicClient, OpenAIClient, make_llm, models_for, resolve_provider
from ai_studio.module_contracts import ModuleContractError, ModuleManifest, ModuleRegistry
from integration import module_demo as demo
from ai_studio.provider_registry import PROVIDERS, provider_catalog, provider_ids
from ai_studio.tools import REGISTRY, ToolContext
from ai_studio import tts
from test_core import Base


class ConfigContractTest(unittest.TestCase):
    def test_legacy_config_preserved_without_rewrite(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "config.json"
            original = {"provider": "anthropic", "models": {"default": "ancien", "strong": "fort"},
                        "budget": {"daily_usd": 0.23}, "module_externe": {"réglage": [1, 2]}}
            path.write_text(json.dumps(original, ensure_ascii=False), encoding="utf-8")
            before = path.read_bytes()
            cfg = load_config(Path(root))
            self.assertEqual(cfg["config_version"], 1)
            self.assertEqual(models_for(cfg), {"default": "ancien", "strong": "fort"})
            self.assertEqual(cfg["budget"]["daily_usd"], 0.23)
            self.assertEqual(cfg["module_externe"], original["module_externe"])
            self.assertEqual(path.read_bytes(), before)
            cfg["module_externe"]["réglage"].append(3)
            self.assertEqual(prepare_config(original)["module_externe"]["réglage"], [1, 2])
            self.assertNotIn("config_version", original)

    def test_version_one_and_explicit_zero_supported(self):
        for version in (0, 1):
            src = {"config_version": version, "video": {"channels": {"demo": {"voice": "fictive"}}}}
            out = prepare_config(src)
            self.assertEqual(out["config_version"], 1)
            self.assertEqual(out["video"]["channels"]["demo"]["voice"], "fictive")
            self.assertEqual(src["config_version"], version)

    def test_invalid_or_future_config_refused_before_side_effects(self):
        with tempfile.TemporaryDirectory() as root:
            root = Path(root)
            (root / ".env").write_text("P2_CONFIG_TEST_SECRET=ne-pas-charger", encoding="utf-8")
            with patch.dict(os.environ, {}, clear=False):
                os.environ.pop("P2_CONFIG_TEST_SECRET", None)
                for bad in (None, [], {"config_version": True}, {"config_version": -1},
                            {"config_version": 2}, {"config_version": "1"}, {"config_version": 1.0}):
                    with self.subTest(bad=bad):
                        path = root / "config.json"
                        path.write_text(json.dumps(bad), encoding="utf-8")
                        before = path.read_bytes()
                        with self.assertRaises(ConfigVersionError):
                            load_config(root)
                        self.assertEqual(path.read_bytes(), before)
                        self.assertFalse((root / "data").exists())
                        self.assertNotIn("P2_CONFIG_TEST_SECRET", os.environ)


class ProviderContractTest(Base):
    def test_registry_preserves_auto_order_and_explicit_choice(self):
        with patch.dict(os.environ, {}, clear=True), patch("ai_studio.llm._http_post_json") as transport:
            self.cfg.data["provider"] = "auto"
            self.assertEqual(resolve_provider(self.cfg), "anthropic")
            os.environ["OPENAI_API_KEY"] = "cle-fictive-openai"
            self.assertEqual(resolve_provider(self.cfg), "openai")
            self.assertIsInstance(make_llm(self.cfg), OpenAIClient)
            os.environ["ANTHROPIC_API_KEY"] = "cle-fictive-anthropic"
            self.assertEqual(resolve_provider(self.cfg), "anthropic")
            self.assertIsInstance(make_llm(self.cfg), AnthropicClient)
            self.cfg.data["provider"] = "openai"
            self.assertIsInstance(make_llm(self.cfg), OpenAIClient)
            transport.assert_not_called()

    def test_catalog_is_immutable_and_does_not_disclose_credentials(self):
        with patch.dict(os.environ, {"OPENAI_API_KEY": "secret-fictif"}, clear=True):
            catalog = provider_catalog()
            by_id = {p["id"]: p for p in catalog}
            self.assertTrue(by_id["openai"]["configured"])
            self.assertFalse(by_id["anthropic"]["configured"])
            self.assertNotIn("secret-fictif", repr(catalog))
            self.assertEqual(provider_ids("tts"), ("openai", "elevenlabs"))
            self.assertEqual(tts.PROVIDERS, provider_ids("tts"))
            self.assertEqual(tts.provider_of({}), "elevenlabs")
            self.assertEqual(tts.provider_of({"tts_provider": "openai"}), "openai")
            self.assertEqual(tts.provider_of({"tts_provider": "inconnu"}), "elevenlabs")
            self.assertEqual(tts._key("openai"), "secret-fictif")
            with self.assertRaises(TypeError):
                PROVIDERS["fake"] = PROVIDERS["openai"]


class ModuleIntegrationTest(Base):
    def setUp(self):
        super().setUp()
        self.registry = ModuleRegistry()
        demo.register(self.registry)
        self.tid = self.db.add_task("Mission fictive", "pdg")
        self.ctx = ToolContext(self.cfg, self.db, "pdg", self.db.task(self.tid), ["pdg"])

    def test_demo_uses_real_registry_db_and_budget_without_side_effects(self):
        self.db.add_cost("pdg", self.tid, "modele-fictif", 1, 1, 0, 0.0123)
        tools_before = dict(REGISTRY)
        changes = self.db.conn.total_changes
        with patch("ai_studio.tools.run_tool", wraps=__import__("ai_studio.tools", fromlist=["run_tool"]).run_tool) as run:
            with patch("ai_studio.llm._http_post_json") as transport:
                result = self.registry.run("demo_readonly", self.ctx, {"limit": 1})
                transport.assert_not_called()
            self.assertEqual([call.args[0] for call in run.call_args_list], ["list_tasks", "budget_status"])
        self.assertIn("Mission fictive", result["tasks"])
        self.assertIn("0.0123", result["budget"])
        self.assertEqual(self.db.conn.total_changes, changes)
        self.assertEqual(REGISTRY, tools_before)
        self.assertEqual(self.registry.manifests(), (demo.MANIFEST,))
        self.assertEqual(ModuleRegistry().manifests(), ())

    def test_role_context_and_task_attribution_are_not_extended(self):
        self.ctx.allowed = frozenset(("list_tasks",))
        with self.assertRaises(ModuleContractError):
            self.registry.run("demo_readonly", self.ctx, {})
        self.ctx.allowed = None
        self.db.set_task(self.tid, agent="recherche")
        with self.assertRaises(ModuleContractError):
            self.registry.run("demo_readonly", self.ctx, {})
        unknown = ToolContext(self.cfg, self.db, "inconnu", None, ["pdg"])
        with self.assertRaises(ModuleContractError):
            self.registry.run("demo_readonly", unknown, {})

    def test_manifest_validation_collision_and_no_sensitive_registration(self):
        invalid = (
            ModuleManifest("../x", "1.0.0", 1, ("list_tasks",)),
            ModuleManifest("x", "1", 1, ("list_tasks",)),
            ModuleManifest("x", "1.0.0", 99, ("list_tasks",)),
            ModuleManifest("x", "1.0.0", True, ("list_tasks",)),
            ModuleManifest("x", "1.0.0", 1, ("list_tasks", "list_tasks")),
            ModuleManifest("x", "1.0.0", 1, ("send_email",)),
            ModuleManifest("x", "1.0.0", 1, ("unknown",)),
        )
        for manifest in invalid:
            with self.subTest(manifest=manifest):
                with self.assertRaises(ModuleContractError):
                    self.registry.register(manifest, demo.report)
        with self.assertRaises(ModuleContractError):
            demo.register(self.registry)
        with self.assertRaises(ModuleContractError):
            self.registry.run("not_registered", self.ctx, {})

    def test_module_cannot_invoke_undeclared_service_or_invalid_input(self):
        manifest = ModuleManifest("restricted", "1.0.0", 1, ("list_tasks",))
        self.registry.register(manifest, lambda services, payload: services.invoke("budget_status"))
        with self.assertRaises(ModuleContractError):
            self.registry.run("restricted", self.ctx, {})
        for payload in ([], {"limit": -1}, {"limit": True}, {"limit": 41}, {"unknown": "fictif"}):
            with self.assertRaises(ModuleContractError):
                self.registry.run("demo_readonly", self.ctx, payload)
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM approvals")[0], 0)
