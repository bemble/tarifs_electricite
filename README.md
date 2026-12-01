# tarifs_electricite

> Tarifs de l'électricité au format JSON.

Selon les abonnements choisis, le tarif de l'énergie n'évolue que rarement, il est donc plus simple d'avoir ces données en "dure" au format JSON que d'aller parser les données fournie par data.gouv.fr, au format CSV, chaque jour.

Format:
```json
{
    "nom_option": {
        "<puissance>": {"abonnement_annuel": <prix_abonnement>, "prix_kwh<[plus de details]": <prix du kwh pour cette option, cette puissance>}
        ...
    }
}
```

## edf_bleu.json

Tarif Bleu EDF pour les particuliers ([grille tarifaire](https://particulier.edf.fr/content/dam/2-Actifs/Documents/Offres/Grille_prix_Tarif_Bleu.pdf)).

Les données sont générées à partir de l'[historique des tarifs réglementés publié par la CRE](https://www.data.gouv.fr/fr/datasets/5d31900f8b4c41338237ac8f/). L'abonnement annuel est celui de la CRE ; il peut différer de quelques centimes du prix mensuel EDF × 12. L'option Base n'est disponible que de 3 à 15 kVA.

Dernière mise à jour: 1 août 2026

### Mise à jour

```sh
python3 scripts/update_tarifs.py
```

Le script n'a pas de dépendance. Il récupère la grille en vigueur à la date du jour (ou à celle passée avec `--date AAAA-MM-JJ`) et réécrit `edf_bleu.json`. Il met aussi à jour la ligne « Dernière mise à jour » ci-dessus avec la date d'entrée en vigueur de la grille.

Avant d'écrire quoi que ce soit, le script vérifie que les données sont cohérentes : puissances présentes, prix du kWh entre 0,05 et 2 €, abonnements entre 50 et 2 000 € et croissants avec la puissance. Sinon, il s'arrête sans rien modifier.

Un workflow GitHub Actions le lance chaque lundi. Si les tarifs ont changé et que les vérifications passent, il crée une pull request avec le nouveau `edf_bleu.json` et le README mis à jour, puis la merge automatiquement. Si quelque chose ne va pas, le workflow échoue et GitHub prévient par e-mail ; rien n'est publié.

## Utilisation

### Home Assistant

Il suffit de configurer l'intégration Restful. Par exemple, pour les tarifs tempo, dans le fichier `configuration.yaml`:

```yaml
rest:
  - resource: https://raw.githubusercontent.com/bemble/tarifs_bleu_edf/main/edf_bleu.json
    method: GET
    scan_interval: 40000
    sensor:
      - unique_id: tarif_kwh_hc_bleu
        name: Tarif Tempo Bleu Heures creuses
        value_template: "{{value_json.tempo['6kva'].prix_kwh_hc_bleu}}"
        unit_of_measurement: EUR/kWh
      - unique_id: tarif_kwh_hp_bleu
        name: Tarif Tempo Bleu Heures pleines
        value_template: "{{value_json.tempo['6kva'].prix_kwh_hp_bleu}}"
        unit_of_measurement: EUR/kWh
      - unique_id: tarif_kwh_hc_blanc
        name: Tarif Tempo Blanc Heures creuses
        value_template: "{{value_json.tempo['6kva'].prix_kwh_hc_blanc}}"
        unit_of_measurement: EUR/kWh
      - unique_id: tarif_kwh_hp_blanc
        name: Tarif Tempo Blanc Heures pleines
        value_template: "{{value_json.tempo['6kva'].prix_kwh_hp_blanc}}"
        unit_of_measurement: EUR/kWh
      - unique_id: tarif_kwh_hc_rouge
        name: Tarif Tempo Rouge Heures creuses
        value_template: "{{value_json.tempo['6kva'].prix_kwh_hc_rouge}}"
        unit_of_measurement: EUR/kWh
      - unique_id: tarif_kwh_hp_rouge
        name: Tarif Tempo Rouge Heures pleines
        value_template: "{{value_json.tempo['6kva'].prix_kwh_hp_rouge}}"
        unit_of_measurement: EUR/kWh
```