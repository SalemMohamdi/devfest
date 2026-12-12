// fr.js — ALL user-visible French text lives here (owner: M4, the wording guardian).
// Rule: never display a raw API code (e.g. "en_attente"). Use label(group, code).
// Rule: never write "surcharge", "saturation", "overload" — always "Pic de volume attendu".

export const fr = {
  app: {
    name: "PeakCast",
    tagline: "Prévision des volumes de paiement électronique",
    subtitle: "Prévision intelligente des volumes de paiement",
    demoClock: "Horloge de démonstration : l'heure « actuelle » de la plateforme (fin des données disponibles).",
    syntheticData: "Données 100 % synthétiques",
    asOf: "Situation au",
  },

  roles: {
    central_admin: "Administrateur central",
    bank_admin: "Administrateur banque",
    bank_user: "Utilisateur banque",
  },

  channels: {
    ALL: "Tous canaux",
    TPE: "TPE (paiement chez le commerçant)",
    GAB: "GAB (distributeurs)",
    ECOMMERCE: "E-commerce",
    MOBILE: "Paiement mobile",
    GUICHET: "Guichet (agences)",
  },
  channelsShort: { ALL: "Tous", TPE: "TPE", GAB: "GAB", ECOMMERCE: "E-commerce", MOBILE: "Mobile", GUICHET: "Guichet" },

  horizons: { "1h": "+1 h", "24h": "+24 h", "168h": "+7 jours" },
  horizonsLong: { "1h": "Prochaine heure", "24h": "Prochaines 24 heures", "168h": "Prochains 7 jours" },

  // Event statuses (calendar + declared)
  eventStatus: {
    confirme: "Confirmé",
    estime: "Estimé",
    propose: "Proposé",
    en_attente: "En attente de validation",
    approuve: "Approuvé",
    rejete: "Rejeté",
    cree: "Créé",
  },
  eventStatusHelp: {
    confirme: "Date et occurrence certaines. Pris en compte dans la prévision.",
    estime: "Date probable (ex. date lunaire). Pris en compte avec une pondération selon le niveau de confiance.",
    propose: "Proposition non validée. Non pris en compte, visible uniquement en scénario.",
    en_attente: "En attente de l'administration. Non pris en compte, visible uniquement en scénario « si approuvé ».",
    approuve: "Validé. Pris en compte dans la prévision de la banque concernée.",
    rejete: "Refusé. Jamais pris en compte dans la prévision.",
  },

  visibility: {
    public: "Calendrier central",
    publie_immediatement: "Publié immédiatement",
    soumis_validation: "Soumis à validation",
    organisation_uniquement: "Ma banque uniquement",
  },
  visibilityHelp: {
    publie_immediatement: "Visible par tous dès l'enregistrement. Autorisé seulement pour un impact faible (ou moyen pour un administrateur banque) ; sinon l'événement passe en validation.",
    soumis_validation: "L'administration centrale doit approuver l'événement avant qu'il soit publié et pris en compte.",
    organisation_uniquement: "Visible uniquement par votre banque (confidentiel). Validé par l'administrateur de votre banque.",
  },

  impact: { faible: "Faible", moyen: "Moyen", eleve: "Élevé" },
  impactHelp: "L'impact indique l'ampleur attendue, pas le sens : certains événements font baisser les volumes (ex. jour de l'Aïd, maintenance).",

  source: { calendar: "Calendrier central", declared: "Déclaré par une banque" },
  confidential: "Confidentiel",

  // Alerts
  alert: {
    title: "Pic de volume attendu",
    priority: { haute: "Haute", moyenne: "Moyenne", basse: "Basse" },
    status: { nouvelle: "Nouvelle", prise_en_compte: "Prise en compte", remplacee: "Remplacée" },
    horizon: "Horizon",
    reason: "Motif",
    suggestedAction: "Action de vérification suggérée",
    linkedEvents: "Événements liés",
    period: "Période",
    vsNormal: "vs niveau habituel",
    capacity: (pct) => `Prévision = ${pct} % de la capacité nominale (capacity_tx_per_hour)`,
    ack: "Prendre en compte",
    ackComment: "Commentaire (obligatoire)",
    ackedBy: "Prise en compte par",
    noAlerts: "Aucune alerte pour cette sélection.",
    humanDecision: "Suggestion uniquement : la décision revient à un opérateur.",
    bankTotal: "Total banque (tous canaux)",
    pageSubtitle: "Pics de volume attendus détectés par la dernière prévision. Chaque alerte est une estimation à vérifier.",
    ackTitle: "Prendre en compte l'alerte",
    ackPlaceholder: "Ex. : astreinte e-commerce prévenue, approvisionnement GAB vérifié…",
    count: (n) => `${n} alerte${n > 1 ? "s" : ""}`,
    // compact card + details drawer
    vsUsualShort: "vs habituel",
    capacityShort: (pct) => `${pct} % de la capacité nominale`,
    estimated: "Estimation",
    openDetails: (id) => `Ouvrir le détail de l'alerte ${id}`,
    details: "Détail de l'alerte",
    scope: "Périmètre",
    gap: "Écart prévu",
    linkedNone: "Aucun événement déclaré ou calendaire lié à ce pic.",
    showInCalendar: "Voir dans le calendrier",
    showPeriod: "Voir la période dans le calendrier",
    ackDone: "Alerte prise en compte",
    ackHint: "Indiquez la vérification effectuée. Ce commentaire est conservé dans le journal d'audit.",
    // calendar highlight banner
    highlightEvent: (alertId, eventId) => `Événement ${eventId} mis en évidence depuis l'alerte ${alertId}.`,
    highlightPeriod: (alertId) => `Période de l'alerte ${alertId} mise en évidence.`,
    highlightMissing: "Cet événement n'apparaît pas avec les filtres actuels.",
    clearHighlight: "Effacer la mise en évidence",
    backToAlerts: "Retour aux alertes",
  },

  // Forecast & explainability
  forecast: {
    observed: "Observé",
    forecast: "Prévision",
    band: "Fourchette d'incertitude (80 %)",
    baseline: "Référence (même heure la semaine dernière)",
    normal: "Niveau habituel",
    scenario: "Scénario « si approuvé »",
    peak: "Pic de volume attendu",
    deviation: "Écart inhabituel",
    nextPeak: "Prochain pic attendu",
    noPeak: "Aucun pic attendu",
    txPerHour: "tx/h",
    run: "Générer la prévision",
    running: "Calcul en cours…",
    autoRefresh: "Mise à jour automatique : la prévision est recalculée dès qu'un événement est déclaré, modifié, approuvé ou rejeté, ou qu'une règle d'alerte change.",
    effect: (pct, lo, hi) => `Effet estimé : ${pct > 0 ? "+" : ""}${pct} % (fourchette ${lo > 0 ? "+" : ""}${lo} % à ${hi > 0 ? "+" : ""}${hi} %)`,
    effectsTitle: "Effet estimé des événements",
    estimateNote: "Estimation, pas une certitude.",
    disclaimer: "Les prévisions et les effets d'événements sont des estimations. Aucune décision opérationnelle n'est automatisée.",
    beforeLaunch: "Canal non encore ouvert à cette date.",
    replay: "Mode rejeu (comparaison observé / prévision)",
  },

  // Model quality
  model: {
    title: "Qualité du modèle",
    protocol: "Protocole d'évaluation",
    split: { train: "Entraînement", val: "Validation", test: "Test" },
    baselineName: "Référence naïve (même heure, semaine précédente)",
    modelName: "LightGBM",
    catboostName: "Ensemble CatBoost (CatBoost + LightGBM quantiles, calibré)",
    catboostNote: "Mesures de l'équipe sur octobre 2026 (modèles entraînés jusqu'au 30/09/2026). Le modèle LightGBM est mesuré sur juillet–octobre : les chiffres sont proches mais pas sur la même période. Pics : règle « prévision ≥ 1,35 × niveau habituel » ; l'application alerte à +30 % (réglable dans Administration).",
    selected: "Modèle retenu",
    mae: "Erreur moyenne (tx/h)",
    wape: "Erreur relative (WAPE)",
    peakRecall: "Pics détectés",
    falseAlarm: "Taux de fausses alertes",
    coverage: "Couverture de la fourchette 80 %",
    featureImportance: "Facteurs les plus influents",
    limits: "Limites connues",
    // BUG-04: French names of the model inputs (metrics.json feature_importance). Families use featureLabel() below.
    features: {
      bank_id: "Banque",
      channel: "Canal",
      bank_channel: "Banque × canal",
      hour: "Heure de la journée",
      day_of_week: "Jour de la semaine",
      hour_of_week: "Heure de la semaine",
      is_friday: "Vendredi",
      is_weekend: "Week-end",
      day_of_month: "Jour du mois",
      month: "Mois",
      iso_week: "Semaine de l'année",
      days_to_month_end: "Jours avant la fin du mois",
      pay_day_offset: "Écart au jour de paie",
      trend_days: "Tendance (jours depuis le début)",
      hour_sin: "Heure de la journée (cycle)",
      hour_cos: "Heure de la journée (cycle)",
      weekday_sin: "Jour de la semaine (cycle)",
      weekday_cos: "Jour de la semaine (cycle)",
      is_night: "Nuit",
      is_business_hour: "Heures ouvrables",
      log_normal: "Niveau habituel",
      normal_obs: "Semaines disponibles pour le niveau habituel",
      last_observed_age_hours: "Âge de la dernière donnée",
      recent_zero_fraction: "Part récente d'heures à zéro",
      last_known_missing: "Dernière heure manquante",
      recent_vs_week_log_ratio: "Écart récent vs semaine précédente",
      recent_same_hour: "Même heure, jours récents",
      seasonal_change: "Évolution saisonnière",
      weekly_level_change: "Évolution du niveau hebdomadaire",
      bank_type: "Type de banque",
      market_share: "Part de marché",
      annual_growth_rate: "Croissance annuelle",
      weight_centre: "Poids région Centre",
      weight_ouest: "Poids région Ouest",
      weight_est: "Poids région Est",
      weight_sud: "Poids région Sud",
      channel_age_days: "Ancienneté du canal",
      event_count: "Nombre d'événements en cours",
      event_max_impact: "Impact maximal des événements",
      event_mean_confidence: "Confiance moyenne des événements",
      event_mean_region_weight: "Poids régional des événements",
      event_mean_status_weight: "Statut des événements (poids)",
      event_uncertainty: "Incertitude des événements",
      event_hours_since_start: "Heures depuis le début de l'événement",
      event_hours_until_end: "Heures avant la fin de l'événement",
      event_hours_before_next: "Heures avant le prochain événement",
      event_hours_since_end: "Heures depuis la fin de l'événement",
    },
    rollingStats: { mean: "moyenne", std: "variabilité", median: "médiane", max: "maximum", count: "heures observées" },
  },

  // Event form
  advisor: {
    badge: "Innovation · Aide à la décision",
    title: "Trouver le créneau le moins risqué",
    intro: "Analyse les 7 prochains jours de prévision de votre banque et propose les 3 créneaux les plus sûrs pour cet événement. Vous restez libre de votre choix.",
    button: "Trouver le créneau le moins risqué",
    again: "Relancer l'analyse",
    duration: "Durée de l'événement",
    hours: (n) => `${n} h`,
    needChannels: "Choisissez d'abord les canaux concernés.",
    criterion: {
      reduction: (f) => `Critère : le moins de transactions exposées sur les canaux choisis (effet mesuré de cette catégorie : ×${f}).`,
      addition: (f) => `Critère : le pic de volume projeté le plus bas, avec l'effet mesuré de cette catégorie (×${f}) et le haut de la fourchette 80 %.`,
    },
    yours: "Votre créneau",
    yoursOutside: "Votre créneau est hors de l'horizon de prévision (7 jours) : comparaison impossible.",
    yoursNone: "Indiquez début et fin pour comparer avec votre créneau.",
    rank: (n) => `Option ${n}`,
    exposed: (v) => `${v} transactions exposées`,
    projected: (v) => `Pic projeté : ${v} % de la capacité nominale`,
    vsYours: (p) => `${p} vs votre créneau`,
    points: (p) => `${p} points de capacité`,
    peaks: (n) => (n ? `${n} h de pic de volume attendu` : "Aucun pic de volume attendu"),
    alreadyBest: "C'est déjà votre créneau",
    use: "Utiliser ce créneau",
    used: "Créneau repris dans le formulaire : vérifiez puis envoyez.",
    note: "Suggestion : estimation, pas une certitude. Aucune décision n'est prise automatiquement : le formulaire n'est envoyé que par vous.",
    model: (m) => `Prévision utilisée : ${m}`,
  },
  eventForm: {
    title: "Déclarer un événement",
    fields: {
      title: "Titre",
      category: "Catégorie",
      start: "Début",
      end: "Fin",
      scope: "Périmètre",
      channels: "Canaux concernés",
      impact: "Impact attendu",
      description: "Description",
      source_comment: "Source ou commentaire",
      visibility: "Diffusion",
      confidence: "Niveau de confiance",
      status: "Statut",
    },
    submit: "Envoyer",
    resultPending: "Votre événement est en attente de validation. Il ne modifie pas encore la prévision.",
    resultPublished: "Votre événement est publié et pris en compte dans la prévision.",
    resultOrgOnly: "Votre événement est visible uniquement par votre banque.",
    errorEndBeforeStart: "La fin doit être après le début.",
    errorRequired: "Champ obligatoire",
    subtitleBank: "Signalez un événement de votre banque qui peut faire varier les volumes. Le statut final est décidé par les règles de validation.",
    subtitleCentral: "Ajoutez un événement au calendrier central, avec son statut et son niveau de confiance.",
    sections: {
      what: "L'événement",
      whatHint: "Ce qui se passe, en quelques mots.",
      when: "Quand et sur quels canaux",
      whenHint: "Heure d'Alger (+01:00). Le calcul n'utilise que les canaux cochés.",
      impact: "Impact attendu",
      share: "Diffusion",
      shareHint: "Qui peut voir l'événement, et qui doit le valider.",
      status: "Statut dans le calendrier",
      statusHint: "Un événement estimé compte selon son niveau de confiance ; un événement proposé reste un scénario.",
    },
    placeholders: {
      title: "Ex. : Billetterie en ligne — finale de la Coupe d'Algérie",
      category: "Choisir une catégorie",
      description: "Contexte utile pour le valideur : public visé, communication prévue…",
      source: "Ex. : note interne, partenaire, communiqué",
    },
    impactShort: {
      faible: "Variation légère, peu visible sur le total.",
      moyen: "Variation nette sur les canaux concernés.",
      eleve: "Forte variation attendue : passe en général par une validation.",
    },
    period: "Période",
    duration: (h) => `Durée : ${h} h${h >= 48 ? ` (${Math.round(h / 24)} jours)` : ""}`,
    allChannels: "Tous les canaux",
    clearChannels: "Aucun",
    scopeHelp: "Ex. : national, Alger, Oran…",
    summary: "Aperçu de la déclaration",
    untitled: "Sans titre",
    noPeriod: "Période à préciser",
    noChannel: "Aucun canal choisi",
    serverDecides: "Le statut final (publié, en attente, confidentiel) est fixé par le serveur selon les règles de validation. L'effet sur la prévision reste une estimation.",
    serverDecided: "Décision appliquée par le serveur selon les règles de validation.",
    completeFirst: "Complétez les champs obligatoires pour envoyer.",
    nextTitle: "Et ensuite ?",
    nextPending: [
      "Un valideur examine l'événement et peut comparer la prévision avec et sans lui (« Si approuvé »).",
      "S'il est approuvé, une nouvelle prévision est calculée pour votre banque.",
      "S'il est rejeté, le motif est indiqué et l'événement n'entre pas dans la prévision.",
    ],
    nextPublished: [
      "L'événement apparaît dans le calendrier selon sa diffusion.",
      "Il sera pris en compte au prochain calcul de prévision.",
      "Chaque modification reste tracée dans le journal d'audit.",
    ],
    seeInCalendar: "Voir dans le calendrier",
    declareAnother: "Déclarer un autre événement",
  },

  validation: {
    title: "Événements à valider",
    approve: "Approuver",
    reject: "Rejeter",
    rejectComment: "Motif du rejet (obligatoire)",
    ifApproved: (pct) => `Si approuvé : ${pct > 0 ? "+" : ""}${pct} % sur la prévision (estimation)`,
    empty: "Aucun événement en attente.",
  },

  audit: {
    title: "Journal d'audit",
    columns: { action_timestamp: "Date", actor_user_id: "Acteur", action: "Action", entity_id: "Élément", field_changed: "Champ", old_value: "Ancienne valeur", new_value: "Nouvelle valeur", comment: "Commentaire" },
    actions: {
      CREATE: "Création",
      UPDATE: "Modification",
      UPDATE_DATES: "Modification des dates",
      UPDATE_IMPACT: "Modification de l'impact",
      APPROVE: "Approbation",
      REJECT: "Rejet",
      CONFIRM_LUNAR: "Confirmation de date lunaire",
      ACK: "Alerte prise en compte",
      RULE_UPDATE: "Règle modifiée",
      USER_CREATE: "Compte créé",
      FORECAST_RUN: "Prévision générée",
      ASSISTANT_DRAFT: "Brouillon assistant IA",
    },
    entityTypes: { calendar_event: "Événement du calendrier", declared_event: "Événement déclaré", alert: "Alerte", rule: "Règle", user: "Compte", forecast: "Prévision" },
    appendOnly: "Journal en ajout seul : aucune entrée ne peut être modifiée ni supprimée.",
    from: "Du",
    to: "Au",
    apply: "Filtrer",
    count: (n) => `${n} entrée${n > 1 ? "s" : ""}`,
    empty: "Aucune entrée pour cette sélection.",
  },

  admin: {
    title: "Administration",
    users: "Comptes",
    alertRules: "Seuils d'alerte",
    validationRules: "Règles de validation",
    categories: "Catégories d'événements",
    pctIncrease: "Hausse minimale vs niveau habituel (%)",
    minVolume: "Volume minimal (tx/h)",
    absThreshold: "Seuil absolu (tx/h)",
    capacityPct: "Seuil de capacité nominale (%)",
    effectGroup: "Groupe d'effet (pour le modèle)",
    active: "Actif",
    save: "Enregistrer",
    saved: "Enregistré",
    // DO-7
    role: "Rôle",
    fullName: "Nom complet",
    email: "E-mail (fictif)",
    addUser: "Ajouter un compte",
    newUserHelp: "Le mot de passe initial est le mot de passe de démonstration (DEMO_PASSWORD du serveur).",
    selfLocked: "Votre propre compte ne peut pas être désactivé.",
    addCategory: "Ajouter une catégorie",
    label: "Libellé",
    code: "Code",
    source: "Source",
    addRule: "Ajouter une règle",
    removeRule: "Supprimer",
    defaultRule: "Règle par défaut (toutes banques, tous canaux)",
    specificRuleHelp: "La règle la plus précise (banque + canal) s'applique en priorité.",
    rerunHelp: "À l'enregistrement, la prévision et les alertes de toutes les banques sont recalculées automatiquement avec les nouveaux seuils.",
    savedRerun: "Enregistré. La prévision et les alertes sont en cours de recalcul avec les nouveaux seuils.",
    alertsCreated: (n) => `${n} alerte${n > 1 ? "s" : ""} « Pic de volume attendu » créée${n > 1 ? "s" : ""} par cette prévision.`,
    maxImpactAuto: "Publication sans validation jusqu'à l'impact",
    never: "Jamais (toujours validé)",
    validator: "Validé par",
    humanOnly: "Toujours soumis à une validation humaine.",
    effectGroups: {
      ramadan: "Ramadan",
      pre_eid: "Veille de l'Aïd",
      eid_day: "Jour de l'Aïd",
      religious_minor: "Fête religieuse",
      public_holiday: "Jour férié",
      pay_period: "Période de paie",
      pensions: "Versement des pensions",
      school_start: "Rentrée scolaire",
      sport: "Événement sportif",
      commercial_sale: "Soldes / promotion",
      tourism: "Tourisme",
      admin_deadline: "Échéance administrative",
      by_title: "Selon l'événement",
      declared_uplift: "Effet mesuré (événement déclaré)",
    },
  },

  filters: {
    period: "Période", bank: "Banque", channel: "Canal", category: "Catégorie", status: "Statut", priority: "Priorité", all: "Tous", reset: "Réinitialiser",
    title: "Filtres", scope: "Périmètre", source: "Source", activeHint: (n) => `${n} filtre${n > 1 ? "s" : ""} actif${n > 1 ? "s" : ""}`,
  },
  calendarCount: (n) => `${n} événement${n > 1 ? "s" : ""} affiché${n > 1 ? "s" : ""}`,
  pagination: {
    label: "Pagination",
    range: (from, to, total) => `${from}–${to} sur ${total}`,
    controls: { first: "Première page", previous: "Page précédente", next: "Page suivante", last: "Dernière page" },
  },

  nav: {
    dashboard: "Tableau de bord",
    calendar: "Calendrier",
    declare: "Déclarer un événement",
    validation: "Validation",
    alerts: "Alertes",
    model: "Qualité du modèle",
    audit: "Audit",
    admin: "Administration",
    wall: "Mur d'exploitation",
    forecasts: "Prévisions",
    banks: "Banques",
    assistant: "Assistant",
    logout: "Déconnexion",
  },

  // Redesigned screens (dashboard, forecasts, banks, wall). Plain words for operations teams.
  ui: {
    autoRefreshBadge: "Mise à jour automatique",
    range: { "24": "24 heures", "168": "7 jours" },
    rangeLabel: "Période",
    history: "Historique",
    forecastZone: "Prévision",
    now: "Maintenant",
    estimate: "Estimation",
    kpi: {
      observed: "Volume observé",
      observedSub: "Dernière heure disponible",
      vsLastWeek: "vs même heure, semaine précédente",
      lastWeekMissing: "Pas de donnée la semaine précédente à la même heure",
      noObserved: "Aucune donnée observée récente",
      forecast: (h) => `Volume prévu · ${h === 24 ? "prochaines 24 h" : "7 prochains jours"}`,
      forecastUnit: "transactions",
      vsNormal: "vs niveau habituel sur la même période",
      nextPeak: "Prochain pic attendu",
      noPeak: "Aucun pic attendu sur la période",
      noPeakSub: "Les prévisions restent proches du niveau habituel.",
      alerts: "Alertes actives",
      alertsNone: "Aucune alerte à traiter",
      highest: "Priorité la plus haute",
      seeAlerts: "Voir les alertes",
    },
    peaks: {
      title: "Prochains pics",
      subtitle: "Périodes où la prévision dépasse nettement le niveau habituel (règles d'alerte).",
      empty: "Aucun pic attendu sur la période pour cette sélection.",
      max: "max",
      event: "Lié à",
      acked: "Prise en compte",
    },
    events: {
      title: "Événements à venir",
      subtitle: "Événements des 7 prochains jours visibles pour votre périmètre.",
      empty: "Aucun événement prévu sur les 7 prochains jours.",
      overlapsPeak: "Coïncide avec un pic",
      calendar: "Voir le calendrier",
      add: "Déclarer un événement",
      notCounted: "Non pris en compte tant qu'il n'est pas validé",
    },
    alertsPanel: {
      title: "Alertes à traiter",
      empty: "Aucune alerte en attente. Les pics détectés apparaissent ici.",
      all: "Toutes les alertes",
    },
    chart: {
      title: "Volumes de transactions : observé et prévu",
      peakTip: "Pic de volume attendu",
      peakShort: "Pic",
      alertsLegend: "Alertes prévues",
      alertsTip: (n) => `Alerte prévue : ${n} série${n > 1 ? "s" : ""} banque × canal au-dessus du seuil`,
      vsNormal: "vs habituel",
      events: "Événements",
      noData: "Aucune donnée pour cette sélection.",
    },
    model: {
      lightgbm: "Modèle LightGBM",
      catboost: "Ensemble CatBoost",
      catboostReplay: "Ensemble CatBoost (rejeu)",
      replay: "Modèle LightGBM (rejeu)",
      baseline: "Référence saisonnière",
      mock: "Données de démonstration",
      help: "Modèle utilisé pour cette prévision. Détails dans « Qualité du modèle ».",
    },
    quality: {
      title: (h) => `Fiabilité du modèle (${h}, test juil.–oct. 2026) :`,
      error: "erreur",
      baseline: "référence",
      recall: "pics détectés",
      falseAlarms: "fausses alertes",
      details: "Détails →",
    },
    simulated: "Données simulées",
    forecastsPage: {
      subtitle: "Vue détaillée : prévision heure par heure ou jour par jour, fourchette d'incertitude et fiabilité du modèle.",
      granularity: "Granularité",
      hour: "Heure",
      day: "Jour",
      dayNote: "Vue par jour : volumes additionnés sur 24 h. La fourchette d'incertitude n'est pas additionnable, elle n'est affichée qu'à l'heure.",
      shortTerm: "Prévisions à court terme",
      origin: "Date de la prévision",
      originHour: "Heure",
      originHelp: "Vide = maintenant (31/10/2026 23:00). Une date passée = mode rejeu : la prévision faite à ce moment-là, comparée à ce qui a été observé ensuite.",
      replayBadge: "Mode rejeu",
      table: "Prévision jour par jour",
      date: "Jour",
      total: "Prévision",
      usual: "Niveau habituel",
      gap: "Écart",
      peakHours: "Heures de pic",
      reliability: "Fiabilité du modèle (test sur juillet → octobre 2026)",
      reliabilityOn: (start, end) => `Fiabilité du modèle (test du ${start} au ${end})`,
      reliabilityHelp: "Mesurée sur des mois que le modèle n'avait jamais vus, comparée à une référence simple (même heure la semaine précédente).",
      error: "Erreur moyenne (WAPE)",
      errorHelp: "Part du volume mal prévue en moyenne. Plus c'est bas, mieux c'est.",
      coverage: "Fourchette respectée",
      coverageHelp: "Part des heures où le volume réel est tombé dans la fourchette 80 %. L'objectif est d'environ 80 %.",
      falseAlarms: "Fausses alertes",
      falseAlarmsHelp: "Part des pics annoncés qui ne se sont pas produits.",
      recall: "Pics détectés",
      recallHelp: "Part des vrais pics de volume que la prévision avait annoncés à l'avance.",
      baseline: "référence",
      better: (pct) => `${pct} % d'erreur en moins que la référence`,
      details: "Détails et comparaison réel / prévu",
      unavailable: "Indicateurs de fiabilité indisponibles.",
    },
    banksPage: {
      subtitle: "Banques de votre périmètre, leurs canaux ouverts et leur capacité nominale.",
      capacity: "Capacité nominale",
      channels: "Canaux et date d'ouverture",
      alerts: "Alertes actives",
    },
    wall: {
      open: "Ouvrir le mur d'exploitation",
      exit: "Quitter",
      status: "Situation opérationnelle",
      ok: "Aucune alerte à traiter",
      watch: (n) => `${n} alerte${n > 1 ? "s" : ""} à traiter`,
      refresh: "Actualisation automatique toutes les 5 minutes",
    },
  },

  auth: {
    login: "Connexion", user: "Identifiant", password: "Mot de passe", demoAccounts: "Comptes de démonstration", error: "Identifiant ou mot de passe incorrect",
    panelTitle: "Anticiper les volumes de paiement, banque par banque",
    panelText: "Prévisions horaires par banque et par canal, toujours accompagnées de leur fourchette d'incertitude.",
    panelPoints: [
      "Horizons +1 h, +24 h et +7 jours",
      "Événements déclarés et validés par des personnes",
      "Alertes « Pic de volume attendu », prises en compte par un humain",
    ],
    panelArt: "Illustration : historique observé, puis prévision avec sa fourchette et un pic de volume attendu.",
  },

  errors: {
    401: "Session expirée, veuillez vous reconnecter.",
    403: "Accès refusé : ces données ne relèvent pas de votre périmètre.",
    404: "Élément introuvable.",
    422: "Données invalides.",
    network: "Serveur injoignable.",
    pageErrorTitle: "Cette page n'a pas pu s'afficher",
    pageErrorText: "Une erreur inattendue est survenue. Vos données ne sont pas modifiées.",
    pageErrorRetry: "Réessayer",
    pageErrorHome: "Retour au tableau de bord",
  },
  // Sidebar groups and controls (Layout.jsx)
  navGroups: { pilotage: "Pilotage", events: "Événements", supervision: "Supervision", admin: "Administration" },
  sidebar: { shrink: "Réduire le menu", grow: "Agrandir le menu", menu: "Menu principal" },

  common: { yes: "Oui", no: "Non", cancel: "Annuler", close: "Fermer", details: "Détails", history: "Historique", loading: "Chargement…", none: "—", noResult: "Aucun résultat" },

  // Header bell pop-up. "Vu" only clears the red dot; acknowledging stays on the Alerts page.
  notif: {
    title: "Notifications",
    subtitle: (n) => (n ? `${n} alerte${n > 1 ? "s" : ""} à prendre en compte` : "Rien à prendre en compte"),
    ariaUnseen: (n) => `Notifications : ${n} nouvelle${n > 1 ? "s" : ""} alerte${n > 1 ? "s" : ""}`,
    newCount: (n) => `${n} nouvelle${n > 1 ? "s" : ""}`,
    fresh: "Nouvelle",
    empty: "Aucune alerte en attente. Les nouveaux pics de volume attendus apparaîtront ici.",
    ackHint: "La prise en compte se fait sur la page Alertes.",
    seeAll: "Voir toutes les alertes",
    more: (n) => `+ ${n} autre${n > 1 ? "s" : ""} alerte${n > 1 ? "s" : ""}`,
  },
};

/** label("eventStatus", "en_attente") -> "En attente de validation". Falls back to the code itself (visible bug, easy to spot). */
export function label(group, code) {
  return fr[group]?.[code] ?? code;
}

/** French name of a model input (BUG-04): never shows a raw code like "lag_24" or "rolling_mean_168".
 *  Fixed names in fr.model.features; families by rule; unknown names get a generic label. */
export function featureLabel(name) {
  const f = fr.model.features;
  if (f[name]) return f[name];
  const hours = (h) => (h % 168 === 0 ? `${h / 168} sem.` : h % 24 === 0 ? `${h / 24} j` : `${h} h`);
  let m = name.match(/^lag_(\d+)$/);
  if (m) return `Volume il y a ${hours(Number(m[1]))}`;
  m = name.match(/^rolling_(mean|std|median|max|count)_(\d+)$/);
  if (m) return `Volume sur ${hours(Number(m[2]))} (${fr.model.rollingStats[m[1]]})`;
  m = name.match(/^event_(before|after)_(\d+)h$/);
  if (m) return `${m[1] === "before" ? "Avant" : "Après"} un événement (${m[2]} h)`;
  m = name.match(/^event_(.+)$/);
  if (m && fr.admin.effectGroups[m[1]]) return `Événement : ${fr.admin.effectGroups[m[1]]}`;
  return "Autre variable du modèle";
}

/** "2026-11-05T10:00:00+01:00" -> "05/11/2026 10:00". Pure string slicing: never converts to the browser's timezone. */
export function fmtDateTime(iso) {
  if (!iso) return fr.common.none;
  const [d, t] = iso.split("T");
  const [y, m, day] = d.split("-");
  return `${day}/${m}/${y} ${t.slice(0, 5)}`;
}

/** Period "05/11/2026 10:00 → 22:00" (same day) or full dates otherwise. */
export function fmtPeriod(startIso, endIso) {
  if (!endIso || startIso === endIso) return fmtDateTime(startIso);
  const sameDay = startIso.slice(0, 10) === endIso.slice(0, 10);
  return `${fmtDateTime(startIso)} → ${sameDay ? endIso.slice(11, 16) : fmtDateTime(endIso)}`;
}

/** Number in French format: 15790 -> "15 790" */
export function num(n) {
  return n == null ? fr.common.none : new Intl.NumberFormat("fr-FR").format(n);
}

// Badge colors (Mantine color names) for statuses and priorities
export const colors = {
  eventStatus: { confirme: "green", estime: "yellow", propose: "gray", en_attente: "orange", approuve: "teal", rejete: "red" },
  // Alert priorities in the site palette: deep red > brand red > orange (CLAUDE.md §11).
  priority: { haute: "satimDeep", moyenne: "satim", basse: "orange" },
  alertStatus: { nouvelle: "satim", prise_en_compte: "green", remplacee: "gray" },
  impact: { faible: "gray", moyen: "yellow", eleve: "red" },
};
