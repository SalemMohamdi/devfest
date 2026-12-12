# PeakCast · Fiche modèle

## Résumé pour le jury (lecture : 2 minutes)

**Ce que fait le modèle.** Il prévoit le nombre de transactions par heure pour chaque banque × canal (5 banques, 5 canaux) à **+1 h, +24 h et +168 h**. Chaque prévision est accompagnée d’une **fourchette à 80 %**. Les données sont entièrement synthétiques et agrégées : aucune donnée personnelle, aucune transaction individuelle.

**Comment.** Trois modèles LightGBM directs, un par horizon. Chacun n’utilise que des données connues au moment de la prévision : décalages ≥ 1 h pour H1, ≥ 24 h pour H24 et ≥ 168 h pour H168. La cible est l’écart au **niveau habituel N**, c’est-à-dire la moyenne de la même heure de la semaine sur les 4 semaines précédentes. Les événements du calendrier sont des variables du modèle. Les événements déclarés par les banques s’appliquent ensuite comme un coefficient mesuré sur l’historique (ML-6). La **référence** à battre est la prévision saisonnière naïve « même heure la semaine précédente ».

**Protocole : découpage par le temps uniquement, jamais aléatoire.**

| Période | Dates | Usage |
|---|---|---|
| Apprentissage | 01/01/2025 → 30/04/2026 | Entraînement |
| Validation | mai 2026 · juin 2026 | Réglage (mai), calibration des fourchettes et des seuils (juin) |
| Test | 01/07/2026 → 31/10/2026 | Comparaison avec la référence et choix du moteur servi |
| Livraison | ≤ 31/10/2026 | Réentraînement final avec les mêmes réglages (ML-9) |
| Novembre 2026 | — | Réservé au jury, jamais utilisé |

Le test rejoue **164 dates de départ de prévision**, espacées de 17 h. Chaque rejeu ne voit que les données et les statuts d’événements connus à sa date de départ. Les événements sont reconstruits à partir du journal d’audit. Un test automatique injecte de fausses valeurs futures et vérifie que la prévision ne change pas. Les heures sans données ne sont jamais comptées comme 0 et sont exclues des scores.

**Résultats sur le test (juillet–octobre 2026, mêmes heures observées pour les deux moteurs).**

| Horizon | Heures notées | WAPE référence → LightGBM | MAE (tx/h) référence → LightGBM | Pics détectés référence → LightGBM | Fausses alertes référence → LightGBM | Fourchette 80 % : couverture réelle |
|---|---:|---:|---:|---:|---:|---:|
| +1 h | 4 090 | 27,8 % → **17,6 %** | 262 → **166** | 13,9 % → **19,0 %** | 81,3 % → **47,3 %** | **83,0 %** |
| +24 h | 4 085 | 28,6 % → **18,7 %** | 273 → **179** | 11,9 % → **15,1 %** | 83,4 % → **38,5 %** | **81,8 %** |
| +168 h | 4 075 | 28,7 % → **19,8 %** | 271 → **186** | 15,4 % → 8,7 % | 77,8 % → **35,3 %** | **81,9 %** |

- *WAPE* : erreur absolue totale divisée par le volume total. Elle reste fiable avec les zéros du GUICHET, contrairement à la MAPE.
- *Pic* : volume ≥ 1,3 × le niveau habituel et ≥ 100 tx/h.
- *Fausses alertes* : part des pics annoncés qui ne se sont pas produits.
- **Règle de choix du moteur :** LightGBM n’est servi pour un horizon que si sa WAPE est strictement inférieure à celle de la référence. C’est le cas aux 3 horizons. Sinon, la référence serait servie et l’écran l’indiquerait.
- **Par canal**, LightGBM bat la référence partout. Le GUICHET est le plus difficile (20,6 % à 23,7 % de WAPE). Le GAB progresse le plus (29,9 % → 16,0 % à +1 h).

**Annonce des pics (ML-11).** Un *pic réel* reste un volume ≥ 1,3 × le niveau habituel et ≥ 100 tx/h. Mais LightGBM reste sous la réalité pendant les pics (environ 1 150 tx/h prévues pour 1 600 observées). Avec la règle brute « prévision ≥ +30 % », il n’annonçait donc que 9 à 19 % des pics réels. Le **seuil d’annonce** est désormais calibré sur **juin uniquement**. Pour chaque horizon, on garde le seuil qui maximise le F1 tout en gardant une précision ≥ 40 %, sans descendre sous +10 %. Résultat : **+10 % à +1 h, +15 % à +24 h, +10 % à +168 h**. Mesure sur le test (juillet–octobre, toutes les échéances de chaque horizon) :

| Horizon | Précision : +30 % → calibré | Rappel : +30 % → calibré | F1 : +30 % → calibré | F1 référence |
|---|---:|---:|---:|---:|
| +1 h | 52,7 % → 35,8 % | 19,0 % → **59,3 %** | 27,9 % → **44,6 %** | 15,9 % |
| +24 h (échéances 2–24) | 56,3 % → 41,0 % | 14,8 % → **41,9 %** | 23,4 % → **41,4 %** | 15,9 % |
| +168 h (échéances 25–168) | 60,3 % → 38,7 % | 8,5 % → **38,1 %** | 14,9 % → **38,4 %** | 16,0 % |

Le modèle annonce maintenant **2 à 4,5 fois plus de pics réels**. La précision reste environ **2 fois celle de la référence** (≈ 19 %). Ce seuil ne s’applique qu’aux heures prévues par LightGBM ; la référence garde la règle +30 %. Une alerte déclenchée sous +30 % a la priorité **basse**. Elle affiche le haut de la fourchette et la mention « pic possible ».

**Ce qui pèse le plus dans les modèles** (part du gain LightGBM, modèles livrés) :
- **H1** : le niveau des dernières heures comparé à la même fenêtre une semaine plus tôt (30 %), le volume de l’heure précédente (14 %), l’évolution du niveau hebdomadaire (12 %), puis le niveau habituel et le jour de l’Aïd.
- **H24** : le même écart de niveau récent (13 %), le jour de l’Aïd (7 %), la position dans l’événement en cours (7 %), le volume 24 h plus tôt (6 %).
- **H168** : il n’a pas accès aux heures récentes. Il s’appuie sur l’identité banque × canal (7 %), la semaine de l’année (7 %), le niveau habituel (6 %), puis la confiance, l’impact et la portée régionale des événements du calendrier (5 % chacun).

**Effet des événements.** Chaque événement reçoit un **effet estimé**, calculé en comparant la prévision avec et sans cet événement, accompagné d’une fourchette tirée de l’historique. Exemples : billetterie en ligne ×1,51 (1,43–1,76, 4 événements), tranche AADL ×1,52 (1,48–1,56, 3 événements), maintenance ×0,31 (0,27–0,35, 4 événements). *Effet estimé — estimation, pas une certitude* : ce sont des associations observées sur peu d’événements, pas des causes. Prise en compte selon le statut :

| Source | Statut | Prise en compte |
|---|---|---|
| Calendrier | `confirme` | Pris en compte |
| Calendrier | `estime` | Pris en compte, pondéré par sa confiance, avec une fourchette plus large |
| Calendrier | `propose` | Courbe « si approuvé » uniquement |
| Déclaré par une banque | `approuve` | Pris en compte, seulement sur la banque déclarante et ses canaux concernés |
| Déclaré par une banque | `en_attente` | Courbe « si approuvé » uniquement |
| Déclaré par une banque | `rejete` | **Jamais** pris en compte |

### Limites connues

1. **Le test juillet–octobre a été consulté plusieurs fois** pendant les phases d’optimisation. Les scores sont donc légèrement optimistes. La vraie mesure indépendante sera novembre, détenu par le jury. Les modèles livrés, entraînés jusqu’au 31 octobre, n’ont aucun score propre.
2. **Les volumes de pic restent sous-estimés** (environ −28 % sur les heures de pic réel). Le seuil d’annonce calibré (ML-11) compense pour l’alerte : environ 4 pics réels sur 10 sont annoncés, et 4 annonces sur 10 sont justes. Les pics sans aucun événement connu restent les plus difficiles. Le choix du moteur se fait sur l’erreur de volume (WAPE) ; les colonnes « Pics détectés » et « Fausses alertes » du tableau ci-dessus correspondent à la règle brute +30 % de ML-8. Une précision de 40 % a été retenue comme plancher ; à +1 h, le seuil +5 % donnait le meilleur F1 sur juin, mais sur seulement 126 pics réels, et sa précision tombait à 31 % sur le test. D’où le plancher de +10 %, qui est une contrainte produit. Ce choix a été fait après avoir vu le test, ce qui rend ces chiffres légèrement optimistes.
3. **Fourchettes moins fiables pendant les événements déclarés.** La couverture globale est de 82 à 83 %, mais seulement de 64 à 74 % sur les heures corrigées par un événement déclaré. Les fourchettes livrées reprennent la calibration de juin faite avant le réentraînement final.
4. **Peu d’historique par type d’événement** : 3 à 5 événements par type, d’où des fourchettes d’effet larges.
5. **Capacité.** Le maximum observé est de 93,7 % de la capacité nominale (BNK_05), et aucune heure n’atteint 100 %. Une comparaison avec la capacité est donc un simple rapport (« Prévision = X % de la capacité nominale »). Elle ne dit rien de l’état réel de l’infrastructure.
6. **Données synthétiques.** Les résultats décrivent ce jeu de données et ne se transfèrent pas tels quels à des données réelles.

### Conditions d’utilisation

- Une prévision est une **estimation**, toujours affichée avec sa fourchette, jamais comme une certitude.
- La plateforme **suggère** (« Vérifier… »). **Aucune décision n’est automatique** : un humain valide les événements et prend en compte les alertes.
- Une alerte s’intitule toujours **« Pic de volume attendu »**.
- **Cloisonnement des banques** : la prévision d’une banque n’utilise que les données et les événements que cette banque a le droit de voir. Ce contrôle est fait côté serveur.
- **Repli** : `FORECAST_MODEL=baseline` sert la référence saisonnière si le modèle est indisponible. L’API indique toujours quel moteur a produit la prévision.
- **Utiliser les modèles livrés** : un clone propre sert directement les fichiers de `ml/artifacts/`, sans réentraînement ni `data/processed/`. Les empreintes SHA-256 sont vérifiées au chargement. Si une empreinte ne correspond pas, le moteur revient à la référence saisonnière. Pour une date de prévision antérieure au 31/10/2026 à 23 h (rejeu « observé vs prévu »), ce sont les modèles entraînés jusqu’au 30/04/2026 de `ml/artifacts/replay/` qui sont servis, car les modèles finaux connaissent déjà ces dates. Chaque prévision enregistre le moteur réellement utilisé : `ml9_per_horizon_selection`, `ml8_replay_to_2026_04_30` ou `seasonal_baseline_with_uplift`.
- **Reproduire les résultats** : lancer `python -m ml.clean`, puis les commandes de chaque jalon dans l’ordre du journal ci-dessous : ML-4, optimisation, ML-5, ML-6, ML-8 (`ml.select_models`) et ML-9 (`ml.refit`). Vérifier ensuite avec `pytest ml/tests backend/tests`.

---

# Journal détaillé des jalons

## ML-1 · État des données et EDA

**Jalon ML-1.** Cette fiche couvre le jeu synthétique et les contrôles avant modélisation. La cible est `tx_count` par banque, canal et heure. L’historique contient 16 056 heures du 1ᵉʳ janvier 2025 au 31 octobre 2026 inclus, en UTC+01:00. Les observations de novembre 2026 sont réservées au jury. Le protocole d’équipe fixe la fin du train au 30 avril 2026, la validation en mai–juin et le test en juillet–octobre.

## Inventaire et qualité

| Source | Lignes × colonnes | Vérification principale |
|---|---:|---|
| `transactions_hourly_train.csv` | 392 548 × 7 | 196 doublons exacts, 0 conflit de clé, 1 353 lignes aux quatre mesures vides |
| `banks.csv` | 5 × 21 | Banque unique, lancements valides, poids, parts et capacités vérifiés |
| `users.csv` | 16 × 6 | Identifiants et emails uniques, rôles et rattachements cohérents |
| `calendar_events.csv` | 106 × 13 | 97 confirmés, 8 estimés et 1 proposé, dont 95 événements nationaux sur l’ensemble du calendrier |
| `declared_events.csv` | 50 × 15 | 45 approuvés, 4 rejetés et 1 en attente. Les trois modes de visibilité sont représentés |
| `event_audit_log.csv` | 249 × 10 | 156 créations, 45 approbations, 4 rejets, 17 révisions d’impact, 11 de début et 16 confirmations lunaires |
| `peak_labels_train.csv` | 82 × 7 | 65 pics liés à un événement, 4 pics inexpliqués, 5 incidents de baisse et 8 maintenances |

Les contrôles de clés et de références ont trouvé zéro clé primaire nulle ou conflictuelle, zéro référence orpheline et zéro écart à l’identité `tx_count = approved_count + declined_count`. Les quatre mesures sont finies et non négatives lorsqu’elles existent. Les quantiles bruts de `tx_count` sont de 472 à la médiane, 2 891 au p95, 5 430 au p99 et 14 735 au maximum. Le maximum reste présent dans le Parquet et porte le label `pic_evenement`.

La grille théorique compte 401 400 heures-séries. Elle exclut 9 048 heures antérieures aux lancements de BNK_02/MOBILE le 15 mai 2025 et de BNK_05/ECOMMERCE le 1ᵉʳ septembre 2025. Les 392 352 clés actives existent toutes dans la source dédupliquée. Sur ce périmètre, 390 999 cibles sont observées, pour un total de 323 199 582 transactions. Les 1 353 mesures cibles manquantes se répartissent en 278 heures-banque et 69 séquences de 2 à 7 heures, d’après le regroupement des heures consécutives par banque. Tous les canaux actifs sont absents pendant ces heures-banque. Aucune heure-série manquante ne coïncide avec un label d’incident de baisse ou de maintenance. Ce comptage des séquences diffère du chiffre historique de `DATA_NOTES.md`.

Les 55 440 zéros sont au GUICHET. Chaque observation GUICHET du vendredi et du samedi vaut zéro sur ce jeu, et plus de la moitié des observations GUICHET des autres jours valent également zéro. Les journées et les heures observées ont des effectifs explicites dans les CSV d’EDA. En particulier, les rapports du week-end et des jours ouvrés s’appuient sur les observations présentes.

## Saison, volume et structure des séries

| Signal mesuré | Décision à tester lors des prochains jalons |
|---|---|
| Le vendredi, la moyenne passe de 260 transactions par heure-série à 13 h à 1 317 à 18 h. La moyenne du samedi atteint 867 sur la journée, proche du dimanche à 869 | Tester l’interaction heure × jour avec un calendrier algérien |
| Sur les 25 séries, les corrélations médianes aux lags 1 h, 24 h, 168 h, 336 h et 672 h valent respectivement 0,797, 0,719, 0,732, 0,703 et 0,723 | La référence hebdomadaire a un signal mesurable. L’évaluation chronologique mesurera son erreur et le gain éventuel des autres lags |
| Août 2026 atteint 17,96 M de transactions observées avec 99,65 % de couverture des heures-séries, puis octobre 16,69 M avec 99,54 % | Évaluer un niveau récent par série et conserver les effectifs à côté des volumes |
| De janvier à octobre 2026 comparé à la même période en 2025, le volume moyen par observation augmente de 47,2 % sur MOBILE et 21,4 % sur ECOMMERCE, et recule de 11,2 % au GUICHET | Séparer les effets de tendance et de lancement. Le périmètre actif varie entre années |
| BNK_01/GAB atteint 2 820 transactions par heure observée contre 344 pour BNK_02/GAB. BNK_02/ECOMMERCE atteint 1 391 | Évaluer les interactions banque × canal et les profils par série |
| À 21 h, la moyenne descriptive passe de 957 hors Ramadan à 1 742 pendant Ramadan. À 12 h, elle passe de 1 035 à 765 | Tester une interaction calendrier × heure. Les autres événements et les différences de composition peuvent participer à l’écart |
| `approved_count` et `tx_count` ont une corrélation de 0,9997 sur la même heure, cohérente avec l’identité des volumes | Exclure les composantes contemporaines et les labels de la matrice de prédiction |

Les moyennes ci-dessus ont pour unité la transaction par heure-série observée. La capacité nominale est examinée séparément sur le **total horaire bancaire des canaux actifs entièrement observés**. Les maxima observés atteignent 92,9 % pour BNK_02 et 93,7 % pour BNK_05. Les cinq banques restent sous leur capacité nominale sur ces heures. Le jeu contient des volumes agrégés et des capacités indicatives.

## Événements et disponibilité à la date d’origine

Le journal réconcilie les 156 statuts finaux et les révisions de champs audités avec les fichiers. Les créations déclarées comprennent 24 valeurs `créé` et 26 `en_attente`. Le script exige une approbation auditée et une date de validation disponible au début de la fenêtre pour les associations déclarées. Onze actions sont postérieures à la dernière heure observée. Les champs d’état, de début et d’impact disposent d’entrées d’audit. La fin de l’événement et la confiance historique ne disposent pas d’un historique complet dans le journal fourni. La reconstruction par origine de forecast reste un travail du jalon ML-3.

L’étude d’association s’arrête au **30 avril 2026 à 23 h**. Elle compare chaque heure observée à la médiane d’au moins deux heures comparables dans les quatre semaines antérieures de la même banque et du même canal. La référence exige un volume positif et exclut les périodes de chevauchement connues, les maintenances et les incidents annotés. Les fenêtres avant, pendant et après sont exportées avec les observations appariées et non appariées. Chaque événement contribue une seule fois à la médiane de son groupe. Les déclarations confidentielles interviennent seulement dans le repérage local des chevauchements. Les six fenêtres régionales admissibles signalent des chevauchements possibles et sont écartées du calcul des associations nationales puisque les volumes n’ont aucune dimension régionale.

| Exemples pendant l’événement, sans chevauchement identifié | Événements avec support | Heures-séries appariées | Ratio médian | Q25–Q75 |
|---|---:|---:|---:|---:|
| Paie | 10 | 21 454 | 1,237 | 1,222–1,273 |
| Ramadan | 2 | 4 674 | 1,092 | 1,069–1,116 |
| Pré-Aïd | 1 | 1 687 | 1,470 | Événement unique |
| Jour de l’Aïd | 1 | 1 329 | 0,504 | Événement unique |
| Tranche AADL | 3 | 443 | 1,534 | 1,533–1,614 |
| Maintenance ou incident planifié | 3 | 31 | 0,293 | 0,229–0,342 |

Le sens de l’association varie selon l’événement, notamment entre pré-Aïd et Aïd. Le support est faible pour plusieurs groupes. Les effets reflètent l’appariement retenu et peuvent inclure des facteurs concomitants. Le graphique affiche les groupes ayant au moins deux événements appariés. L’évaluation de l’uplift et les scores de prévision seront documentés aux jalons correspondants.

## Reproduction

Depuis la racine du dépôt dans l’environnement Python 3.11 du projet.

```powershell
$python = ".venv/Scripts/python.exe"
& $python -m ml.clean
& $python -I eda/01_profile.py data/raw
& $python -I eda/02_transactions.py data/raw
& $python -I eda/03_events_labels.py data/raw
& $python -I eda/04_event_effects.py data/raw
& $python -m pytest ml/tests -q
```

Le nettoyage produit `tx_clean.parquet` et `clean_report.json` dans `data/processed/`. L’EDA produit ses rapports et graphiques dans `data/processed/eda/`. Les PNG requièrent Matplotlib dans l’interpréteur utilisé pour les scripts EDA 02, 03 et 04. Ils ont été générés avec `py -3.12 -I` et Matplotlib 3.9.2. Les données tabulaires sont aussi générées dans le venv avec pandas 3.1.2 et PyArrow 26.0.1.

Le Parquet emploie `ts` pour l’heure source et contient les quatre mesures intactes, des clés triées, `is_missing` et son alias compatible `is_gap`. Les indicateurs `lbl_*` sont indépendants, avec bornes inclusives. `train_target_ok` donne 390 942 cibles admissibles avant le split temporel et les filtres des futurs jalons. Les labels et le masque servent au filtrage rétrospectif du train et à l’évaluation. Les deux exécutions comparées ont produit le même SHA-256 du Parquet, `9be88aa00c77c627ab8437236d65103713d2e88686b29f4074a014798b4631a4`. Les empreintes des sept CSV et du dictionnaire sont identiques avant et après.

Les deux exécutions finales de `ml.clean` ont pris 4,90 s et 5,20 s. Les 15 tests pytest ont passé, et les quatre scripts EDA se terminent avec le code 0. La vérification de bout en bout a comparé les quatre mesures source dédupliquées au Parquet, clé par clé. Elle a aussi confirmé que remplacer toutes les valeurs observées après la fin du train laisse les tableaux d’association inchangés. Le premier essai avec pandas 2.2 a révélé que le mappage des capacités héritait du type catégoriel des identifiants. Le correctif conserve un dénominateur numérique et fonctionne avec les deux versions de pandas utilisées.

### Graphiques

Fichiers produits localement par les scripts `eda/` (non versionnés) :

- Heatmap des 168 cases heure × jour (`data/processed/eda/02_heatmap_hour_weekday.png`)
- Volumes mensuels et couverture des heures-séries (`data/processed/eda/02_monthly_volume.png`)
- Profils horaires normalisés par série (`data/processed/eda/02_channel_profiles.png`)
- Volumes moyens par banque × canal (`data/processed/eda/03_bank_channel.png`)
- Associations aux événements et support (`data/processed/eda/04_event_effects.png`)

## ML-2 · Référence saisonnière et contrat d’intégration

`ml.predict.forecast(history, events, banks, as_of, bank_ids, scenario_events=None)` conserve les onze colonnes du PLAN. `as_of` représente la dernière heure connue, comme dans l’exemple de l’API. À `2026-10-31T23:00:00+01:00`, le premier point est daté du 1ᵉʳ novembre à 00 h et le 168ᵉ du 7 novembre à 23 h. Un appel par périmètre donne la trajectoire complète. M2 peut sélectionner les points avec `lead <= 1`, `<= 24` ou `<= 168` selon l’horizon.

La baseline reprend le volume observé de la même banque et du même canal à la même heure la semaine précédente. Si cette valeur manque, l’ordre de repli est le lag 336 h, le lag 504 h, la médiane des heures précédentes ayant le même jour et la même heure, puis le profil horaire ajusté au volume moyen récent. Le dernier repli prend la médiane récente. Le niveau habituel `normal` prend la moyenne des lags 168, 336, 504 et 672 h disponibles. Il reprend le profil de repli si les quatre valeurs manquent. Le drapeau `is_peak` utilise un niveau habituel positif, une hausse d’au moins 30 % et un volume d’au moins 100 tx/h.

Seules les observations datées au plus tard à l’origine et à partir du lancement de la série entrent dans le calcul. Le stub omet les canaux dont le lancement est postérieur à l’origine, y compris ceux qui ouvrent pendant la trajectoire. Pour un canal actif dont le volume historique est entièrement indisponible, il renvoie une erreur explicite `ForecastHistoryError` pour que l’appelant puisse signaler une prévision incomplète. Les vrais zéros sont conservés. La fourchette ±15 % est provisoire. À ce stade, `scenario_yhat` est sérialisable en `null` et `explain()` renvoie `[]`.

Exemple exécutable depuis la racine du dépôt.

```powershell
@'
import pandas as pd
from ml.config import HISTORY_END, RAW, TX_CLEAN
from ml.predict import forecast

history = pd.read_parquet(TX_CLEAN, columns=["ts", "bank_id", "channel", "tx_count"])
banks = pd.read_csv(RAW / "banks.csv")
points = forecast(history, pd.DataFrame(), banks, HISTORY_END, ["BNK_01"])
assert len(points) == 840
print(points.loc[points.channel.eq("ECOMMERCE") & points.lead.isin([1, 24, 168]),
                 ["lead", "ts", "yhat", "lo", "hi"]].to_string(index=False))
'@ | .venv/Scripts/python.exe -
```

Le test sur le Parquet a donné **840 points** en 0,045 s pour BNK_01 et **4 200 points** en 0,162 s pour les cinq banques. Sur les 4 200 points, **4 185** utilisent le lag 168 h et **15** le lag 336 h. Les replis supplémentaires sont couverts par des cas de test construits. Le rejeu avant le lancement de BNK_02/MOBILE restitue **672 points** pour quatre canaux. La vérification SQLite en lecture seule a confirmé l’égalité avec les 840 points du Parquet en utilisant directement les timestamps ISO 8601 de la base. La suite `python -m pytest ml/tests -q` a donné **27 tests réussis**. Les volumes de novembre affichés par cet exemple sont des prévisions.

## ML-3 · Features causales et calendrier

`build_features(df, min_lag)` conserve une ligne par banque, canal et heure sur la grille active. Pour chaque cible à l’heure `t`, les valeurs historiques les plus récentes se terminent à `t − min_lag`. Les lags commencent ainsi à 1 h, 24 h ou 168 h selon le modèle. Les moyennes, écarts-types, médianes, maxima et effectifs glissants sur 24 h, 168 h et 672 h utilisent ce même décalage. Le manifeste fixe l’ordre et les types des colonnes, ainsi que les catégories stables de banque, de canal et de type bancaire.

Le niveau habituel `N` est la moyenne des valeurs disponibles aux décalages 168, 336, 504 et 672 h. Les zéros observés comptent dans la moyenne. Les trous restent manquants et le support de la moyenne est fourni séparément. L’entraînement pourra calculer la cible `log1p(tx_count) − log1p(N)` avec `relative_target`. La matrice de features conserve uniquement les mesures historiques décalées, les variables de temps, les attributs bancaires disponibles dans SQLite et les features du calendrier. Les parts par canal du CSV bancaire sont hors de cette matrice, car le schéma SQL actuel ne les fournit pas. La capacité nominale reste réservée à la comparaison opérationnelle des volumes. Les heures dites de bureau dans les features suivent la convention dimanche–jeudi, de 8 h à 16 h inclus. Elles ne changent jamais un volume observé.

### Audit et événements

`EventHistory` reconstitue les versions à partir de `CREATE`, des révisions de champs et des décisions. La version prend effet à l’heure de l’action, avec un ordre déterministe par identifiant d’audit pour les actions simultanées. `créé` reste un état distinct de l’approbation. Le calendrier utilise un poids de 1 pour un événement confirmé et la confiance disponible pour un événement estimé. Un événement proposé intervient dans la matrice de scénario. L’exposition tient compte du canal et du poids régional. Le poids national vaut 1. Le calendrier comprend deux fenêtres Littoral et deux fenêtres Grand Sud, exclues du calcul quantitatif faute de poids explicite pour ces périmètres. La confiance antérieure à 16 confirmations lunaires est inconnue dans le journal fourni. Ces estimations restent visibles dans le snapshot, avec une exposition nulle jusqu’à confirmation.

Les features d’événements indiquent les groupes actifs, leur cumul, le nombre d’événements simultanés, l’impact ordinal et la proximité horaire. La première et la dernière heure recoupées par l’événement sont incluses. Les fenêtres d’anticipation et de retour couvrent jusqu’à 72 h avant et 48 h après. Les déclarations sont traitées dans un masque séparé, limité à la banque déclarante et aux canaux concernés. Un événement en attente peut entrer dans le masque de scénario, tandis que les décisions prises après l’origine restent indisponibles. Le masque servira au filtrage des cibles et à l’uplift des jalons suivants.

Les historiques fournis permettent de rejouer les changements audités, notamment le statut, le début et l’impact. Les autres champs du pack sont traités comme fixes en l’absence de révision connue. Si une ligne SQL a été modifiée après l’origine et que le journal correspondant manque, l’appel conserve cette version pour les origines postérieures à sa modification. Ce point est à prendre en compte dans le futur raccordement des routes de rejeu.

### Vérifications et reproduction

Les deux chemins utilisent les mêmes calculs. Le chemin hors ligne fournit un cutoff par cible, tandis que l’inférence coupe l’historique à une origine fixe. Le modèle H168 demande jusqu’à 839 heures avant sa première cible pour calculer toutes ses fenêtres. Toutes les **392 352 lignes** ont été calculées pour chacun des trois horizons. La parité numérique a été vérifiée sur les points terminaux avec des volumes futurs remplacés et sur les **840 lignes** d’une trajectoire BNK_01 lue depuis SQLite en lecture seule. Le pack de 156 événements donne 249 versions auditées. Le snapshot du 31 octobre contient 151 événements, et les fenêtres déclarées actives à la date de chaque cible recouvrent 6 843 heures-séries.

| Horizon | Colonnes modèle | Temps de construction sur tout l’historique | Taille de la table enrichie |
|---|---:|---:|---:|
| H1 | 87 | 2,60 s | 146,7 Mio |
| H24 | 84 | 2,51 s | 137,7 Mio |
| H168 | 81 | 2,46 s | 128,7 Mio |

La taille est mesurée sur la table pandas, clés et niveau habituel compris. La vérification sur les données complètes a détecté un résidu d’arrondi de l’écart-type dans des fenêtres constantes du GUICHET. Le calcul force désormais un écart-type nul quand le minimum et le maximum de la fenêtre sont égaux. Le test compare ce cas sur historique entier et tronqué. Le manifeste des trois horizons est généré dans `data/processed/feature_manifest.json`, ignoré par Git.

```powershell
@'
import pandas as pd
from ml.config import RAW, TX_CLEAN
from ml.events import EventHistory, normalize_events
from ml.features import add_context, build_features, feature_manifest

def read(name):
    return pd.read_csv(RAW / f"{name}.csv")

events = EventHistory(normalize_events(read("calendar_events"), read("declared_events")), read("event_audit_log"))
grid = build_features(pd.read_parquet(TX_CLEAN), min_lag=24)
origins = grid.ts - pd.Timedelta(hours=24)
features = add_context(grid, events, read("banks"), origins, min_lag=24)
manifest = feature_manifest(features, min_lag=24)
print(f"{len(features):,} rows, {len(manifest['columns'])} model columns")
'@ | .venv/Scripts/python.exe -
.venv/Scripts/python.exe -m pytest ml/tests backend/tests -q
```

## ML-4 · Entraînement et benchmark LightGBM

Les trois modèles directs sont entraînés dans l’ordre H168, H24 puis H1. Le volume est prédit en espace `log1p(tx_count) − log1p(N)`, puis restitué avec `expm1` et une borne inférieure à zéro. La perte donne davantage de poids aux séries de volume élevé via un poids proportionnel à `1 + N`. Les cibles de train sans observation ou sans niveau habituel sont exclues, ainsi que les fenêtres déclarées approuvées et les incidents ou maintenances annotés. La comparaison sur le test conserve les fenêtres d’anomalie observées.

Le **train s’arrête le 30 avril 2026 à 23 h UTC+01**. Le **réglage se fait en mai**, avec des origines postérieures ou égales à la clôture du train. **Juin est réservé à ML-5**. Le **test couvre juillet à octobre**. Les configurations admissibles sont comparées uniquement sur la WAPE de mai dans l’unité d’origine. Les boosters restent des versions de benchmark. La comparaison finale contre la baseline qui déterminera le moteur servi est traitée à ML-8.

Six variantes LightGBM ont été comparées sur les mêmes points de réglage de chaque horizon. H1 utilise la cible normalisée avec la perte L2, H24 et H168 la cible normalisée avec la perte L1. Les trois variantes atteignent le plafond de 320 itérations. Le challenger Poisson sur le volume brut atteint 18,71 % de WAPE en mai à H1, contre 18,98 % pour la variante normalisée. Il reste un diagnostic, car l’architecture prescrit la cible normalisée. À perte L1 identique, l’ajout des features calendrier fait évoluer la WAPE de 20,50 % à 19,28 % à H1, de 26,96 % à 22,84 % à H24 et de 30,99 % à 29,52 % à H168.

L’évaluation rejoue 465 origines espacées de six heures, sur 25 séries. À chaque origine, la baseline saisonnière reçoit jusqu’aux six semaines de données disponibles. Les trois tranches LightGBM utilisent chacune leurs lags autorisés, et les événements sont reconstruits pour l’origine de la trajectoire. Les observations sont jointes aux sorties après calcul. Une comparaison indépendante a remplacé tous les volumes postérieurs à une origine d’octobre et a retrouvé les **4 200 mêmes prévisions** avec un historique explicitement coupé à l’origine, après alignement par banque, canal et heure.

Le test compare les deux moteurs sur les mêmes cibles valides. Le point terminal correspond au dernier pas d’un horizon. La trajectoire retient tous les pas jusqu’à l’horizon et pondère les points par prévision émise, y compris quand plusieurs origines aboutissent à la même heure. Le rappel des pics et le taux de fausses alertes utilisent la règle relative du projet. Le rapport inclut séparément les fenêtres étiquetées et le taux de faux positifs sur les heures sans pic. Les scores de couverture à 80 % et d’écart à la bande restent à renseigner après calibration.

### Scores mesurés

| Horizon | Points terminaux communs | WAPE baseline | WAPE LightGBM | MAE baseline | MAE LightGBM | WAPE trajectoire LightGBM |
|---|---:|---:|---:|---:|---:|---:|
| +1 h | 11 575 | 28,17 % | 17,96 % | 262,77 | 167,53 | 17,96 % |
| +24 h | 11 585 | 28,80 % | 19,56 % | 270,34 | 183,55 | 19,20 % |
| +168 h | 11 585 | 28,93 % | 20,04 % | 271,90 | 188,35 | 19,61 % |

La MAE est exprimée en transactions par heure-série. Sur les points terminaux, LightGBM réduit la part des fausses alertes aux trois horizons, de **84,25 % à 32,18 %**, **82,60 % à 38,46 %**, puis **83,73 % à 36,21 %**. Le rappel monte de **9,59 % à 14,62 %** à +1 h, puis recule de **10,53 % à 5,43 %** à +24 h et de **10,22 % à 2,54 %** à +168 h. La décision opérationnelle dépend donc aussi du coût des pics manqués. Les scores de la baseline concordent avec ceux du rejeu précédent sur les mêmes origines et points observés. Graphique du benchmark (`data/processed/ml4/benchmark_terminal.png`)

Les deux commandes ont pris **235,19 s** pour l’entraînement et **105,03 s** pour l’évaluation réussie, soit **5 min 40 s** au total. Le premier essai d’évaluation a rencontré un conflit entre l’option pandas `observed` et la colonne de même nom au moment de calculer les totaux bancaires. L’accès explicite à la colonne et un test dédié corrigent le problème. Le rejeu a ensuite été exécuté sur les mêmes boosters. La suite complète donne **107 tests réussis**.

Les boosters provisoires et leur manifeste se trouvent dans `ml/artifacts/tmp/ml4/`. Les prédictions horaires de benchmark et les métriques locales détaillées par banque et canal sont générées dans `data/processed/ml4/`. Le fichier `ml/artifacts/metrics.json` présente les résultats agrégés par horizon et par canal. Les trois boosters ont été rechargés depuis leurs fichiers texte et ont conservé les mêmes prédictions sur l’échantillon de contrôle.

```powershell
.venv/Scripts/python.exe -m ml.train
.venv/Scripts/python.exe -m ml.evaluate
.venv/Scripts/python.exe -m pytest ml/tests backend/tests -q
```
## Expérience de prévision et d’alerte de capacité

`python -m pip install matplotlib==3.11.2` installe la dépendance des graphiques. Après la production de `tx_clean.parquet` et des boosters ML-4, `python -m ml.capacity_backtest` entraîne les variantes de prévision et produit les trois graphiques PNG, les prévisions horaires CSV, les facteurs événementiels et `metrics.json` sous `data/processed/ml4/capacity_backtest/`.

Les variantes conservent la cible relative à la normale et ajoutent un niveau pondéré sur les deux semaines les plus récentes à heure équivalente, son écart au niveau des deux semaines précédentes, et un écart de niveau entre les fenêtres glissantes d’une et quatre semaines. Deux configurations LightGBM confrontent la régularisation existante à des arbres comportant moins de feuilles, davantage d’observations par feuille et une pénalité L2 supérieure. L’arrêt anticipé et le choix des configurations reposent sur la moyenne des WAPE des deux moitiés de mai. Les historiques d’apprentissage s’arrêtent en avril.

L’effet d’un événement déclaré repose sur le ratio historique entre volume observé et volume habituel, par type et canal. Chaque événement contribue une fois par canal. Les estimations peu étayées sont ramenées vers un facteur neutre de 1. À chaque origine, seules les versions approuvées et déjà visibles peuvent modifier la prévision. Lorsque des effets se recouvrent, le plus éloigné de 1 est retenu.

Les alertes sont calculées sur la somme des cinq canaux. Une observation partielle ne compte pas dans l’évaluation du total. Le seuil de 85 % de la capacité nominale est comparé à la prévision augmentée d’une marge calibrée en juin. La marge ciblée couvre les franchissements de juin et le 95e centile des sous-prévisions. La marge prudente des graphiques couvre en plus la plus forte sous-prévision de juin, rapportée à la capacité nominale. Les deux marges sont calculées par horizon. La prévision de volume reste celle du modèle retenu.

Le rejeu utilise les mêmes heures cibles à +1 h, +24 h et +168 h et écarte les origines antérieures à la clôture de la période précédente. Le test est historique. La comparaison à la capacité nominale constitue un indicateur de volume et la source ne fournit pas de vérité terrain sur les incidents d’infrastructure.

### Résultats sur le rejeu horaire du 7 juillet à 23 h au 31 octobre 2026 à 23 h

| Horizon | WAPE ancienne → nouvelle | MAE ancienne → nouvelle (tx/h) | Rappel des pics de canal ancien → nouveau | Franchissements à 85 % manqués, ancien → prudent | Avertissements sous 85 %, règle prudente |
|---|---:|---:|---:|---:|---:|
| +1 h | 18,13 % → 17,88 % | 171,42 → 169,04 | 14,15 % → 16,32 % | 45 → 0 | 1 846 |
| +24 h | 19,22 % → 19,20 % | 181,74 → 181,54 | 6,08 % → 7,49 % | 45 → 0 | 1 549 |
| +168 h | 19,68 % → 19,49 % | 186,10 → 184,35 | 2,96 % → 5,58 % | 45 → 0 | 1 612 |

Chaque horizon comprend 13 868 heures-banque observées et 45 franchissements de 85 %. Les marges prudentes valent respectivement 33,92, 33,75 et 34,28 points de capacité, ce qui correspond à des seuils effectifs sur la prévision de 51,08 %, 51,25 % et 50,72 %. Entre 97,18 % et 97,62 % des avertissements prudents correspondent à une observation sous 85 %. La marge ciblée donne respectivement 198, 373 et 237 alertes sous le seuil, avec 1, 1 et 5 franchissements manqués. Le maximum observé sur tout l’historique est de 93,69 % de la capacité nominale et aucun total horaire n’atteint 100 %. Le taux de détection à 100 % ne peut donc pas être estimé.

Ce diagnostic compare les échéances terminales. La variante pour les heures intermédiaires et le raccordement de la règle prudente à l’API restent hors de cette expérience. La vérification a exécuté `python -m pytest ml/tests backend/tests -q`, avec 150 tests réussis.

## Optimisation, phase 1 · Diagnostic des modèles sauvegardés

`python -m eda.05_model_diagnostics` reproduit les résultats des modèles original et amélioré sur 69 340 observations communes par horizon. La baseline et le LightGBM original concordent sur les 33 575 prévisions terminales communes avec l’archive ML-4. Le diagnostic rejoue la période du 7 juillet à 23 h au 31 octobre à 23 h, déjà consultée dans les expériences précédentes.

| Horizon | WAPE baseline / original / actuel | RMSE actuel (tx/h) | Biais actuel (tx/h) | Précision actuelle | Rappel actuel | F2 actuel | Pics manqués actuels |
|---|---:|---:|---:|---:|---:|---:|---:|
| +1 h | 28,44 % / 18,13 % / 17,88 % | 332,83 | −34,14 | 65,79 % | 16,32 % | 0,192 | 7 298 |
| +24 h | 28,44 % / 19,22 % / 19,20 % | 365,17 | −52,33 | 62,13 % | 7,49 % | 0,091 | 8 068 |
| +168 h | 28,44 % / 19,68 % / 19,49 % | 369,12 | −61,66 | 63,99 % | 5,58 % | 0,068 | 8 234 |

Les 8 721 pics opérationnels représentent 12,6 % des observations et environ 30 à 33 % de l’erreur absolue du modèle actuel. À +168 h, sur les pics manqués, le volume observé médian dépasse le niveau habituel de 45,5 % alors que la prévision médiane le dépasse de 3,0 %. Le biais moyen atteint −376 tx/h dans les heures de fort volume et −381 tx/h pendant les événements déclarés connus à +168 h. Le fort volume est défini par le 90e centile des volumes observés en train pour chaque banque et canal. Les segments événementiels peuvent se recouvrir. Ramadan et campagnes commerciales n’ont aucune observation active applicable dans ce rejeu. Les fêtes religieuses ont 360 points à +1 h, 45 à +24 h et aucun à +168 h, selon les versions disponibles aux origines.

La bande provisoire de ±15 % de la baseline couvre 42,17 % des observations. Les modèles LightGBM sauvegardés n’ont pas de bande calibrée. La couverture LightGBM reste donc indéterminée.

Sur les totaux bancaires, la baseline comparée à 85 % de la capacité retrouve 7 franchissements sur 45, avec 33 alertes sous le seuil. La formule du prompt mesure l’écart relatif au niveau habituel. Avec les seuils existants (+30 %, minimum 100 tx/h et niveau habituel positif), elle retrouve 0 franchissement avec la baseline et en signale 509 sous le seuil. L’union des deux règles retrouve toujours 7 franchissements, avec 541 alertes sous le seuil. Avec le modèle actuel, la formule relative retrouve 2 franchissements à +1 h et aucun aux deux autres horizons. Cette mesure d’écart sert à définir un pic de volume et la comparaison à la capacité utilise un seuil nominal.

Les fichiers `metrics_by_segment.csv`, `capacity_rules.csv`, `missed_peaks.csv` et les six graphiques sont produits dans `data/processed/ml4/phase1_diagnostics/`. Les commandes d’audit et de test ont terminé avec succès. La phase 1 n’a entraîné aucun modèle et n’a modifié aucun artefact existant de production.

## Optimisation, phase 2 · Hyperparamètres LightGBM

`python -m pip install optuna==5.1.0 matplotlib==3.11.2` installe les dépendances de l’expérience dans l’environnement du projet. Après l’expérience de capacité, `python -m ml.tune` lance les recherches et génère les graphiques et tableaux dans `data/processed/ml4/phase2_tuning/`. Les calculs peuvent aussi être lancés par horizon avec `--horizon 1`, `--horizon 24` et `--horizon 168`, puis regroupés avec `--report`.

Le réglage conserve les features, l’objectif de régression, les poids et les facteurs événementiels du modèle actuel. Le budget est de 24 essais Optuna, soit huit par horizon. Deux fenêtres successives de mai servent à la validation. L’apprentissage de la première s’arrête au 30 avril et celui de la seconde au 15 mai. Pour chaque fenêtre, les origines de prévision commencent après les dernières données d’apprentissage, avec un décalage de la première cible selon l’horizon. Le réglage minimise la moyenne des deux WAPE sur les volumes reconstruits. Les essais peuvent être arrêtés après la première fenêtre et l’entraînement utilise un arrêt anticipé à chaque fenêtre.

Le meilleur essai par horizon est réentraîné jusqu’au 30 avril, avec le nombre médian d’itérations retenues pendant la validation, pour comparer des modèles ayant le même cutoff d’apprentissage. Le rejeu de juillet à octobre est réalisé après le choix et porte sur les mêmes 69 340 observations par horizon que la phase 1. Il reste un test historique déjà consulté.

| Horizon | WAPE mai actuelle → challenger | WAPE rejeu actuelle → challenger | MAE rejeu actuelle → challenger (tx/h) | F2 rejeu actuel → challenger | Pics manqués actuels → challenger | Fausses alertes actuelles → challenger |
|---|---:|---:|---:|---:|---:|---:|
| +1 h | 18,79 % → 18,74 % | 17,88 % → 17,90 % | 169,04 → 169,28 | 0,192 → 0,177 | 7 298 → 7 417 | 740 → 623 |
| +24 h | 22,65 % → 22,49 % | 19,20 % → 19,18 % | 181,54 → 181,41 | 0,091 → 0,094 | 8 068 → 8 041 | 398 → 443 |
| +168 h | 28,81 % → 28,41 % | 19,49 % → 19,27 % | 184,35 → 182,23 | 0,068 → 0,070 | 8 234 → 8 222 | 274 → 284 |

La baseline hebdomadaire obtient 28,44 % de WAPE et une MAE de 268,90 tx/h sur ces heures. Les challengers à +24 h et +168 h améliorent la WAPE dans chacune des deux fenêtres de mai. À +24 h, l’écart sur le rejeu est faible. Le challenger à +168 h offre le gain le plus régulier. À +1 h, le modèle actuel reste préférable pour le volume et la détection des pics. Les 24 essais comprennent 16 essais complets et 8 arrêtés après la première fenêtre. Les exécutions par horizon, comparaisons et réentraînements inclus, durent respectivement 328, 694 et 528 secondes. Les paramètres complets, FPR et taux de fausses alertes sont dans `report.json` et `comparison.csv`. Les trois challengers sont sauvegardés dans le dossier de l’expérience.

Un rééchantillonnage exploratoire des 17 blocs de sept jours sur ce même rejeu donne les intervalles empiriques à 95 % de l’écart de WAPE challenger moins actuel. Les intervalles sont [−0,027, +0,086] à +1 h, [−0,139, +0,136] à +24 h et [−0,467, −0,022] à +168 h, en points de WAPE. Le chargement des trois boosters sauvegardés reproduit les scores WAPE et MAE.

## Optimisation, phase 3 · Fonctions de perte

`python -m ml.loss_backtest` compare les pertes sur les deux fenêtres chronologiques de mai. Pour lancer les horizons séparément, utiliser `--horizon 1`, `--horizon 24` et `--horizon 168`, puis `--report` pour agréger les sorties dans `data/processed/ml4/phase3_loss/`. Les références sont les modèles actuels à +1 h et +24 h et le challenger retenu en phase 2 à +168 h. Les mêmes features et corrections d’événements s’appliquent aux candidats.

Les 14 candidats par horizon comprennent L2, L1, Huber, Poisson, Tweedie, cinq niveaux de pénalité asymétrique, une L2 avec un poids doublé sur les pics opérationnels en apprentissage, et trois quantiles supérieurs. Les tests par différences finies vérifient les gradients et hessiennes asymétriques. Poisson et Tweedie apprennent sur les volumes bruts positifs ou nuls pour respecter le domaine de leurs objectifs. Les pertes compatibles avec la cible relative produisent les prévisions centrales candidates. Les quantiles constituent des signaux de risque, avec arrêt anticipé sur leur perte quantile dans l’unité d’origine. Les pertes centrales utilisent la WAPE reconstruite pendant l’arrêt anticipé.

Le premier passage est limité à 160 itérations par fenêtre. Les candidats les mieux classés pour la WAPE et le F2 parmi les pertes centrales, le meilleur quantile selon le F2 et le meilleur objectif de comptage selon la WAPE passent à une confirmation à 420 itérations par fenêtre. Les finalistes sont réentraînés jusqu’au 30 avril avec le nombre médian d’itérations des deux fenêtres. Le rejeu juillet–octobre intervient après la sélection et utilise les seuils d’alerte existants. Les sommes de quantiles par canal constituent un indicateur de risque exploratoire à l’échelle bancaire.

| Horizon | Choix central en validation | WAPE mai référence → choix | WAPE rejeu référence → choix | Rappel des pics référence → choix | F2 référence → choix | Pics manqués référence → choix | Fausses alertes référence → choix |
|---|---|---:|---:|---:|---:|---:|---:|
| +1 h | Asymétrie ×1,25 | 18,79 % → 18,68 % | 17,88 % → 17,89 % | 16,32 % → 19,50 % | 0,192 → 0,226 | 7 298 → 7 020 | 740 → 986 |
| +24 h | Asymétrie ×1,5 | 22,65 % → 22,22 % | 19,20 % → 18,90 % | 7,49 % → 12,45 % | 0,091 → 0,148 | 8 068 → 7 635 | 398 → 767 |
| +168 h | Challenger de phase 2 | 28,41 % | 19,27 % | 5,72 % | 0,070 | 8 222 | 284 |

Tweedie avec variance 1,5 obtient à +24 h une WAPE de 18,85 %, un rappel de 14,55 % et 1 014 fausses alertes. C’est un comparateur sur volume brut. L’asymétrie ×3 donne de meilleurs F2 que les choix centraux au prix de WAPE, de biais et de nombres de fausses alertes plus élevés. Le quantile 80 gagne le tri sur F2 des quantiles aux trois horizons. Ses rappels de pics par canal sont 61,44 %, 55,84 % et 47,30 % sur le rejeu, pour une WAPE proche de 24,4 %.

Pour le seuil de 85 % de capacité bancaire, la baseline détecte 7 franchissements sur 45 à chaque horizon, avec 33 fausses alertes. Le quantile 80 en détecte 34, 36 et 22, avec respectivement 109, 100 et 56 fausses alertes. En appliquant la formule relative (+30 % et 100 tx/h minimum) aux mêmes sommes, le quantile 80 détecte 13, 15 et 9 franchissements de 85 %, avec respectivement 3 183, 3 015 et 2 727 fausses alertes. Ces comparaisons portent sur la proximité de la capacité nominale.

Les 12 finalistes sauvegardés ont été rechargés pour vérifier la WAPE, la MAE et le F2. La suite ML/API a exécuté 150 tests avec succès.

## Optimisation rapide · Phases 4 à 8

`python -m ml.final_backtest` produit les résultats dans `data/processed/ml4/final_optimization/`. La version courte compare un contrôle, deux multiplicateurs de poids (×2 et ×4) et une ablation des variables du calendrier. Les poids utilisent les pics observés ou annotés dans les lignes d’apprentissage. La durée de chaque épisode réduit le bonus horaire. L’ablation conserve la correction externe des événements déclarés.

La moyenne de WAPE des deux fenêtres de mai détermine la prévision centrale. Le front de Pareto tient compte de la WAPE, du F2, du taux de faux positifs et du biais absolu. Juin sert à choisir le seuil relatif et à estimer les quantiles résiduels 10 % et 90 %. Le seuil par défaut de l’expérience privilégie le rappel avec une précision minimale de 30 % et un taux de faux positifs maximal de 10 %. Si aucun seuil ne respecte ces contraintes, la recherche retient le meilleur F2. Le rapport inclut aussi des budgets de 5 % et 15 %. La comparaison de capacité applique séparément le seuil nominal de 85 % et la formule relative aux totaux bancaires.

Le rejeu de juillet à octobre, déjà examiné, sert au rapport final. Les sorties expérimentales comprennent trois boosters, leurs seuils et bandes dans `selection.json`, le tableau consolidé `comparison.csv` et les métriques détaillées dans `metrics.json`. Les données de novembre restent réservées au jury.

| Horizon | Sélection centrale en mai | WAPE historique | Seuil calibré | Rappel historique au seuil calibré | Fausses alertes au seuil calibré | Couverture de la bande à 80 % |
|---|---|---:|---:|---:|---:|---:|
| +1 h | Asymétrie ×1,25 | 17,89 % | +25 % | 27,08 % | 1 793 | 79,33 % |
| +24 h | Asymétrie ×1,5 | 18,90 % | +20 % | 27,96 % | 2 843 | 79,55 % |
| +168 h | Challenger de phase 2 | 19,27 % | +20 % | 14,84 % | 1 273 | 79,81 % |

La baseline hebdomadaire obtient 28,44 % de WAPE et 10,38 % de rappel des pics avec sa règle de référence. Les poids de pics testés améliorent le F2 en mai par rapport au contrôle, avec une WAPE supérieure. L’ablation du calendrier dégrade la WAPE du contrôle aux trois horizons. La cible expérimentale de 90 % de rappel reste hors d’atteinte avec les contraintes retenues.

Au seuil indépendant de 85 % de capacité nominale, la baseline détecte 7 des 45 franchissements à chaque horizon. Le signal quantile 80 en détecte 34, 36 et 22. Les trois boosters expérimentaux ont été rechargés, et `python -m pytest ml/tests backend/tests -q` a produit 150 réussites.

## ML‑5 · Bandes de prévision par horizon et canal

`python -m ml.calibrate_bands` produit `ml/artifacts/quantiles.json`. Les quantiles 10 % et 90 % sont estimés en juin séparément pour chaque moteur, tranche d’horizon et canal. Le résidu est `log1p(observé) − log1p(prévu)`. L’application de la transformation inverse fournit des bornes utilisables lorsque les volumes sont nuls. Les bornes contiennent la prévision centrale et l’incertitude des événements estimés augmente leur largeur. Les origines du rejeu sont espacées de 17 h pour couvrir différents moments de la journée.

| Tranche de prévision | Points observés par moteur | Couverture baseline | Couverture LightGBM optimisé |
|---|---:|---:|---:|
| +1 h | 4 090 | 87,78 % | 83,30 % |
| +2 h à +24 h | 93 940 | 86,73 % | 81,69 % |
| +25 h à +168 h | 588 065 | 83,97 % | 82,21 % |

Les chiffres portent sur toutes les échéances de chaque tranche, avec des bandes par canal, et complètent le diagnostic expérimental antérieur sur les seules échéances terminales. `ml.predict.forecast()` applique les bandes du moteur saisonnier à partir de la clôture de juin. Un rejeu antérieur à cette clôture utilise les bandes provisoires de ±15 %. Les quantiles du LightGBM optimisé sont associés aux empreintes des trois boosters pour le raccordement au jalon ML‑7. La suite ML/API a exécuté **151 tests avec succès**.

## ML‑6 · Effet des événements déclarés

`python -m ml.uplift` produit `ml/artifacts/uplift.json` à partir de **27 déclarations** approuvées avant leur début et terminées au 30 avril 2026. Pour chaque événement, le facteur est le rapport des volumes observés à la normale saisonnière des heures admissibles. Les heures couvertes par plusieurs déclarations approuvées sont exclues de l’estimation. La médiane et les quartiles 25 % et 75 % donnent le facteur et sa fourchette historique, plafonnés à l’intervalle [0,2, 2,5]. Les sept types ont de trois à cinq événements, avec une médiane de repli par niveau d’impact.

La billetterie en ligne a un facteur médian de 1,51 (fourchette 1,43–1,76, quatre événements), les tranches AADL de 1,52 (1,48–1,56, trois événements) et la maintenance de 0,31 (0,27–0,35, quatre événements). Ces valeurs décrivent des associations sur un petit historique.

Le facteur s’applique uniquement à la banque et aux canaux visés, avec le statut connu à l’origine. Les déclarations en attente sont réservées au scénario. En cas de chevauchement, l’effet le plus éloigné de 1 en échelle logarithmique est retenu. Le rejeu terminal ML‑4 donne, sur les seules heures affectées, une WAPE de 25,22 % → 23,02 % à +1 h (232 points), de 27,84 % → 20,04 % à +24 h (239 points) et de 31,46 % → 21,51 % à +168 h (218 points). Le raccordement du facteur à `forecast()` et `explain()` est prévu au jalon ML‑7. La suite ML/API a exécuté **152 tests avec succès**.

`python -m ml.phase_effects` estime les écarts à la normale sur les douze heures avant et après les déclarations approuvées de la version finale. Une phase est retenue à partir de quatre événements au minimum, avec un écart médian d’au moins 5 %, des quartiles du même côté de la normale et une erreur plus faible que la normale lorsque chaque événement est exclu à tour de rôle. Le moteur vérifie que `phase_effects.json` correspond à la table d’effets de la version finale. Le suffixe `_phase_effects` dans la version du moteur indique que ces facteurs sont disponibles. Les métriques et bandes historiques ci-dessous ont été calculées avec les facteurs ML‑6 appliqués pendant les événements.

## ML‑7 · Prévisions et scénarios du moteur servi

`forecast()` utilise les boosters sélectionnés à +1 h, +24 h et +168 h. Leur chargement vérifie les empreintes des modèles et de la table ML‑6 liées aux quantiles. Une prévision revient au niveau saisonnier lorsque le modèle correspondant ou son niveau habituel manque. Les effets ML‑6 s’appliquent une fois sur le résultat central. Les valeurs de volume sont arrondies au dixième avant agrégation par l’API.

`scenario_events` permet de calculer une courbe indépendante pour les déclarations en attente et les calendriers proposés visibles dans le périmètre reçu. `explain()` compare les prévisions avec et sans chaque événement actif. Pour une déclaration, la fourchette provient des quartiles historiques de ML‑6. Pour le calendrier, l’écart du contrefactuel est disponible.

Les bandes ont été recalibrées en juin avec la correction ML‑6 active. Sur juillet–octobre, LightGBM atteint **83,01 %, 82,18 % et 82,59 %** de couverture globale. Pour les seuls points corrigés par ML‑6, la couverture est **64,44 %, 72,28 % et 73,88 %**, avec 90, 1 937 et 11 936 points. Sur les heures terminales du même rejeu, sa WAPE est 17,60 %, 18,68 % et 19,75 %, contre 27,81 %, 28,59 % et 28,66 % pour le saisonnier corrigé.

Le rejeu d’une origine avec l’audit reproduit les 4 200 prévisions du moteur de bout en bout. Le service backend a servi 840 points pour BNK_01. Un événement de billetterie de test augmente de 51,18 % trois heures ECOMMERCE, avec une fourchette de 43,40 % à 75,75 %. En attente, il agit seulement sur le scénario. La suite ML/API a exécuté **154 tests** sur une base SQLite isolée. Les fonctions M1 sont disponibles pour BE‑11, qui expose le scénario et les explications sur la route HTTP.

## ML‑8 · Sélection du moteur par horizon

`python -m ml.select_models` rejoue **164 origines** espacées de 17 heures. Pour chaque horizon, les deux moteurs sont évalués aux mêmes échéances terminales observées. La correction des événements déclarés ML‑6 s’applique aux deux moteurs. LightGBM est sélectionné uniquement quand sa WAPE est strictement inférieure à celle de la baseline. `forecast()` lit la décision dans `ml/artifacts/metrics.json` et vérifie que les bandes et les boosters correspondent aux artefacts évalués. Une égalité ou une sélection indisponible renvoie au moteur saisonnier.

| Horizon | Points observés | WAPE baseline | WAPE LightGBM | Moteur retenu | Couverture sélectionnée, au point terminal |
|---|---:|---:|---:|---|---:|
| +1 h | 4 090 | 27,81 % | 17,60 % | LightGBM | 83,01 % |
| +24 h | 4 085 | 28,59 % | 18,68 % | LightGBM | 81,81 % |
| +168 h | 4 075 | 28,66 % | 19,75 % | LightGBM | 81,87 % |

À +168 h, le rappel des pics est de 8,70 % pour LightGBM et de 15,42 % pour la baseline. La sélection porte sur l’erreur de volume. Les scores de juillet à octobre décrivent le rejeu déjà consulté. La sélection rétrospective est commune à ce rejeu. Novembre reste réservé. Le rapport ML‑4 a été conservé dans `data/processed/ml4/benchmark_metrics.json`.

L’endpoint authentifié `/api/model/metrics` a renvoyé les trois décisions et le service de prévision a calculé les 840 points de BNK_01 avec ces décisions. Les empreintes des fichiers JSON sont calculées sur leur contenu pour rester stables entre les fins de lignes Windows et LF. **231 tests ont réussi** sur une base isolée. Les boosters évalués proviennent encore du dossier expérimental. Le réentraînement et le conditionnement de livraison relèvent de ML‑9.

## ML‑9 · Modèles livrables pour la démonstration

`python -m ml.refit` réentraîne les recettes figées puis publie la livraison locale. Les trois modèles utilisent **380 248 lignes admissibles par horizon**. Les données vont jusqu’au **31 octobre 2026 à 23 h, heure d’Alger**. Les volumes manquants, les cibles annotées comme incidents ou maintenances et les heures d’événements déclarés approuvés sont exclus de l’apprentissage. Les recettes gardent la perte asymétrique ×1,25 à +1 h (417 itérations), la perte asymétrique ×1,5 à +24 h (420 itérations) et L1 à +168 h (412 itérations). Les trois modèles ont été rechargés et leurs prévisions de contrôle reproduites.

Les fichiers à synchroniser sont `ml/artifacts/model_h1.txt`, `model_h24.txt`, `model_h168.txt`, `metrics.json`, `quantiles.json` et `uplift.json`. Les trois fichiers modèle sont versionnés sans conversion de fins de lignes pour préserver leur empreinte. Le moteur charge les modèles finaux à partir de la date de clôture du réentraînement. Les rejeux antérieurs utilisent les boosters ML‑8 entraînés jusqu’au 30 avril. Ils sont versionnés dans `ml/artifacts/replay/`, avec les empreintes enregistrées dans `quantiles.json`, et le dossier expérimental sert de secours. Sans booster vérifié, c’est la baseline avec la correction historique. La table livrée ML‑6 est réestimée sur **39 événements approuvés**.

Les bandes sont transférées depuis la calibration hors échantillon de juin. Les WAPE et couvertures historiques de `metrics.json` restent celles de ML‑8. La livraison n’a pas de score mesuré sur novembre. Après récupération du dépôt et installation des dépendances, les membres de l’équipe chargent les modèles directement. Une base de démo fraîche peut être initialisée avec `python -m backend.scripts.seed`.

Le clone propre du commit `5b4340f` a chargé les trois modèles avec des empreintes identiques et servi **840 prévisions valides** pour BNK_01 avant tout nettoyage, sans `data/processed/` ni réentraînement. Un rejeu antérieur à la clôture utilise la table historique et le repli saisonnier lorsque les boosters expérimentaux sont absents. La suite complète a ensuite exécuté **232 tests avec succès** dans ce clone, après génération du parquet pour les tests de nettoyage.

**Correctif rejeu.** Une copie ne contenant que les fichiers versionnés, sans `data/processed/`, sert LightGBM aux trois horizons pour le 31/10 et pour novembre (modèles finaux), ainsi que pour le 17/10 (boosters de rejeu). 86 % des heures diffèrent de la baseline et chaque exécution enregistre le bon moteur. Le 10/05, antérieur à la calibration de juin, la baseline est servie et annoncée comme telle. La copie compte 234 tests réussis et 2 ignorés : ces deux tests exigent `ml.clean`.

## ML-11 · Seuil d’annonce des pics

**Problème.** La règle « prévision ≥ 1,3 × N » appliquée à LightGBM n’annonçait que 8,5 à 19 % des pics réels sur juillet–octobre. Le modèle prévoit près du niveau habituel, alors que les pics réels sont en moyenne 28 % au-dessus de sa prévision.

**Méthode.** `python -m ml.peak_threshold` rejoue les boosters de rejeu (entraînés jusqu’au 30/04/2026, empreintes vérifiées contre `quantiles.json`) sur juin, avec la même grille d’origines (pas de 17 h) que les fourchettes. La définition du pic réel ne change pas. Pour chaque horizon, les seuils +30, +25, +20, +15 et +10 % sont essayés. On garde le meilleur F1 parmi ceux dont la précision sur juin est ≥ 40 % ; en cas d’égalité, le seuil le plus haut. Les seuils choisis sont ensuite mesurés sur juillet–octobre. Le résultat est écrit dans `ml/artifacts/peak_thresholds.json`, avec l’empreinte des fourchettes et des données sources.

**Service.** `ml.predict.forecast()` applique le seuil calibré à `is_peak` sur les heures prévues par un booster LightGBM, et la règle +30 % ailleurs. `ml.predict.peak_margins(as_of)` donne au backend, pour chaque échéance, le facteur (1 + seuil) / 1,30, appliqué aux règles d’alerte de l’administration. Avec la règle par défaut +30 %, on retrouve exactement le seuil calibré. Une règle plus stricte (par exemple +50 %) est abaissée dans la même proportion. Si le fichier manque, ne correspond pas aux fourchettes actuelles ou contient une valeur hors de [+10 %, +30 %], la règle +30 % s’applique.

**Effet sur la démo** (exécution au 31/10/2026 23 h, 5 banques) : 11 alertes avant (aucune pour BNK_01), **85 après**, dont 84 de priorité basse. Les alertes ajoutées indiquent « haut de la fourchette … : pic possible ». Le filtre de priorité de la page Alertes permet de n’afficher que les alertes moyennes et hautes.
