"""Fuseau Europe/Paris sans base IANA (Windows sans le paquet tzdata).

Python s'appuie sur la base IANA du système ; Windows n'en fournit pas, et le projet n'ajoute pas de
dépendance pour autant. Ce repli applique les règles en vigueur en France depuis 1996 : heure normale
UTC+1 (CET), heure d'été UTC+2 (CEST) du dernier dimanche de mars à 01:00 UTC au dernier dimanche
d'octobre à 01:00 UTC. Les heures sautées et répétées suivent PEP 495 (attribut ``fold``) comme ZoneInfo.

Il n'est utilisé que si ``ZoneInfo("Europe/Paris")`` est indisponible : si les règles changent, seule la
base IANA à jour les connaîtra.
"""
from datetime import datetime, timedelta, timezone, tzinfo

HOUR = timedelta(hours=1)
STANDARD, SUMMER = HOUR, 2 * HOUR


def _last_sunday(year: int, month: int) -> datetime:
    day = datetime(year, month + 1, 1) - timedelta(days=1)
    return day - timedelta(days=(day.weekday() - 6) % 7)


def _transitions_utc(year: int) -> tuple[datetime, datetime]:
    """Début et fin de l'heure d'été (UTC, naïfs)."""
    return (_last_sunday(year, 3).replace(hour=1), _last_sunday(year, 10).replace(hour=1))


class EuropeParis(tzinfo):
    key = "Europe/Paris"

    def utcoffset(self, dt):
        if dt is None:
            return STANDARD
        wall = dt.replace(tzinfo=None, fold=0)
        start, end = _transitions_utc(wall.year)
        gap_start, gap_end = start + STANDARD, start + SUMMER        # 02:00 → 03:00 locales sautées
        fold_start, fold_end = end + STANDARD, end + SUMMER          # 02:00 → 03:00 locales répétées
        if gap_start <= wall < gap_end:
            return STANDARD if dt.fold == 0 else SUMMER              # PEP 495 : décalage d'avant / d'après
        if fold_start <= wall < fold_end:
            return SUMMER if dt.fold == 0 else STANDARD              # première / seconde occurrence
        return SUMMER if gap_end <= wall < fold_start else STANDARD

    def dst(self, dt):
        return self.utcoffset(dt) - STANDARD

    def tzname(self, dt):
        return "CEST" if self.dst(dt) else "CET"

    def fromutc(self, dt):
        if dt.tzinfo is not self:
            raise ValueError("fromutc : fuseau inattendu")
        utc = dt.replace(tzinfo=None)
        start, end = _transitions_utc(utc.year)
        offset = SUMMER if start <= utc < end else STANDARD
        local = (utc + offset).replace(tzinfo=self)
        # Heure répétée d'octobre : la seconde occurrence porte fold=1.
        return local.replace(fold=1) if end <= utc < end + HOUR else local

    def __repr__(self):
        return "EuropeParis()"

    def __reduce__(self):
        return (EuropeParis, ())


PARIS = EuropeParis()
UTC = timezone.utc
