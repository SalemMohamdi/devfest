# Demo script

The exact demo, click by click. Lines in *italics* are what to say. Numbers were read on screen on 2026-12-12 on a fresh database.

- **Core journey (steps 1–6): about 3 minutes.** This is what the jury requires: add an event → forecast → visualise → alert, with the 3 roles and 2 banks.
- **Bonus (steps 7–8): about 1 minute.** Skip it if you are short on time.
- **Backup video:** `docs/demo/peakcast_demo.mp4` (4 min 06, captions, no sound). It isn't in Git: copy it to the demo laptop and a USB stick.
- **Slides:** open `docs/slides/transaction_forecast_jury.html` in a browser. Arrows move, `N` shows the notes. The demo is slide 13.

## Before you start (10 minutes before)

1. **Start on clean data**, otherwise the event from the last rehearsal is still there.
   - Docker: `docker compose down`, then `docker compose up`. Open http://localhost:8080.
   - Without Docker: stop the API, run `.venv\Scripts\python.exe -m backend.scripts.seed`, start the API again. Open http://localhost:5173.
2. **Open 3 separate windows** so you don't log in and out in front of the jury: a normal window, a private window and another browser. Tabs of the same browser share one login.

   | Window | Account | Page to leave open |
   |---|---|---|
   | A | `USR_B01_U01` (user, BNK_01) | Tableau de bord |
   | B | `USR_ADM_00` (central admin) | Validation |
   | C | `USR_B02_U01` (user, BNK_02) | Calendrier |

   For step 6, log out in window C and log in as `USR_B01_ADM`.
3. **Assistant:** ask it one question. If it fails (no key, no internet), skip it in step 8.
4. Browser zoom at 100 %, notifications off, laptop plugged in, backup video already open.

## The core journey

### 1. Dashboard · window A (25 s)
- Show the cards, then choose **Canal → E-commerce**. Open **Prévisions** to show +1 h, +24 h and +7 jours.
- *« Je suis un utilisateur de la banque BNK_01. Je ne vois que ma banque. Voici le volume observé, la prévision sur 7 jours et sa fourchette à 80 %. On prévoit à une heure, 24 heures et 7 jours. »*

### 2. Declare an event · window A (30 s)
**Déclarer un événement**, fill in, then **Envoyer**:

| Field | Value |
|---|---|
| Titre | `Billetterie en ligne : finale` |
| Catégorie | billetterie en ligne |
| Début / Fin | 05/11/2026 10:00 → 05/11/2026 22:00 |
| Canaux | E-commerce |
| Impact attendu | Élevé |
| Diffusion | Publié immédiatement |

- The answer is **En attente de validation**.
- *« Je demande une publication immédiate. Le serveur refuse : impact élevé, il faut une validation. Une banque ne modifie pas la prévision toute seule. »*

### 3. Isolation · window C (15 s)
- Reload **Calendrier**: nothing from BNK_01 on 5 November.
- *« Une autre banque ne voit pas cet événement. Le contrôle est fait par le serveur : même avec l'adresse directe, l'accès est refusé. »*
- To prove it, open `/calendar?event=DEC_0051`: « Cet événement est introuvable ou inaccessible. »

### 4. Simulate, approve, alert settings · window B (40 s)
- Reload **Validation**. On the event: **Simuler l'approbation** → **13 964 → 19 265, +38 %**. Close.
- **Approuver**, comment `Communication confirmée par la banque`, **Approuver**. Wait a few seconds: the forecast is recalculated.
- **Administration → Seuils d'alerte**: show the thresholds (+30 %, 100 tx/h, 85 % of nominal capacity). Change nothing: saving recalculates every bank. On a small screen, scroll the side menu down to find Administration.
- *« Avant de décider, l'administrateur voit l'effet estimé : environ 38 % de transactions en plus. C'est une estimation, pas une certitude. Et c'est une personne qui approuve. Les seuils d'alerte, eux aussi, se règlent ici. »*

### 5. Forecast, alert, calendar · window A (45 s)
- **Tableau de bord**, reload, **Canal → E-commerce**: the curve rises on 5 November. Scroll to **Événements à venir**: « Effet estimé : +38 % (fourchette -40 % à +115 %) ».
- **Alertes** → the E-commerce card: **Pic de volume attendu**, +41 %, priority Moyenne, linked event, suggested check.
- Comment `Astreinte e-commerce prévenue` → **Prendre en compte**.
- **Voir dans le calendrier**: the approved event is now on 5 November.
- *« La prévision a été recalculée et une alerte est apparue. Elle donne la raison, l'événement lié et une vérification à faire. L'opérateur reste responsable. »*

### 6. Audit, then forecast vs reality · window C as `USR_B01_ADM` (30 s)
- **Audit**: création, approbation, alerte prise en compte, with who and when.
- **Qualité du modèle**, scroll to **Mode rejeu**: the forecast made on 24 October against what really happened.
- *« Tout est tracé et rien ne peut être effacé. Et voici la preuve sur le passé : notre prévision face au volume réel. L'erreur passe d'environ 28 % à 18 %. »*

## Bonus (about 1 minute)

### 7. Safest slot and unexplained peaks · window A
- **Déclarer un événement** → Catégorie *maintenance ou incident planifié*, 05/11/2026 12:00 → 16:00 → **Trouver le créneau le moins risqué**. Best slot: 7 November 02:00 → 06:00, **−79 %** transactions exposed.
- **Pics inexpliqués**: two gaps from last week that no known event covers.
- *« Pour une maintenance, la plateforme propose les créneaux qui touchent le moins de clients. Et quand la réalité s'écarte de la prévision, la banque en indique la cause. »*

### 8. Assistant · window A
- Round button, bottom right → **Prochain pic**. Then type `Maintenance des GAB le 4 novembre de 2h à 5h` → a draft appears.
- *« Gemini comprend la question, mais les chiffres viennent de nos données. Il prépare un brouillon, une personne l'envoie. »*

## If something goes wrong

| Problem | Do this |
|---|---|
| The app doesn't answer | Play the backup video and keep talking. Don't debug in front of the jury. |
| The forecast hasn't moved after the approval | Wait 5 seconds and reload. Check that **Canal** is on E-commerce: on « Tous canaux » the rise is small. |
| The event already exists, or the numbers differ | The database wasn't reset. Carry on, and say the numbers on screen. |
| The assistant shows an error | Skip it. Everything else works without internet. |

## Questions the jury may ask

| Question | Short answer |
|---|---|
| **+38 % or +41 %?** | +38 % is the event's estimated effect. +41 % is the peak compared with the usual level. |
| **Why is the range so wide (−40 % to +115 %)?** | The history has few events like this one. We show the doubt instead of hiding it. |
| **How many peaks do you detect?** | This is our weak point, say it plainly: 8 to 12 % of peaks on October with the served model, and about one announced peak in two is right. The volume forecast itself is good (error down by a third). Next step: calibrate the alert threshold, which took our other model from 19 % to 59 % at +1 h. |
| **How do you know it isn't cheating?** | October 2026 was never used to train the models measured. November is kept for the jury. |
| **What if the model fails?** | It falls back to our LightGBM, then to "same hour last week". The model used is written on every forecast. |
| **Does Gemini see bank data?** | It receives the question and returns an intent or a draft. Our server reads the data, limited to the user's bank, and the assistant can't write anything. |
| **Is the data real?** | No, 100 % synthetic, from the challenge pack. |
