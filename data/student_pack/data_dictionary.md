# Dictionnaire des Données — Hackathon « Transaction Forecast »
*(DevFest Alger 2026 — GDG Alger / ESI • Contexte Monétique Algérienne)*

## 1. Conventions générales
* **Nature des données** : Jeu **100 % synthétique et anonymisé** (conforme au §9 du cahier des charges). Aucune donnée personnelle, aucun identifiant de porteur (PAN) ni aucune transaction unitaire ne figure dans les fichiers. Les volumes reflètent un scénario pédagogique inspiré du paiement électronique en Algérie et ne constituent pas des statistiques officielles d'un opérateur.
* **Fuseau horaire** : `Africa/Algiers` (`UTC+01:00` fixe toute l'année, sans passage à l'heure d'été). Tous les horodatages respectent la norme ISO 8601 (`YYYY-MM-DDTHH:MM:SS+01:00`).
* **Périmètre temporel** :
  * **Historique d'entraînement** : `2025-01-01T00:00:00+01:00` au `2026-10-31T23:00:00+01:00` (16 056 heures).
  * **Calendrier (`calendar_events.csv`)** : `2025-01-01` au `2026-12-31` (inclut les événements connus ou estimés de fin 2026).
  * **Période d'évaluation finale (conservée par le jury)** : `2026-11-01T00:00:00+01:00` au `2026-11-30T23:00:00+01:00` (720 heures).
* **Horizons de prévision attendus (§4 du cahier des charges)** : prochaine heure (`+1h`), prochaines 24 heures (`+24h`) et prochains 7 jours (`+168h`), avec estimation de l'incertitude.

---

## 2. Description des fichiers et colonnes

### `banks.csv`
Référentiel des 5 banques anonymisées participantes (`BNK_01` à `BNK_05`). `BNK_01` et `BNK_02` servent de banques de démonstration.
* `bank_id` (string) : Identifiant unique de l'établissement.
* `bank_name` (string) : Libellé descriptif anonymisé.
* `bank_type` (string) : Typologie (`publique grande`, `publique`, `privée`, `postale`).
* `market_share` (float) : Part de marché initiale indicative (somme = 1,00).
* `annual_growth_rate` (float) : Taux de croissance organique nominal.
* `capacity_tx_per_hour` (int, tx/h) : Capacité nominale horaire de l'infrastructure de la banque.
* `primary_regions` (string) : Grandes régions algériennes d'implantation principale de la banque (`Centre`, `Ouest`, `Est`, `Sud`).
* `weight_Centre`, `weight_Ouest`, `weight_Est`, `weight_Sud` (float) : Répartition géographique indicative de l'activité de la banque par grande région (somme = 1,00).
* `share_TPE`, `share_GAB`, `share_ECOMMERCE`, `share_MOBILE`, `share_GUICHET` (float) : Mix structurel par canal.
* `launch_<CANAL>` (ISO 8601) : Date d'ouverture du canal pour l'établissement (aucun volume enregistré avant cette date).

### `users.csv`
Comptes fictifs permettant de simuler la gestion des rôles et le cloisonnement des données (§5.3 et §9).
* `user_id` (string) : Identifiant compte (`USR_ADM_00`, `USR_B01_ADM`, `USR_B01_U01`, ...).
* `role` (string) : `administrateur_central`, `administrateur_banque`, ou `utilisateur_banque`.
* `bank_id` (string) : Banque de rattachement (vide pour `administrateur_central`).
* `full_name`, `email`, `created_at` : Métadonnées du compte fictif.

### `transactions_hourly_train.csv`
Agrégats horaires de transactions par banque et par canal sur la période d'entraînement.
* `timestamp_hour` (ISO 8601) : Début de la tranche horaire (`UTC+01:00`).
* `bank_id` (string) : Identifiant de la banque (`BNK_01` à `BNK_05`).
* `channel` (string) : Canal monétique (`TPE`, `GAB`, `ECOMMERCE`, `MOBILE`, `GUICHET`).
* `tx_count` (int/float, transactions) : Nombre total de transactions initiées sur l'heure (`approved_count + declined_count`).
* `approved_count` (int/float, transactions) : Nombre d'opérations acceptées.
* `declined_count` (int/float, transactions) : Nombre d'opérations refusées.
* `amount_dzd` (float, DZD) : Montant total en Dinars Algériens des opérations **acceptées uniquement**.

### `calendar_events.csv`
Calendrier centralisé des événements récurrents et ponctuels en Algérie (`2025-01-01` au `2026-12-31`, §5.1).
* `event_id` (string) : Identifiant unique (`CAL_xxxx`).
* `title` (string) : Intitulé de l'événement.
* `category` (string) : `jour férié national`, `fête religieuse`, `Ramadan`, `rentrée scolaire`, `salaires/pensions/prestations`, `sport`, `soldes et campagnes commerciales`, `activité touristique`, `échéance administrative ou financière`.
* `start_datetime`, `end_datetime` (ISO 8601) : Fenêtre temporelle de l'événement.
* `scope` (string) : Périmètre géographique (`national`, `Centre (Alger)`, `Ouest (Oran)`, `Est (Constantine, Sétif)`, `Littoral (...)`, `Grand Sud (...)`).
* `channels_concerned` (string) : Liste des canaux concernés (séparés par des virgules).
* `expected_impact` (string) : Estimation qualitative (`faible`, `moyen`, `élevé`).
* `description`, `source` (string) : Contexte et source officielle (dates religieuses algériennes vérifiées d'après le Ministère des Affaires Religieuses ; dates lunaires futures en statut `estimé`).
* `validation_status` (string) : `confirmé`, `estimé`, ou `proposé`.
* `confidence_level` (float, `[0, 1]`) : Niveau de confiance sur la date et l'occurrence.
* `responsible_user` (string) : Référence vers `users.csv`.

### `declared_events.csv`
Événements opérationnels déclarés par les banques participantes (§5.2).
* `declared_event_id` (string) : Identifiant unique (`DEC_xxxx`).
* `bank_id` (string) : Banque déclarante.
* `created_by` (string) : Utilisateur déclarant (`users.csv`).
* `title`, `event_type`, `start_datetime`, `end_datetime`, `channels_concerned`, `declared_impact`, `description`.
* `declared_at` (ISO 8601) : Horodatage de soumission.
* `visibility` (string) : `publié_immédiatement`, `soumis_validation`, ou `organisation_uniquement`.
* `validation_status` (string) : `approuvé`, `rejeté`, ou `en_attente`.
* `validated_by`, `validated_at` : Acteur et date de validation (vide si `en_attente`).

### `event_audit_log.csv`
Journal d'audit chronologique traçant les créations, révisions (impact, dates) et décisions de validation/rejet sur le calendrier et les événements déclarés.
* `audit_id`, `entity_type`, `entity_id`, `action`, `actor_user_id`, `action_timestamp`, `field_changed`, `old_value`, `new_value`, `comment`.

### `peak_labels_train.csv`
Étiquettes historiques de pics, maintenances et anomalies connus sur la période d'entraînement.
* `label_id`, `start_datetime`, `end_datetime`, `bank_id` (vide = national), `channel`, `label_type` (`pic_événement`, `pic_inexpliqué`, `incident_baisse`, `maintenance`), `linked_event_id`.

---

## 3. Règles métier et bonnes pratiques attendues
1. **Cloisonnement inter-banques (§5.3 et §9)** : Un utilisateur d'une banque ne doit jamais accéder aux données confidentielles ni aux événements `organisation_uniquement` d'une autre banque.
2. **Audit des données** : Réalisez votre propre contrôle qualité et analyse exploratoire avant d'entraîner vos modèles.
3. **Validation et test (§5.4 du cahier des charges)** : N'oubliez pas de mettre en place votre propre jeu/protocole de test sur l'historique fourni afin d'évaluer rigoureusement vos modèles avant l'évaluation finale sur la période réservée au jury.
