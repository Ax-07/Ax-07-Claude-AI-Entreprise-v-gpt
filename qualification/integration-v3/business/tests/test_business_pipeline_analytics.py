import unittest
from datetime import date,timedelta
from unittest.mock import patch
from ai_studio.business.pipeline import Pipeline
from ai_studio.business import pipeline_analytics as analytics
from ai_studio.business.crm import CRM
from ai_studio.db import DB
from test_business_pipeline import fixture
import test_business_crm

class AnalyticsTest(unittest.TestCase):
    setUp=test_business_crm.CRMTest.setUp

    def prepare(self):
        cid=self.crm.contact("demo@example.invalid")
        return Pipeline(self.crm),cid

    def test_creation_cohort_current_outcomes_and_unique_transitions(self):
        p,cid=self.prepare()
        with patch("ai_studio.business.pipeline.iso",return_value="2025-01-10T12:00:00+00:00"):
            a=p.create(cid,1,1,fixture())
            b=p.create(cid,1,1,fixture())
            c=p.create(cid,2,1,fixture())
        with patch("ai_studio.business.pipeline.iso",return_value="2025-02-10T12:00:00+00:00"):
            d=p.create(cid,1,1,fixture())
            p.move(a,1,2,1)
            p.move(a,2,1,1)
            p.move(a,3,2,1)
            p.move(a,4,11,1)
            p.move(b,1,12,1,"Perte")
        # Rename and reorder must not rewrite actual historic visits or count skipped stages.
        p.configure(1,"update",sid=2,name="Qualification renommée",probability=20)
        p.configure(2,"reorder",order=list(reversed([s["id"] for s in p.stages()])))
        data=p.board()["analytics"]
        feb,jan=data["cohorts"]
        self.assertEqual((feb["month"],feb["created"],feb["open"],feb["closed_win_rate_bps"]),("2025-02",1,1,None))
        self.assertEqual((jan["month"],jan["created"],jan["won"],jan["lost"],jan["open"]),("2025-01",3,1,1,1))
        self.assertEqual((jan["won_rate_bps"],jan["closed_win_rate_bps"]),(3333,5000))
        reached={r["stage_id"]:r for r in jan["stages"]}
        self.assertEqual(reached[2]["reached"],2)
        self.assertEqual(reached[2]["name"],"Qualification renommée")
        self.assertNotIn(3,reached)
        pairs={(r["from_id"],r["to_id"]):r for r in jan["transitions"]}
        self.assertEqual((pairs[1,2]["count"],pairs[1,2]["source_reached"],pairs[1,2]["share_bps"]),(1,2,5000))
        self.assertEqual(pairs[2,1]["count"],1)

    def test_horizon_boundaries_and_exact_reconciliation(self):
        p,cid=self.prepare()
        today=date.today()
        dates=[(today+timedelta(days=n)).isoformat() for n in (-1,0,30,31,60,61,90,91)]+[""]
        for d in dates: p.create(cid,2,1,fixture(amount_cents=101,close_on=d))
        won=p.create(cid,1,1,fixture(amount_cents=500000,close_on=dates[1]))
        lost=p.create(cid,1,1,fixture(amount_cents=900000,close_on=dates[1]))
        p.move(won,1,11,1);p.move(lost,1,12,1,"Fixture")
        board=p.board()
        rows=board["analytics"]["horizons"]
        self.assertEqual([r["count"] for r in rows],[1,2,2,2,1,1])
        self.assertEqual(sum(r["amount_cents"] for r in rows),909)
        self.assertEqual(sum(r["weighted_cents"] for r in rows),135)
        self.assertEqual(sum(r["amount_cents"] for r in rows),board["stats"]["open_cents"])
        self.assertEqual(sum(r["weighted_cents"] for r in rows),board["stats"]["weighted_cents"])
        self.assertEqual(board["stats"]["won_cents"],500000)
        p.configure(1,"update",sid=2,name="Qualifié",probability=50)
        self.assertEqual(sum(r["weighted_cents"] for r in p.board()["analytics"]["horizons"]),459)

    def test_empty_and_persistence_and_no_side_effects(self):
        p,cid=self.prepare()
        self.assertEqual(p.board()["analytics"]["cohorts"],[])
        self.assertEqual(sum(r["count"] for r in p.board()["analytics"]["horizons"]),0)
        p.create(cid,1,1,fixture())
        before=p.board()["analytics"]
        history=self.db.one("SELECT count(*) FROM crm_pipeline_history")[0]
        self.assertEqual(p.board()["analytics"],before)
        self.assertEqual(self.db.one("SELECT count(*) FROM crm_pipeline_history")[0],history)
        reopened=DB(self.path)
        try: self.assertEqual(Pipeline(CRM(reopened)).board()["analytics"],before)
        finally: reopened.conn.close()
        for table in ("sales","tasks","costs","approvals"):
            self.assertEqual(self.db.one("SELECT count(*) FROM "+table)[0],0)
