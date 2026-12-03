"""Téléchargement du taux de chômage localisé par département (INSEE, via data.gouv.fr).

Le jeu de données est republié chaque trimestre par le Département de Seine-
Saint-Denis à partir des chiffres INSEE. On récupère l'URL de la ressource CSV
dynamiquement (plutôt que de coder en dur un lien qui changera de nom au
prochain trimestre) via l'identifiant stable du jeu de données data.gouv.fr.
"""

from pathlib import Path

import requests

DATASET_ID = "6a0eb9ef4780a16c39e21b76"
DATASET_API_URL = f"https://www.data.gouv.fr/api/1/datasets/{DATASET_ID}/"

DATA_DIR = Path(__file__).resolve().parents[2] / "data"
RAW_PATH = DATA_DIR / "raw" / "chomage" / "latest.csv"


ORGANIZATION_ID = "5457bc26c751df7378225d2e"   # Seine-Saint-Denis - Le Département
SEARCH_URL = "https://www.data.gouv.fr/api/1/datasets/"
TITLE_PREFIX = "taux de chômage localisés"


class SourceUnavailable(Exception):
    """La source n'est pas joignable (jeu archivé, retiré ou pas encore republié)."""


def _csv_url(dataset: dict) -> str | None:
    return next(
        (r["url"] for r in dataset.get("resources", []) if (r.get("format") or "").lower() == "csv"),
        None,
    )


def candidate_urls() -> list[str]:
    """Adresses CSV à essayer, de la plus probable à la moins probable.

    L'éditeur publie un NOUVEAU jeu de données à chaque trimestre et archive le
    précédent : l'identifiant « stable » ne l'est donc pas. On essaie le jeu
    connu, puis les jeux non archivés du même éditeur qui portent le même titre.
    """
    urls: list[str] = []
    try:
        known = requests.get(DATASET_API_URL, timeout=30).json()
        if not known.get("archived") and (url := _csv_url(known)):
            urls.append(url)
    except (requests.RequestException, ValueError):
        known = {}
    try:
        found = requests.get(
            SEARCH_URL,
            params={"organization": ORGANIZATION_ID, "q": TITLE_PREFIX, "page_size": 20},
            timeout=30,
        ).json().get("data", [])
    except (requests.RequestException, ValueError):
        found = []
    successors = [
        d for d in found
        if not d.get("archived") and (d.get("title") or "").lower().startswith(TITLE_PREFIX)
    ]
    for dataset in sorted(successors, key=lambda d: d.get("created_at") or "", reverse=True):
        if (url := _csv_url(dataset)) and url not in urls:
            urls.append(url)
    # En dernier recours, l'ancienne adresse : elle peut encore répondre
    if (url := _csv_url(known)) and url not in urls:
        urls.append(url)
    return urls


def download_chomage(force: bool = True) -> Path:
    """Télécharge le CSV le plus récent du jeu de données (toujours rafraîchi).

    Lève SourceUnavailable si aucune adresse ne répond : l'appelant garde alors
    les dernières données connues.
    """
    RAW_PATH.parent.mkdir(parents=True, exist_ok=True)
    if RAW_PATH.exists() and not force:
        return RAW_PATH

    errors: list[str] = []
    for url in candidate_urls():
        try:
            response = requests.get(url, timeout=60)
            response.raise_for_status()
        except requests.RequestException as exc:
            errors.append(f"{url} → {exc.__class__.__name__}: {exc}")
            continue
        if len(response.content) < 200:
            errors.append(f"{url} → réponse vide")
            continue
        RAW_PATH.write_bytes(response.content)
        return RAW_PATH
    raise SourceUnavailable("; ".join(errors) or "aucun jeu de données trouvé")
