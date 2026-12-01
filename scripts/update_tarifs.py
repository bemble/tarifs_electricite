#!/usr/bin/env python3
"""Régénère edf_bleu.json à partir des données ouvertes de la CRE.

Source : « Historique des tarifs réglementés de vente d'électricité pour les
consommateurs résidentiels » (CRE, data.gouv.fr, jeu 5d31900f8b4c41338237ac8f).
Les URL des CSV sont lues via l'API data.gouv.fr, et chaque CSV est reconnu par
ses colonnes : un changement d'URL ou de titre côté CRE ne casse rien.
Chaque CSV contient l'historique complet ; on garde, pour chaque puissance, la
grille en vigueur aujourd'hui (la plus récente dont DATE_DEBUT <= aujourd'hui).

Usage : python3 scripts/update_tarifs.py [--date AAAA-MM-JJ]

Aucune dépendance hors bibliothèque standard. Écrit edf_bleu.json et la date
du README, puis affiche la date d'entrée en vigueur de la grille.
"""

import argparse
import csv
import io
import json
import re
import sys
import urllib.request
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
JSON_PATH = ROOT / "edf_bleu.json"
README_PATH = ROOT / "README.md"

DATASET_API = "https://www.data.gouv.fr/api/1/datasets/5d31900f8b4c41338237ac8f/"
HEADERS = {"User-Agent": "tarifs_electricite-updater"}

# option JSON -> (nom lisible, {clé JSON: colonne CRE})
# Un CSV correspond à une option s'il contient toutes ses colonnes ; on teste
# Tempo et HC avant Base, dont la colonne PART_VARIABLE_TTC est la plus générique.
OPTIONS = {
    "base": ("Option Base", {
        "prix_kwh": "PART_VARIABLE_TTC",
    }),
    "hc": ("Option HP/HC", {
        "prix_kwh_hp": "PART_VARIABLE_HP_TTC",
        "prix_kwh_hc": "PART_VARIABLE_HC_TTC",
    }),
    "tempo": ("Option Tempo", {
        "prix_kwh_hc_bleu": "PART_VARIABLE_HCBleu_TTC",
        "prix_kwh_hp_bleu": "PART_VARIABLE_HPBleu_TTC",
        "prix_kwh_hc_blanc": "PART_VARIABLE_HCBlanc_TTC",
        "prix_kwh_hp_blanc": "PART_VARIABLE_HPBlanc_TTC",
        "prix_kwh_hc_rouge": "PART_VARIABLE_HCRouge_TTC",
        "prix_kwh_hp_rouge": "PART_VARIABLE_HPRouge_TTC",
    }),
}

MATCH_ORDER = ["tempo", "hc", "base"]

MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet",
        "août", "septembre", "octobre", "novembre", "décembre"]


def fetch(url):
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read().decode("utf-8-sig")


def fetch_tables():
    """Télécharge les CSV du jeu de données et les range par option."""
    dataset = json.loads(fetch(DATASET_API))
    tables = {}
    for res in dataset["resources"]:
        if res.get("format", "").lower() != "csv":
            continue
        reader = csv.DictReader(io.StringIO(fetch(res["url"])), delimiter=";")
        columns = set(reader.fieldnames or [])
        for option in MATCH_ORDER:
            needed = set(OPTIONS[option][1].values()) | {"DATE_DEBUT", "DATE_FIN",
                                                         "P_SOUSCRITE", "PART_FIXE_TTC"}
            if needed <= columns and option not in tables:
                tables[option] = list(reader)
                break
    missing = [OPTIONS[o][0] for o in OPTIONS if o not in tables]
    if missing:
        sys.exit(f"CSV introuvable dans le jeu de données : {', '.join(missing)}")
    return tables


def parse_date(s):
    return datetime.strptime(s.strip(), "%d/%m/%Y").date()


def dec(s, places):
    return Decimal(s.strip().replace(",", ".")).quantize(
        Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)


def current_grid(rows, today):
    """Pour chaque puissance, la ligne la plus récente déjà en vigueur."""
    best = {}
    for row in rows:
        start = parse_date(row["DATE_DEBUT"])
        end = row["DATE_FIN"].strip()
        if start > today or (end and parse_date(end) < today):
            continue
        p = int(row["P_SOUSCRITE"])
        if p not in best or start > parse_date(best[p]["DATE_DEBUT"]):
            best[p] = row
    return best


# Garde-fous : les tarifs sont publiés sans relecture, on refuse d'écrire des
# données qui sortent de ces bornes (le workflow échoue et prévient par e-mail).
REQUIRED_POWERS = {
    "base": [3, 6, 9, 12, 15],
    "hc": [3, 6, 9, 12, 15, 18, 24, 30, 36],
    "tempo": [6, 9, 12, 15, 18, 24, 30, 36],
}
KWH_RANGE = (Decimal("0.05"), Decimal("2"))
ABONNEMENT_RANGE = (Decimal("50"), Decimal("2000"))


def validate(data):
    errors = []
    for option, powers in REQUIRED_POWERS.items():
        entries = data.get(option, {})
        missing = [p for p in powers if f"{p}kva" not in entries]
        if missing:
            errors.append(f"{option} : puissances manquantes {missing}")
        previous = None
        for power, entry in entries.items():
            abo = entry["abonnement_annuel"]
            if not ABONNEMENT_RANGE[0] <= abo <= ABONNEMENT_RANGE[1]:
                errors.append(f"{option} {power} : abonnement {abo} € hors bornes")
            if previous is not None and abo <= previous:
                errors.append(f"{option} {power} : abonnement {abo} € non croissant")
            previous = abo
            for key, value in entry.items():
                if key.startswith("prix_kwh") and not KWH_RANGE[0] <= value <= KWH_RANGE[1]:
                    errors.append(f"{option} {power} : {key} = {value} €/kWh hors bornes")
    return errors


def build(today):
    data, starts = {}, set()
    tables = fetch_tables()
    for option, (label, columns) in OPTIONS.items():
        grid = current_grid(tables[option], today)
        if not grid:
            sys.exit(f"Aucune grille en vigueur trouvée pour {label}")
        data[option] = {}
        for p in sorted(grid):
            row = grid[p]
            starts.add(parse_date(row["DATE_DEBUT"]))
            entry = {"abonnement_annuel": dec(row["PART_FIXE_TTC"], 2)}
            for key, col in columns.items():
                entry[key] = dec(row[col], 4)
            data[option][f"{p}kva"] = entry
    return data, max(starts)


def render(data):
    """Même mise en forme que le fichier historique : une puissance par ligne."""
    out = ["{"]
    options = list(data.items())
    for i, (option, powers) in enumerate(options):
        out.append(f'    "{option}": {{')
        items = list(powers.items())
        for j, (power, entry) in enumerate(items):
            fields = ", ".join(f'"{k}": {v}' for k, v in entry.items())
            comma = "," if j < len(items) - 1 else ""
            key = f'"{power}":'
            out.append(f"        {key:<8} {{ {fields} }}{comma}")
        out.append("    }" + ("," if i < len(options) - 1 else ""))
    out.append("}")
    return "\n".join(out) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--date", type=date.fromisoformat, default=date.today(),
                        help="date de référence (par défaut : aujourd'hui)")
    args = parser.parse_args()

    data, start = build(args.date)
    errors = validate(data)
    if errors:
        sys.exit("Données incohérentes, rien n'a été écrit :\n- " + "\n- ".join(errors))
    JSON_PATH.write_text(render(data), encoding="utf-8")

    label = f"{start.day} {MOIS[start.month - 1]} {start.year}"
    readme = README_PATH.read_text(encoding="utf-8")
    readme = re.sub(r"Dernière mise à jour: .*", f"Dernière mise à jour: {label}", readme)
    README_PATH.write_text(readme, encoding="utf-8")

    print(start.isoformat())


if __name__ == "__main__":
    main()
