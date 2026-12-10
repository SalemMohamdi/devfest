# SATIM Pulse · État des données et EDA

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

- [Heatmap des 168 cases heure × jour](../data/processed/eda/02_heatmap_hour_weekday.png)
- [Volumes mensuels et couverture des heures-séries](../data/processed/eda/02_monthly_volume.png)
- [Profils horaires normalisés par série](../data/processed/eda/02_channel_profiles.png)
- [Volumes moyens par banque × canal](../data/processed/eda/03_bank_channel.png)
- [Associations aux événements et support](../data/processed/eda/04_event_effects.png)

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

La MAE est exprimée en transactions par heure-série. Sur les points terminaux, LightGBM réduit la part des fausses alertes aux trois horizons, de **84,25 % à 32,18 %**, **82,60 % à 38,46 %**, puis **83,73 % à 36,21 %**. Le rappel monte de **9,59 % à 14,62 %** à +1 h, puis recule de **10,53 % à 5,43 %** à +24 h et de **10,22 % à 2,54 %** à +168 h. La décision opérationnelle dépend donc aussi du coût des pics manqués. Les scores de la baseline concordent avec ceux du rejeu précédent sur les mêmes origines et points observés. [Graphique du benchmark](../data/processed/ml4/benchmark_terminal.png)

Les deux commandes ont pris **235,19 s** pour l’entraînement et **105,03 s** pour l’évaluation réussie, soit **5 min 40 s** au total. Le premier essai d’évaluation a rencontré un conflit entre l’option pandas `observed` et la colonne de même nom au moment de calculer les totaux bancaires. L’accès explicite à la colonne et un test dédié corrigent le problème. Le rejeu a ensuite été exécuté sur les mêmes boosters. La suite complète donne **107 tests réussis**.

Les boosters provisoires et leur manifeste se trouvent dans `ml/artifacts/tmp/ml4/`. Les prédictions horaires de benchmark et les métriques locales détaillées par banque et canal sont générées dans `data/processed/ml4/`. Le fichier `ml/artifacts/metrics.json` présente les résultats agrégés par horizon et par canal. Les trois boosters ont été rechargés depuis leurs fichiers texte et ont conservé les mêmes prédictions sur l’échantillon de contrôle.

```powershell
.venv/Scripts/python.exe -m ml.train
.venv/Scripts/python.exe -m ml.evaluate
.venv/Scripts/python.exe -m pytest ml/tests backend/tests -q
```
