"""Repli Europe/Paris du planificateur Automation (Windows sans base IANA).

Les valeurs attendues sont écrites en dur pour tourner partout, Windows compris ; la comparaison
exhaustive avec ZoneInfo s'ajoute là où la base IANA existe.
"""
import random
import unittest
import unittest.mock
from datetime import datetime, timedelta, timezone

from ai_studio.automation import scheduler
from ai_studio.automation.fuseau_paris import PARIS, _transitions_utc
from ai_studio.automation.validation import InvalidWorkflow

UTC = timezone.utc


def utc(text):
    return datetime.fromisoformat(text).replace(tzinfo=UTC)


def iana_paris():
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo("Europe/Paris")
    except Exception:
        return None


class FuseauParisTest(unittest.TestCase):
    def test_known_transitions(self):
        self.assertEqual(_transitions_utc(2026), (datetime(2026, 3, 29, 1), datetime(2026, 10, 25, 1)))
        self.assertEqual(_transitions_utc(2027), (datetime(2027, 3, 28, 1), datetime(2027, 10, 31, 1)))
        self.assertEqual(utc("2026-03-29T00:59:00").astimezone(PARIS).isoformat(), "2026-03-29T01:59:00+01:00")
        self.assertEqual(utc("2026-03-29T01:00:00").astimezone(PARIS).isoformat(), "2026-03-29T03:00:00+02:00")
        self.assertEqual(utc("2026-07-14T10:00:00").astimezone(PARIS).tzname(), "CEST")
        self.assertEqual(utc("2026-12-25T10:00:00").astimezone(PARIS).tzname(), "CET")

    def test_repeated_hour_has_two_occurrences(self):
        first = utc("2026-10-25T00:30:00").astimezone(PARIS)
        second = utc("2026-10-25T01:30:00").astimezone(PARIS)
        self.assertEqual(first.replace(tzinfo=None), second.replace(tzinfo=None))
        self.assertEqual((first.fold, second.fold), (0, 1))
        self.assertEqual((first.utcoffset(), second.utcoffset()), (timedelta(hours=2), timedelta(hours=1)))
        wall = datetime(2026, 10, 25, 2, 30)
        self.assertEqual(wall.replace(tzinfo=PARIS, fold=0).astimezone(UTC), utc("2026-10-25T00:30:00"))
        self.assertEqual(wall.replace(tzinfo=PARIS, fold=1).astimezone(UTC), utc("2026-10-25T01:30:00"))

    def test_skipped_hour_does_not_round_trip(self):
        wall = datetime(2026, 3, 29, 2, 30)
        for fold in (0, 1):
            back = wall.replace(tzinfo=PARIS, fold=fold).astimezone(UTC).astimezone(PARIS)
            self.assertNotEqual(back.replace(tzinfo=None), wall)

    def test_scheduler_uses_fallback_without_iana(self):
        """Comportement sous Windows sans tzdata : mêmes échéances que la recette du planificateur."""
        def missing(name):
            raise scheduler.ZoneInfoNotFoundError(name)
        with unittest.mock.patch.object(scheduler, "ZoneInfo", missing):
            self.assertIs(scheduler.zone("Europe/Paris"), PARIS)
            d = {"kind": "daily", "timezone": "Europe/Paris", "hour": 2, "minute": 30}
            ts = lambda text: int(utc(text).timestamp())
            self.assertEqual(scheduler.daily_after(d, ts("2026-03-28T23:00:00")), ts("2026-03-30T00:30:00"))
            first = ts("2026-10-25T00:30:00")
            self.assertEqual(scheduler.daily_after(d, ts("2026-10-24T23:00:00")), first)
            self.assertEqual(scheduler.daily_after(d, first), ts("2026-10-26T01:30:00"))
            with self.assertRaisesRegex(InvalidWorkflow, "install IANA tzdata"):   # autres fuseaux : inchangé
                scheduler.zone("America/New_York")

    def test_matches_iana_where_available(self):
        iana = iana_paris()
        instants = []
        for year in range(1996, 2100):
            for t in _transitions_utc(year):
                instants += [t + timedelta(minutes=m) for m in range(-120, 121, 30)]
        rng = random.Random(7)
        instants += [datetime(1996, 1, 1) + timedelta(seconds=rng.randrange(104 * 365 * 86400)) for _ in range(3000)]
        for instant in instants:
            local = instant.replace(tzinfo=UTC).astimezone(PARIS)
            self.assertEqual(local.astimezone(UTC).replace(tzinfo=None), instant)       # aller-retour exact
            if iana is not None:
                ref = instant.replace(tzinfo=UTC).astimezone(iana)
                self.assertEqual((local.replace(tzinfo=None), local.fold, local.utcoffset()),
                                 (ref.replace(tzinfo=None), ref.fold, ref.utcoffset()), instant)


if __name__ == "__main__":
    unittest.main()
