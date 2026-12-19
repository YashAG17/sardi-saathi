# ❄ Sardi Saathi

**Winter help, matched fast.** Anyone can pin a need to the board, in Hindi, English or Hinglish:
people who are hungry, cold, sick or without a bed tonight. They pick a category (food, blankets,
warm clothes, medicine, shelter, hygiene kit, baby care) or just type, and Amazon Bedrock works out
what is needed. Sardi Saathi matches it to a verified shelter or volunteer with enough of **that
item** in the same PIN code, a coordinator approves it, and the volunteer marks it delivered. The
reporter says exactly what is needed (ticked items, how many of each, how many people) and
watches it travel Reported → Approved → Picked up → On the way → Delivered, with the volunteer's
ETA and a live position, plus a 🔔 notification at each step.

Built for **Winter Hacks 2026** (WeMakeDevs x AWS Builder Center).

- Live demo: **https://sardi-saathi.amplify.app** (AWS Amplify, backend in ap-southeast-2 Sydney)
- API (Amazon API Gateway): `https://pwuze71scf.execute-api.ap-southeast-2.amazonaws.com` (try `/public/stats`)
- Demo video: *(add YouTube link)*

![Home page](docs/screenshot-home.png)

![Coordinator desk](docs/screenshot-admin.png)

## Design

The look is a winter relief camp: a cork noticeboard with pinned paper notes, luggage tags for
categories, a railway split-flap board for the day's count, a rubber stamp for approvals, delivery
slips with barcodes, and light snowfall. Interaction ideas (click sparks, split-flap counters,
marquee) are inspired by [React Bits](https://reactbits.dev); the code is our own.

## Who it helps

Night-shelter teams, community kitchens, NGOs and student volunteers helping homeless and poor
families through North Indian winters: meals, blankets, warm clothes, medicine and beds.
Today requests arrive as scattered WhatsApp messages, stock lives in someone's head, and the same
bundle or meal gets promised to two families.

## Three portals, one login (Amazon Cognito)

| Portal | Who | Can do |
|---|---|---|
| **Public** | anyone, no login | Live impact numbers only. Reporting and donating need an account |
| **Citizen** | signed-in reporters | Report with photo/video proof, track each report (Reported → Matched → On the way → Delivered), cancel |
| **Volunteer** | verified shelters / volunteers | Keep a shelf of stock per category (+/−, pause), see and complete assigned deliveries |
| **Admin** | coordinators (Cognito group `admin`) | Check proof (genuine / fake), approve matches, re-match, fix a wrong category, verify or reject volunteers, see all data |

New volunteer accounts stay **pending until a coordinator verifies them**, so nobody can pose as a
shelter. Reporting a need also needs a verified account, and every report carries **at least one
photo or short video as proof**. A coordinator looks at it and marks it genuine (then it can be
approved) or fake (the report is closed). This keeps fake requests off the board.

### Proof photos and videos (Amazon S3)

- The browser asks the citizen Lambda for an upload ticket: a **presigned POST** that is valid for
  5 minutes, only for that user's folder, only for the declared type (JPG, PNG, WebP, MP4, WebM, MOV)
  and size (photos 8 MB, videos 25 MB). The file goes **straight from the phone to S3**, not through Lambda.
- The report only accepts keys in the reporter's own folder that really exist in S3.
- The bucket is private (all public access blocked, encrypted, HTTPS only). Coordinators get
  **10-minute links** to look; each look is logged in CloudWatch. Files are **deleted after 30 days**.
- Approving is impossible until the proof is marked genuine: the check is part of the same
  DynamoDB transaction that takes the stock.
- Reporters are asked to show the place and what is needed, not faces.

## Architecture

```
 React site (AWS Amplify Hosting)
   -> Amazon Cognito (sign-up, email verification, sign-in, groups)
   -> Amazon API Gateway HTTP API  (JWT authorizer checks the Cognito token, rate limiting)
        -> Lambda sardi-public     -> Cases, Resources, Deliveries, Users (read only): live counter, Santa parade
        -> Lambda sardi-citizen    -> Users, Cases, Bedrock, S3 upload tickets
        -> Lambda sardi-volunteer  -> Resources, Deliveries, Cases
        -> Lambda sardi-admin      -> all five tables, S3 proof (read links)
   -> Amazon S3 (private proof bucket): browser uploads photos/videos with presigned POST
   -> Amazon DynamoDB: Users, Cases (GSI by reporter), Resources (GSI by owner), Deliveries (GSI by volunteer),
                       Notifications (per-user inbox)
   -> Open-Meteo (free public weather + air quality API, called from the browser): cold-wave alert
   -> Amazon Bedrock (Nova Lite): free text -> {people, need, area, pin}
```

Each portal is its own Lambda with **its own least-privilege IAM role**, so the public endpoint
physically cannot touch user records and a volunteer function cannot change user roles.

### One report, one decision (tick and cross)

A reporter can tick up to 4 things at once (for example food + blankets + medicine). The
coordinator sees **one note per report** with a checklist: ✓ send what is in stock, ✗ decline (with
a note the reporter sees). One proof check covers the whole report.

- **Split across NGOs.** If 20 blankets are needed and NGO 1 has 5 and NGO 2 has 7, both are sent
  (12) and the other 8 stay on the board as "waiting for stock". Nothing is declined just because
  stock is short. When someone adds stock in that PIN, coordinators get a 🔔.
- **One trip per volunteer.** Everything one volunteer gives for a report goes on one delivery slip.
- **A message for each item**: "Blankets: 12 of 20 on the way (5 from NGO1, 7 from NGO2), 8 waiting",
  "Medicine: not sent: doctor camp tomorrow", and so on.
- **Words vs numbers.** The description box asks what you see, how many people and what they need.
  Bedrock (or the keyword reader) pulls the head count and amounts out of the words; if they differ
  from the form, or the amount looks too small or too big for the number of people, the coordinator
  sees a warning on the note. The form shows the same hint while typing.
- Phone numbers are exactly 10 digits (Indian mobile, a +91 prefix is accepted and removed).

### Exact needs, live tracking and notifications

- The report form has ticked item tags, each with a "how many" counter, plus a required number of
  people, area/landmark, PIN, an optional phone and an optional "use my location" pin.
- Volunteers move a delivery **Picked up → On my way (ETA) → Delivered**. Each step is one DynamoDB
  transaction on the delivery and the case together. While on the way, their phone can share its
  position every 20 seconds and the reporter sees a small road map with the ETA.
- Everyone has a 🔔 inbox (Notifications table): new report, proof checked, approved, on the way,
  delivered. With browser permission it also pops up a desktop notification.
- No OTP on purpose: this is help, not a shop.

### Live counter, Santa parade and cold-wave alert

- The home page shows **people helped**, items delivered and helpers on the way, refreshed every 10 seconds.
- Each delivery becomes a Santa in the "Santa aaye, tohfe laaye" parade. Volunteers can upload their
  own photo and choose to show their face on the Santa (off by default).
- A railway-notice strip shows tonight's low, feels-like temperature and air quality from
  **Open-Meteo**. On a cold night, coordinators see warmth items (blankets, shelter, warm clothes) first.

### Usernames and night mode

People pick a username at sign-up and log in with it or their verified email (Cognito username +
email alias). The site has a Day / Night switch: night is a light-blue winter night with a moon,
stars, heavier snowfall and a "Shubh raatri" greeting. The choice is remembered on the device.

### Categories

Seven categories, each with its own unit: food (meals), blankets, warm clothes (sets), medicine
(kits), shelter (beds), hygiene kits and baby care kits. The reporter can choose one; if they don't,
Bedrock (or the keyword fallback) picks it from their words. Stock lines belong to one category, and
matching only looks at stock of the same category and PIN code. A coordinator can fix a wrong
category with one click, which re-runs the match.

### The hard part: never promising the same thing twice

Deciding a report is **one DynamoDB transaction**: every ticked item moves `open → approved` only if
it is still open and its proof was marked genuine, every stock line drops only if enough remain,
pieces that come from other NGOs and the "still waiting" rest are created only once, and one
delivery per volunteer is written. All of it happens or none does. If someone else took stock in
the meantime, the plan is worked out again with fresh numbers (up to 3 times). A test fires six
approvals in parallel against stock for three people and checks stock never goes below zero and
never more is sent than there was.

If Bedrock is unavailable, a built-in Hindi / Hinglish keyword parser takes over, so a report is never lost.

## Privacy by design

No names or faces of people in need are collected. A report holds a head count, the items, an
area and a PIN code; a phone number and a map pin are optional and only shown to the coordinator and
the assigned volunteer. Volunteer faces appear on the home page only if the volunteer opts in. Volunteer phone numbers are visible only to coordinators.
Citizens never see volunteer IDs.

## Run locally (no AWS account needed)

```bash
pip install -r requirements-dev.txt
python local/dev_server.py     # http://localhost:8000  demo logins, password demo1234:
                               # log in as rohan / asha / kabir / admin (password demo1234)
pytest -q                      # 41 tests
```

Frontend development: `cd frontend && npm install && npm run dev` (proxies to the dev server).

## Deploy

See [docs/DEPLOY_GUIDE.md](docs/DEPLOY_GUIDE.md). In AWS CloudShell:

```bash
sam build && sam deploy --guided
bash scripts/package_frontend.sh          # writes config.js, makes frontend.zip for Amplify
bash scripts/make_admin.sh your_username
```

## Project layout

```
backend/
  sardi/core.py          shared: tables, auth (roles from Cognito + Users table), routing, errors
  sardi/parser.py        Bedrock parsing + keyword fallback
  sardi/cases.py         create a case, find matching stock
  public_api.py          Lambda: public stats
  citizen_api.py         Lambda: /me profile, my reports
  volunteer_api.py       Lambda: my stock, my deliveries
  admin_api.py           Lambda: decide a report (tick/cross, split, one transaction), re-match, verify volunteers
frontend/                React + Vite. src/components (Craft.jsx: snowfall, pinned notes, luggage-tag picker, split-flap board, rubber stamp, route line), src/pages (one per portal)
frontend/dist/           ready-built site (upload to Amplify)
template.yaml            AWS SAM: Cognito, 5 tables, S3 bucket, 4 Lambdas, HTTP API with JWT auth
local/                   dev server with fake AWS (moto) and fake sign-in
tests/                   pytest suite
scripts/                 package frontend, make admin, smoke test
```

## Limits and next steps

Matching scans Resources filtered by PIN (fine for a city; next: a GSI on PIN). Next: SMS alerts
through SNS, a service worker for phone push notifications, Bedrock Guardrails on report text, map view for coordinators, CloudWatch alarms.

## AI tools and credits

Built with help from Claude (Anthropic) for planning and code. UI effects (snowfall, shiny text,
count-up, spotlight cards) are our own implementations inspired by [React Bits](https://reactbits.dev).
Santa figures and all illustrations are our own SVG. Weather and air quality: [Open-Meteo](https://open-meteo.com)
(CC BY 4.0). Map links: OpenStreetMap / Google Maps (links only, no data copied).
Libraries: React, React Router, amazon-cognito-identity-js, Vite, boto3, moto.
Home page photos ("From the field"): stills from our own team's videos (Team Ek Prayas, Ek Muskan),
used with permission; a car number plate is blurred.
