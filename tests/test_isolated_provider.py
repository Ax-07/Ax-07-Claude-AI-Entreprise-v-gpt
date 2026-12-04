"""Préparation de clients natifs avec identifiants fictifs ; aucun réseau."""
import os
from unittest.mock import patch

from ai_studio.config import DEFAULTS
from ai_studio.llm import AnthropicClient, OpenAIClient, models_for
from ai_studio.isolated_provider import prepare_provider_batch
from test_core import Base


class IsolatedProviderTest(Base):
    def setUp(self):
        super().setUp()
        env=patch.dict(os.environ, {"ANTHROPIC_API_KEY":"fictif-anthropic",
                                   "OPENAI_API_KEY":"fictif-openai",
                                   "OPENAI_BASE_URL":"https://example.invalid/v1"}, clear=False)
        env.start()
        self.addCleanup(env.stop)
        self.cfg.data["provider"]="anthropic"
        self.cfg.data["runtime"].update(isolated_documents_enabled=True,
                                        parallel_documents_enabled=True,
                                        parallel_provider_clients_enabled=True,
                                        selected_text_enabled=False)
        self.send=patch("ai_studio.llm._http_post_json",side_effect=AssertionError("Transport interdit")).start()
        self.addCleanup(patch.stopall)

    def test_explicit_opt_in_and_individual_mode(self):
        self.assertIs(DEFAULTS["runtime"]["parallel_provider_clients_enabled"],False)
        historical=AnthropicClient()
        for flag in ("isolated_documents_enabled","parallel_documents_enabled","parallel_provider_clients_enabled"):
            self.cfg.data["runtime"][flag]=False
            with self.assertRaises(ValueError):
                prepare_provider_batch(self.cfg,historical)
            self.cfg.data["runtime"][flag]=True
        self.cfg.data["runtime"]["selected_text_enabled"]=True
        with self.assertRaises(ValueError):
            prepare_provider_batch(self.cfg,historical)
        self.send.assert_not_called()

    def test_distinct_anthropic_clients_and_no_transport(self):
        historical=AnthropicClient()
        snapshot, (a,b)=prepare_provider_batch(self.cfg,historical)
        self.assertIsNot(a,b)
        self.assertIsNot(a,historical)
        self.assertIsNot(b,historical)
        self.assertEqual(a.api_key,b.api_key)
        self.assertIsNone(a.transport)
        self.assertEqual(snapshot["provider"],"anthropic")
        self.send.assert_not_called()

    def test_openai_mutable_reasoning_is_not_shared(self):
        self.cfg.data["provider"]="openai"
        historical=OpenAIClient(reasoning_effort=self.cfg.get("openai","reasoning_effort",default="none"))
        snapshot,(a,b)=prepare_provider_batch(self.cfg,historical)
        old=b.reasoning_effort
        self.assertEqual(a.url,historical.url)
        a.reasoning_effort=None
        self.assertEqual(b.reasoning_effort,old)
        self.assertEqual(historical.reasoning_effort,old)
        self.send.assert_not_called()

    def test_snapshot_does_not_follow_later_config_changes(self):
        snapshot,_=prepare_provider_batch(self.cfg,AnthropicClient())
        model=models_for(snapshot)["default"]
        price=snapshot["prices"][model]["input"]
        self.cfg.data["prices"][model]["input"]=price+100
        self.cfg.data["provider"]="openai"
        self.assertEqual(snapshot["prices"][model]["input"],price)
        self.assertEqual(snapshot["provider"],"anthropic")
        self.assertEqual(models_for(snapshot)["default"],model)
        self.assertEqual(snapshot.db_path,self.cfg.db_path)
        self.send.assert_not_called()

    def test_unknown_auto_mismatch_and_injected_transport_refused(self):
        for provider in ("auto","inconnu","openai"):
            self.cfg.data["provider"]=provider
            with self.assertRaises(ValueError):
                prepare_provider_batch(self.cfg,AnthropicClient())
        self.cfg.data["provider"]="anthropic"
        with self.assertRaises(ValueError):
            prepare_provider_batch(self.cfg,AnthropicClient(transport=lambda *args: {}))
        self.send.assert_not_called()

    def test_missing_unknown_or_invalid_price_refused(self):
        model=models_for(self.cfg)["default"]
        old=self.cfg.data["prices"][model]
        for price in (None, {}, {"input":0,"output":1}, {"input":True,"output":1},
                      {"input":float("nan"),"output":1}, {"input":1,"output":1,"long_threshold":100}):
            self.cfg.data["prices"][model]=price
            with self.assertRaises(ValueError):
                prepare_provider_batch(self.cfg,AnthropicClient())
        self.cfg.data["prices"][model]=old
        self.cfg.data["models"]["anthropic"]["default"]="fictif-sans-tarif"
        with self.assertRaises(ValueError):
            prepare_provider_batch(self.cfg,AnthropicClient())
        self.send.assert_not_called()

    def test_credential_timeout_or_endpoint_divergence_refused(self):
        historical=AnthropicClient()
        with patch.dict(os.environ,{"ANTHROPIC_API_KEY":"autre-fictif"}):
            with self.assertRaises(ValueError):
                prepare_provider_batch(self.cfg,historical)
        with self.assertRaises(ValueError):
            prepare_provider_batch(self.cfg,AnthropicClient(timeout=historical.timeout+1))
        self.cfg.data["provider"]="openai"
        historical=OpenAIClient()
        with patch.dict(os.environ,{"OPENAI_BASE_URL":"https://other.invalid/v1"}):
            with self.assertRaises(ValueError):
                prepare_provider_batch(self.cfg,historical)
        self.send.assert_not_called()
