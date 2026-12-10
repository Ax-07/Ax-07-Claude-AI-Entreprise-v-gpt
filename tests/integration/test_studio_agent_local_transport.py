"""07G.4.2 : vraie session locale, profil temporaire et zéro fournisseur."""
from email.message import Message
from unittest.mock import patch

from ai_studio import auth
from ai_studio.server import serve_in_thread
from ai_studio.studio import agent_local_transport as transport
from test_core import Base


class StudioAgentTransportTest(Base):
    def start(self, individual=True):
        self.cfg.data["runtime"]["selected_text_enabled"] = individual
        srv = serve_in_thread(self.cfg, 0)
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        return srv

    def link(self, srv):
        return auth.login_url(self.cfg, f"http://127.0.0.1:{srv.server_port}")

    def test_owner_session_rotation_and_minimal_discovery(self):
        srv = self.start()
        self.assertEqual(transport._get(srv.server_port, transport.CAPABILITY)[0], 401)
        with patch("ai_studio.llm.make_llm", side_effect=AssertionError("appel interdit")):
            link = self.link(srv)
            session = transport.connect(link)
            self.assertEqual(session.port, srv.server_port)
            from ai_studio.agents import ROLES
            self.assertEqual(session.agents, tuple((r.name,r.title) for r in ROLES.values()))
            self.assertNotIn(session._cookie, repr(session))
            self.assertEqual(session.check().agents, session.agents)
            with self.assertRaisesRegex(transport.TransportError, "expiré ou déjà utilisé"):
                transport.connect(link)
            # Une seconde connexion propriétaire révoque la première.
            other = transport.connect(self.link(srv))
            with self.assertRaisesRegex(transport.TransportError, "Session refusée"):
                session.check()
            self.assertEqual(other.check().agents, session.agents)
            self.assertEqual(transport._get(srv.server_port, transport.CAPABILITY+"?q=1", other._cookie)[0], 400)
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM tasks")[0], 0)
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM budget_operations")[0], 0)

    def test_normal_mode_does_not_open_transport(self):
        srv = self.start(False)
        with self.assertRaisesRegex(transport.TransportError, "Mode individuel"):
            transport.connect(self.link(srv))
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM tasks")[0], 0)

    def test_reject_noncanonical_links_without_http(self):
        token = "A"*43
        with patch.object(transport, "_get", side_effect=AssertionError("HTTP interdit")):
            for url in [
                f"https://127.0.0.1:8765/?cle={token}",
                f"http://localhost:8765/?cle={token}",
                f"http://127.0.0.1.example.org:8765/?cle={token}",
                f"http://127.0.0.1:8765@evil.invalid/?cle={token}",
                f"http://127.0.0.1:65536/?cle={token}",
                f"http://127.0.0.1:8765/?cle={token}&vue=agents",
                f"http://127.0.0.1:8765/?cle={token}#x",
                "http://127.0.0.1:8765/?cle=secret",
            ]:
                with self.subTest(url=url), self.assertRaises(transport.TransportError):
                    transport.connect(url)

    def test_does_not_follow_redirect_or_accept_wrong_cookie(self):
        link = "http://127.0.0.1:8765/?cle="+"A"*43
        headers = Message()
        headers["Location"] = "https://example.invalid/"
        with patch.object(transport, "_get", return_value=(303,headers,b"")) as get:
            with self.assertRaises(transport.TransportError):
                transport.connect(link)
            self.assertEqual(get.call_count, 1)
        headers.replace_header("Location","/")
        headers["Set-Cookie"] = "studio_session_8766="+"B"*43+"; Path=/; HttpOnly; SameSite=Strict"
        with patch.object(transport, "_get", return_value=(303,headers,b"")) as get:
            with self.assertRaises(transport.TransportError):
                transport.connect(link)
            self.assertEqual(get.call_count, 1)

    def test_reject_invalid_contract(self):
        headers = Message()
        headers["Content-Type"] = "application/json"
        for raw in [
            b'{"schema":true,"mode":"selected_text","agents":[{"id":"video","title":"Video"}]}',
            b'{"schema":1,"mode":"legacy","agents":[{"id":"video","title":"Video"}]}',
            b'{"schema":1,"mode":"selected_text","agents":[{"id":"video","title":"Video"},{"id":"video","title":"V"}]}',
            b'{"schema":1,"mode":"selected_text","agents":[{"id":"video","title":"Video","private":"x"}]}',
        ]:
            with patch.object(transport, "_get", return_value=(200,headers,raw)):
                with self.assertRaises(transport.TransportError):
                    transport._agents(8765,"test")


    def intent(self, session, agent="data"):
        from ai_studio.studio.automation_agent_bridge import Request
        request = Request("a"*32, 0, "b"*64, ("clip",), 1, "Consigne synthétique exacte")
        return transport.TaskIntent.from_request(request, agent)

    def test_create_preview_and_confirm_via_real_server(self):
        import os
        from test_core import FakeLLM
        self.cfg.data["provider"] = "anthropic"
        with patch.dict(os.environ, {"ANTHROPIC_API_KEY":"fixture-only"}):
            srv = self.start()
            session = transport.connect(self.link(srv))
            intent = self.intent(session)
            fake = FakeLLM([[{"type":"text","text":"Résultat synthétique"}]])
            with patch("ai_studio.llm.make_llm", return_value=fake) as factory:
                record = session.create_task(intent)
                self.assertEqual(record.status,"pending")
                self.assertEqual(record.intent,intent)
                self.assertTrue(record.can_execute)
                self.assertEqual(record.provider,"anthropic")
                self.assertGreater(record.estimated_usd,0)
                self.assertEqual(self.db.one("SELECT COUNT(*) FROM budget_operations")[0],0)
                self.assertEqual(factory.call_count,0)
                self.assertEqual(session.read_task(record),record)
                with self.assertRaises(transport.TransportError):
                    session.execute_task(record,50000)
                self.assertEqual(factory.call_count,0)
                updated = session.execute_task(record,50000,confirmed=True)
                self.assertEqual(updated.status,"done")
                self.assertEqual(updated.outcome,"answered")
                self.assertTrue(updated.result_ready)
                self.assertEqual(updated.result,"Résultat synthétique")
                self.assertEqual(session.read_task(updated).result,updated.result)
                self.assertFalse(updated.can_execute)
                with self.assertRaises(transport.TransportError):
                    session.execute_task(record,50000,confirmed=True)
                self.assertEqual(len(fake.calls),1)
                self.assertEqual(fake.calls[0]["tools"],[])
                self.assertEqual(factory.call_count,1)
            self.assertEqual(self.db.task(record.id)["selected_text_only"],1)
            self.assertEqual(self.db.one("SELECT COUNT(*) FROM budget_operations")[0],1)

    def test_stale_preview_and_owner_cap_refuse_transport(self):
        import os
        from test_core import FakeLLM
        self.cfg.data["provider"] = "anthropic"
        with patch.dict(os.environ, {"ANTHROPIC_API_KEY":"fixture-only"}):
            srv = self.start()
            session = transport.connect(self.link(srv))
            record = session.create_task(self.intent(session))
            fake = FakeLLM([])
            with patch("ai_studio.llm.make_llm", return_value=fake) as factory:
                self.db.set_task(record.id, description="Autre texte")
                with self.assertRaises(transport.TransportError):
                    session.read_task(record)
                with self.assertRaises(transport.TransportError):
                    session.execute_task(record,50000,confirmed=True)
                self.assertEqual(factory.call_count,0)
                self.db.set_task(record.id, description=record.intent.prompt)
                blocked=session.execute_task(record,1,confirmed=True)
                self.assertEqual(blocked.status,"blocked")
                self.assertFalse(blocked.result_ready)
                self.assertEqual(fake.calls,[])
            self.assertEqual(self.db.one("SELECT COUNT(*) FROM budget_operations")[0],0)

    def test_budget_exact_and_no_request_on_invalid_confirmation(self):
        self.assertEqual(transport.budget_micros("0,050001"),50001)
        self.assertEqual(transport.budget_micros("1"),1000000)
        self.assertEqual(transport.budget_micros("1000.000000"),1000000000)
        for value in ["0","-1","1e-2","0.0000001","1000.000001","NaN","",None]:
            with self.subTest(value=value), self.assertRaises(transport.TransportError):
                transport.budget_micros(value)
        session = transport.LocalSession(8765,"test",(("data","Data"),))
        intent = self.intent(session)
        with patch.object(transport,"_task_http",side_effect=AssertionError("HTTP interdit")):
            with self.assertRaises(transport.TransportError):
                session.create_task(transport.TaskIntent(intent.request_id,"video",intent.prompt))
            with self.assertRaises(transport.TransportError):
                session.execute_task(None,50000,confirmed=True)

    def test_uncertain_transport_has_no_automatic_replay(self):
        session = transport.LocalSession(8765,"test",(("data","Data"),))
        intent = self.intent(session)
        with patch.object(transport,"_task_http",side_effect=transport.TransportError("Échange non confirmé")) as http:
            with self.assertRaises(transport.TransportError):
                session.create_task(intent)
            self.assertEqual(http.call_count,1)
