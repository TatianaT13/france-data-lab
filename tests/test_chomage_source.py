"""Source du chômage : l'éditeur republie un nouveau jeu chaque trimestre et archive l'ancien."""
import pytest
import requests

from src.extract import build_chomage, chomage


class _Response:
    def __init__(self, payload=None, status=200, content=b""):
        self._payload, self.status_code, self.content = payload, status, content

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code} Client Error")


def _dataset(title, url, archived=None, created="2026-01-01"):
    return {"title": title, "archived": archived, "created_at": created,
            "resources": [{"format": "json", "url": url + ".json"}, {"format": "csv", "url": url}]}


OLD = _dataset("Taux de chômage localisés au 4ᵉ trimestre 2025 : comparaisons départementales", "https://x/t4-2025", archived="2026-12-03")
NEW = _dataset("Taux de chômage localisés au 1ᵉʳ trimestre 2026 : comparaisons départementales", "https://x/t1-2026", created="2026-12-10")
OTHER = _dataset("Demandeurs d'emploi inscrits en fin de mois", "https://x/autre", created="2026-12-11")


def _web(monkeypatch, known, search, files):
    def get(url, params=None, timeout=None):
        if url == chomage.DATASET_API_URL:
            return _Response(known)
        if url == chomage.SEARCH_URL:
            return _Response({"data": search})
        return _Response(status=200, content=files[url]) if url in files else _Response(status=404)
    monkeypatch.setattr(chomage.requests, "get", get)


def test_archived_dataset_is_replaced_by_the_new_quarter(monkeypatch, tmp_path):
    monkeypatch.setattr(chomage, "RAW_PATH", tmp_path / "latest.csv")
    _web(monkeypatch, OLD, [OTHER, OLD, NEW], {"https://x/t1-2026": b"code;taux\n" * 40})
    assert chomage.candidate_urls() == ["https://x/t1-2026", "https://x/t4-2025"]
    assert chomage.download_chomage().read_bytes().startswith(b"code;taux")


def test_known_dataset_is_used_while_it_is_live(monkeypatch, tmp_path):
    monkeypatch.setattr(chomage, "RAW_PATH", tmp_path / "latest.csv")
    live = {**OLD, "archived": None}
    _web(monkeypatch, live, [live], {"https://x/t4-2025": b"code;taux\n" * 40})
    assert chomage.candidate_urls()[0] == "https://x/t4-2025"
    chomage.download_chomage()


def test_no_source_raises_source_unavailable(monkeypatch, tmp_path):
    """Situation du 3 décembre 2026 : ancien jeu archivé, nouveau pas encore publié."""
    monkeypatch.setattr(chomage, "RAW_PATH", tmp_path / "latest.csv")
    _web(monkeypatch, OLD, [], {})
    with pytest.raises(chomage.SourceUnavailable):
        chomage.download_chomage()


def test_build_keeps_previous_data_and_does_not_fail(monkeypatch, tmp_path, capsys):
    site = tmp_path / "website" / "data"
    site.mkdir(parents=True)
    (site / "chomage_dept.json").write_text('[{"code": "21"}]')
    monkeypatch.setattr(build_chomage, "WEBSITE_DATA_DIR", site)

    def gone():
        raise chomage.SourceUnavailable("404")
    monkeypatch.setattr(build_chomage, "download_chomage", gone)
    build_chomage.build()                                   # ne lève pas
    assert (site / "chomage_dept.json").read_text() == '[{"code": "21"}]'
    assert "::warning" in capsys.readouterr().out


def test_build_fails_when_there_is_nothing_to_keep(monkeypatch, tmp_path):
    monkeypatch.setattr(build_chomage, "WEBSITE_DATA_DIR", tmp_path / "vide")

    def gone():
        raise chomage.SourceUnavailable("404")
    monkeypatch.setattr(build_chomage, "download_chomage", gone)
    with pytest.raises(chomage.SourceUnavailable):
        build_chomage.build()
