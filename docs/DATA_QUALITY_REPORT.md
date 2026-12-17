# Résultats observés le 17 décembre 2026

Les trois profils utilisent des pages réelles openFDA. Les 5, 25 et 108 recherches ont toutes retourné au moins un record. Les noms sélectionnés se recouvrent entre profils. Le rapport par run ne doit pas être additionné aux autres pour mesurer la taille de la base.

| Profil | rid | Réponses individuelles | Documents / versions | NEW | UNCHANGED | Passages | Ingrédients résolus distincts |
|---|---|---:|---:|---:|---:|---:|---:|
| smoke | 13eb2279580243bba19889190a461d6d | 10 | 10 / 10 | 10 | 0 | 220 | 5 |
| replay smoke | 5a3a5ec7c11142d6ac791f73f7f9d43b | 10 | 10 / 10 | 0 | 10 | 220 | 5 |
| development | cac5a25eb48840a0811c0e6ad4efd500 | 25 | 25 / 25 | 20 | 5 | 608 | 24 |
| academic après reprise | f5eac3d0244e4c0094ce6a191d60250b | 108 | 105 / 105 | 80 | 25 | 2 559 | 84 |
| replay academic | d77f48bb1d1d4668a8d47e2b29bddfbe | 108 | 105 / 105 | 0 | 105 | 2 559 | 84 |

Snapshot academic : `f87082bacbe7010d07ff27148e2dca3401700310c847288c1034ba0a85e8ed61`. Les replays relisent les pages locales. Aucun appel openFDA supplémentaire. Smoke utilise deux pages de taille 1 par terme et les autres profils un résultat par terme. Aucun retry openFDA observé.

## Qualité et limites

- Academic contient 3 records répétés et 3 répétitions de texte entre passages. Aucun doublon exact interne à une même section du même document. Trois versions sans RxCUI FDA. Aucun manque pour les autres champs comptabilisés (nom générique, marque, substance, fabricant, set_id, version et date).
- Pour 164 termes distincts après normalisation de casse, RxNorm donne 92 résolutions, 53 ambiguïtés, 6 cas à examiner et 13 non résolus. Les 84 ingrédients distincts sont en dessous de 100. Les 108 recherches ne constituent pas 108 médicaments validés.
- Le premier passage du traitement a rejeté un label trazodone sans section cible. La reprise du même rid a exploité le champ spl_medguide existant. Une erreur historique conservée, zéro rejet final. Aucun texte synthétique dans le corpus.
- Le snapshot academic a été collecté et traité entre 15:37:44 et 15:41:07 UTC, reprise incluse. Le traitement hors transaction et les transactions de la dernière tentative ont respectivement pris environ 1,28 et 0,69 s avec cache. Les durées JSON ne représentent pas le temps cumulé des tentatives.
- Base cumulée avant et après replay academic : 110 documents, 110 versions, 2 657 passages actifs, 2 651 empreintes textuelles distinctes, 84 ingrédients, 134 liens terme–ingrédient, 249 mentions et 2 657 événements. Aucune nouvelle version FDA observée entre les échantillons. Les corrections ont été simulées uniquement en PostgreSQL jetable.

| Profil | Mots min / max | Moyenne / médiane | Passages par document min / médiane / max |
|---|---|---|---|
| smoke | 12 / 420 | 308,94 / 384 | 6 / 23 / 36 |
| development | 2 / 420 | 313,91 / 390 | 5 / 23 / 49 |
| academic | 2 / 420 | 306,83 / 388 | 1 / 23 / 60 |

| Section academic | Passages |
|---|---:|
| clinical_pharmacology | 412 |
| adverse_reactions | 373 |
| warnings_and_cautions | 353 |
| dosage_and_administration | 301 |
| use_in_specific_populations | 262 |
| drug_interactions | 214 |
| pregnancy | 148 |
| indications_and_usage | 137 |
| contraindications | 99 |
| warnings | 80 |
| geriatric_use | 73 |
| boxed_warning | 54 |
| nursing_mothers | 37 |
| active_ingredient | 8 |
| pregnancy_or_breast_feeding | 7 |
| spl_medguide | 1 |
| renal_impairment | 0 |

Un champ absent ne permet aucune conclusion de sécurité. Les tableaux séparés et autres champs non ciblés restent dans la source brute.

## Exemple réel contrôlé

[METFORMIN HYDROCHLORIDE, label openFDA](https://api.fda.gov/drug/label.json?search=id:003ffb4b-1018-4cf7-af05-0eba0097f9d8), set_id `d51f3618-4166-4925-8994-968a653ebc46`, révision 2, effective_time 20220502.

- vid `65272f0307a98fe94f05ddb089f89b91871d211e493ba46f08669d88071731a3`
- pid `00a11b929e43dfad2ffc19e1d3606d76db3ad0f32425daf37cbe09f1874ea463`
- adverse_reactions, paragraphe 0, mots [0,411). Début du texte « 6 ADVERSE REACTIONS ». Empreinte brute de la page smoke `ccc6b445c80868a65362fee036c90ab7b26709797ba85c17209fa32de44a4f48`.

## Vérifications

57 tests réussis dont les 42 de Phase 1. Les tests synthétiques couvrent notamment reprise d’une collecte, reprise après transaction validée, refus d’offsets altérés, rollback, date identique, date et version absentes et version plus ancienne. Le scénario de correction passe de NEW à UNCHANGED puis UPDATED, conserve le texte historique inactif et produit DEACTIVATE et REINDEX. Les profils réels ont été validés contre PostgreSQL et les archives. Build Docker, migration répétée et validation Docker des snapshots smoke et academic réussis. Ruff et mypy réussis. Aucune mesure RAG ou clinique.
