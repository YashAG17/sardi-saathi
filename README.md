# ❄ Sardi Saathi

**Winter help, matched fast.** Anyone with a verified account can pin a need to the board, in Hindi,
English or Hinglish: people who are hungry, cold, sick or without a bed tonight. They tick what is
needed (food, blankets, warm clothes, medicine, shelter, hygiene kit, baby care) with how many of
each, describe what they see, and add a photo or short video as proof. Amazon Bedrock reads the
description and checks it against the numbers. A coordinator checks the proof and decides the whole
report at once with a tick / cross checklist. Ticked items are split across every shelter, NGO or
home kitchen in the same PIN code that has stock, anything still missing waits for stock, and
crossed items carry a reason. Each volunteer gets one trip for everything they bring, and the
reporter follows it Reported → Approved → Picked up → On the way → Delivered, with an ETA, the
volunteer's live position and a 🔔 message for every item.

Built for **Winter Hacks 2026** (WeMakeDevs x AWS Builder Center). Jaipur only for now.

- Live demo: **https://sardi-saathi.amplify.app** (AWS Amplify; backend in `ap-southeast-2` Sydney)
- API (Amazon API Gateway): `https://pwuze71scf.execute-api.ap-southeast-2.amazonaws.com` (open `/public/stats` for live JSON)
- Demo video: *(YouTube link coming)*

![Home page](docs/screenshot-home.png)

![Coordinator desk: one report, one checklist](docs/screenshot-admin.png)

| Reporter | Volunteer |
|---|---|
| ![My reports](docs/screenshot-citizen.png) | ![Delivery slips](docs/screenshot-volunteer.png) |

## What is on the site

**Home page (no login)**
- Cold-wave and air-quality notice for tonight (Open-Meteo).
- "From the field": a rotating carousel of our own team's photos (Team Ek Prayas, Ek Muskan).
- Live counter: people helped, things handed over, on the way right now, still waiting, helpers with stock (refreshes every 10 s).
- **Who's helping**: the shelters, NGOs and home kitchens that chose to be listed, with what each has handed over and what is on their shelf now.
- **Santa aaye, tohfe laaye**: every finished delivery becomes a Santa in a parade. It says "A Santa" unless the volunteer opts in to show their first name and photo.
- What can be asked for, with live stock per category, and how a request travels.

**Three portals, one login (Amazon Cognito)**

| Portal | Who | Can do |
|---|---|---|
| **Citizen** | signed-in reporters | Report up to 4 things at once with photo/video proof, follow each item (approved, waiting for stock, not sent + reason), watch the volunteer come, cancel what is not sent yet |
| **Volunteer** | shelters, NGOs, home kitchens, volunteers (verified by a coordinator) | Keep a shelf of stock per category (+/−, pause), see one delivery slip per trip, move it Picked up → On my way (ETA) → Delivered, share live location, opt in to the Santa parade and the Who's helping board |
| **Admin** | coordinators (Cognito group `admin`) | Check proof (genuine / fake), decide each report with a tick / cross checklist, fix a wrong category, verify or reject volunteers, see shelves and deliveries |

People sign up with a username and log in with it or their verified email. New volunteer accounts
stay **pending until a coordinator verifies them**, so nobody can pose as a shelter. Day / Night
switch: night is a light-blue winter night with a moon, stars, heavier snow and a "Shubh raatri" greeting.

## How a report is decided

1. **Report.** The form asks which things are needed and how many of each, how many people, a
   description (what you see, how many people and who, what they need), area and PIN, an optional
   10-digit phone number and an optional map pin, and 1 to 3 photos/videos.
2. **Words vs numbers.** Bedrock (Nova Lite) reads the description: people, needs, how many of each,
   area, PIN. If the words and the form disagree ("description says 12 people, form says 15"), or an
   amount looks too small or too big for the number of people, or something written was not ticked,
   the coordinator sees a warning on the note. The form shows the same hint while typing.
3. **Proof.** The coordinator opens the photos (10-minute private links) and marks them genuine or fake.
   Fake closes the report. One proof check covers every item of the report.
4. **Tick / cross.** One note per report lists every item with a live plan, for example
   "6 from Rotaract van (Kabir) + 3 from Mansarovar Seva Kendra (Asha) · 6 blankets will wait for stock".
   - ✓ **Send** takes what is in stock now, split across helpers (biggest first). If 20 are needed
     and NGO 1 has 5 and NGO 2 has 7, both are sent and the other 8 stay on the board as
     "waiting for stock". Nothing is declined because stock is short; when someone adds stock in
     that PIN, coordinators get a 🔔.
   - ✗ **Not sent** needs a reason: already helped, reported twice, place not found, outside Jaipur,
     needs other help (hospital, police), amount does not match, or Other with a note. The reporter
     sees "Reason: …" under that item.
5. **One trip per volunteer.** Everything one volunteer brings for a report goes on one delivery slip,
   and all its items move together.
6. **A message for each item**, for example "Blankets: 9 of 15 on the way (6 from Rotaract van,
   3 from Mansarovar Seva Kendra), 6 waiting" or "Medicine: not sent (outside Jaipur)".

### The hard part: never promising the same thing twice

Deciding a report is **one DynamoDB transaction**: every ticked item moves `open → approved` only if
it is still open and its proof was marked genuine, every stock line drops only if enough remain,
the pieces that come from other helpers and the "still waiting" rest are created only once, and one
delivery per volunteer is written. All of it happens or none does. If someone else took stock in the
meantime, the plan is worked out again with fresh numbers (up to 3 times). A test fires six
approvals in parallel against stock for three people and checks that stock never goes below zero and
never more is sent than there was.

If Bedrock is unavailable, a built-in Hindi / Hinglish keyword reader takes over, so a report is never lost.

## Architecture

```
 React site (AWS Amplify Hosting)
   -> Amazon Cognito (sign-up, email verification, username or email sign-in, admin group)
   -> Amazon API Gateway HTTP API  (JWT authorizer checks the Cognito token, rate limiting)
        -> Lambda sardi-public     -> read only: live counter, Santa parade, Who's helping board
        -> Lambda sardi-citizen    -> profile, reports, Bedrock, S3 upload tickets, notifications
        -> Lambda sardi-volunteer  -> my stock, my trips, live location
        -> Lambda sardi-admin      -> proof check, tick/cross decision (one transaction), volunteers
   -> Amazon DynamoDB: Users, Cases (GSI by reporter), Resources (GSI by owner),
                       Deliveries (GSI by volunteer), Notifications (per-user inbox)
   -> Amazon S3 (private proof bucket): browser uploads photos/videos with a presigned POST
   -> Amazon Bedrock (Nova Lite): free text -> {people, needs, amounts, area, pin}
   -> Amazon CloudWatch Logs: errors, proof views (audit), refused transactions
   -> Open-Meteo (free public weather + air quality API, called from the browser)
```

Each portal is its own Lambda with **its own least-privilege IAM role**, so the public endpoint
cannot change anything and a volunteer function cannot change user roles. Everything is in one
AWS SAM template (`template.yaml`).

### Proof photos and videos (Amazon S3)

- The browser asks the citizen Lambda for an upload ticket: a **presigned POST** valid for
  5 minutes, only for that user's folder, only for the declared type (JPG, PNG, WebP, MP4, WebM, MOV)
  and size (photos 8 MB, videos 25 MB). The file goes **straight from the phone to S3**, not through Lambda.
- A report only accepts keys in the reporter's own folder that really exist in S3.
- The bucket is private (public access blocked, encrypted, HTTPS only). Coordinators get
  10-minute links; each look is logged in CloudWatch. Files are **deleted after 30 days**.

### Categories

Seven categories, each with its own unit: food (meals), blankets, warm clothes (sets), medicine
(kits), shelter (beds), hygiene kits and baby care kits. Stock lines belong to one category and one
PIN code; a stock line can be a shelter, an NGO store, a home kitchen or a volunteer's own stock.

## Privacy by design

No names or faces of people in need are collected; reporters are asked to show the place and what is
needed, not faces. A report holds a head count, the items, a description, an area and a PIN code. A
phone number and a map pin are optional and only shown to the coordinator and the assigned volunteer.
The volunteer's live position is cleared when the delivery is done. Volunteer names and photos appear
on the home page only if they opt in, and a group appears on the Who's helping board only if it opts
in. Citizens never see volunteer IDs. The home-page photos come from our own team; a car number
plate in them is blurred.

## Run locally (no AWS account needed)

```bash
pip install -r requirements-dev.txt
python local/dev_server.py     # http://localhost:8000 with fake AWS (moto) and demo data
pytest -q                      # 48 tests
```

Demo logins (password `demo1234`): `rohan` (reporter), `asha` and `kabir` (volunteers), `admin`
(coordinator). On Windows use `py` instead of `python`. The site is prebuilt in `frontend/dist`;
to change it: `cd frontend && npm install && npm run build` (or `npm run dev` for live reload).

## Deploy

Step by step for beginners: [docs/DEPLOY_GUIDE.md](docs/DEPLOY_GUIDE.md). In AWS CloudShell:

```bash
sam deploy --guided                       # first time; later just: sam deploy
bash scripts/package_frontend.sh          # writes config.js, makes frontend.zip for Amplify
bash scripts/make_admin.sh your_username  # make yourself a coordinator
```

## Project layout

```
backend/
  sardi/core.py          shared: tables, auth (roles from Cognito + Users table), routing, input checks (PIN, 10-digit phone)
  sardi/parser.py        Bedrock reading (people, needs, amounts, area, PIN) + keyword fallback
  sardi/cases.py         create a report, find stock, plan the split, words-vs-numbers checks
  sardi/categories.py    the 7 categories and their units
  sardi/proof.py         S3 upload tickets, view links, volunteer photos
  public_api.py          Lambda: live numbers, Santa parade, Who's helping board
  citizen_api.py         Lambda: /me profile, report, my reports, notifications
  volunteer_api.py       Lambda: my stock, my trips (steps, live location)
  admin_api.py           Lambda: proof check, decide a report (tick/cross, split, one transaction), volunteers
frontend/                React + Vite. src/pages (one per portal), src/components (Craft.jsx: snowfall, pinned
                         notes, luggage tags, split-flap board, stamp; Live.jsx: counter, Santas, Who's helping;
                         PhotoCarousel.jsx; ReportForm.jsx; Tracker.jsx), src/assets/photos (home-page photos)
frontend/dist/           ready-built site (upload to Amplify)
template.yaml            AWS SAM: Cognito, 5 tables, S3 bucket, 4 Lambdas, HTTP API with JWT auth
local/                   dev server with fake AWS (moto) and fake sign-in
tests/                   pytest suite (48 tests)
scripts/                 package frontend, make admin, smoke test
```

## Limits and next steps

Matching scans Resources filtered by PIN (fine for one city; next: a GSI on PIN). Next: SMS alerts
through SNS, phone push notifications, Bedrock Guardrails on report text, a map view for coordinators,
CloudWatch alarms, more cities.

## AI tools and credits

- **AI tools used to build it:** Claude Code (Anthropic's Claude) for planning, code, tests and docs.
  Inside the app, Amazon Bedrock (Amazon Nova Lite) reads the reports.
- UI effects (snowfall, split-flap counter, stamp, spotlight cards) are our own code, inspired by
  [React Bits](https://reactbits.dev). Santa figures and all illustrations are our own SVG.
- Weather and air quality: [Open-Meteo](https://open-meteo.com) (CC BY 4.0). Map links: OpenStreetMap / Google Maps (links only).
- Home-page photos ("From the field"): stills from our own team's videos (Team Ek Prayas, Ek Muskan).
- Libraries: React, React Router, amazon-cognito-identity-js, Vite, boto3, moto, pytest.
