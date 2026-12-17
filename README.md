# ❄ Sardi Saathi

**Winter help, matched fast.** Anyone can pin a need to the board, in Hindi, English or Hinglish:
people who are hungry, cold, sick or without a bed tonight. They pick a category (food, blankets,
warm clothes, medicine, shelter, hygiene kit, baby care) or just type, and Amazon Bedrock works out
what is needed. Sardi Saathi matches it to a verified shelter or volunteer with enough of **that
item** in the same PIN code, a coordinator approves it, and the volunteer marks it delivered. The
reporter watches it travel Reported → Matched → On the way → Delivered.

Built for **Winter Hacks 2026** (WeMakeDevs x AWS Builder Center).

- Live demo: `https://main.XXXX.amplifyapp.com` *(add after deploy)*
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
| **Public** | anyone, no login | Quick anonymous report, live impact numbers |
| **Citizen** | signed-in reporters | Report, track each report (Reported → Matched → On the way → Delivered), cancel |
| **Volunteer** | verified shelters / volunteers | Keep a shelf of stock per category (+/−, pause), see and complete assigned deliveries |
| **Admin** | coordinators (Cognito group `admin`) | Approve matches, re-match, fix a wrong category, verify or reject volunteers, see all data |

New volunteer accounts stay **pending until a coordinator verifies them**, so nobody can pose as a
shelter. Reporting does not require an account on purpose: at 11 PM next to someone shivering,
a sign-up form loses the report.

## Architecture

```
 React site (AWS Amplify Hosting)
   -> Amazon Cognito (sign-up, email verification, sign-in, groups)
   -> Amazon API Gateway HTTP API  (JWT authorizer checks the Cognito token, rate limiting)
        -> Lambda sardi-public     -> Cases, Resources (read) , Bedrock
        -> Lambda sardi-citizen    -> Users, Cases, Bedrock
        -> Lambda sardi-volunteer  -> Resources, Deliveries, Cases
        -> Lambda sardi-admin      -> all four tables
   -> Amazon DynamoDB: Users, Cases (GSI by reporter), Resources (GSI by owner), Deliveries (GSI by volunteer)
   -> Amazon Bedrock (Nova Lite): free text -> {people, need, area, pin}
```

Each portal is its own Lambda with **its own least-privilege IAM role**, so the public endpoint
physically cannot touch user records and a volunteer function cannot change user roles.

### Categories

Seven categories, each with its own unit: food (meals), blankets, warm clothes (sets), medicine
(kits), shelter (beds), hygiene kits and baby care kits. The reporter can choose one; if they don't,
Bedrock (or the keyword fallback) picks it from their words. Stock lines belong to one category, and
matching only looks at stock of the same category and PIN code. A coordinator can fix a wrong
category with one click, which re-runs the match.

### The hard part: never promising the same thing twice

Approving a case is **one DynamoDB transaction with three conditional writes**: the case moves
`matched → approved` only if it is still matched, the shelter's stock drops only if enough remain,
and the delivery is created only once. All three happen or none do. Two coordinators clicking at
the same moment get one success and one clear "Not enough meals left" message. A test fires
six approvals in parallel against stock for three and checks stock never goes below zero.

If Bedrock is unavailable, a built-in Hindi / Hinglish keyword parser takes over, so a report is never lost.

## Privacy by design

No names, photos, phone numbers or GPS of people in need are collected. Only a head count, the
type of need, an area and a PIN code. Volunteer phone numbers are visible only to coordinators.
Citizens never see volunteer IDs.

## Run locally (no AWS account needed)

```bash
pip install -r requirements-dev.txt
python local/dev_server.py     # http://localhost:8000  demo logins, password demo1234:
                               # citizen@demo.in  volunteer@demo.in  admin@demo.in
pytest -q                      # 19 tests
```

Frontend development: `cd frontend && npm install && npm run dev` (proxies to the dev server).

## Deploy

See [docs/DEPLOY_GUIDE.md](docs/DEPLOY_GUIDE.md). In AWS CloudShell:

```bash
sam build && sam deploy --guided
bash scripts/package_frontend.sh          # writes config.js, makes frontend.zip for Amplify
bash scripts/make_admin.sh you@example.com
```

## Project layout

```
backend/
  sardi/core.py          shared: tables, auth (roles from Cognito + Users table), routing, errors
  sardi/parser.py        Bedrock parsing + keyword fallback
  sardi/cases.py         create a case, find matching stock
  public_api.py          Lambda: anonymous report, stats
  citizen_api.py         Lambda: /me profile, my reports
  volunteer_api.py       Lambda: my stock, my deliveries
  admin_api.py           Lambda: approve (transaction), re-match, verify volunteers
frontend/                React + Vite. src/components (Craft.jsx: snowfall, pinned notes, luggage-tag picker, split-flap board, rubber stamp, route line), src/pages (one per portal)
frontend/dist/           ready-built site (upload to Amplify)
template.yaml            AWS SAM: Cognito, 4 tables, 4 Lambdas, HTTP API with JWT auth
local/                   dev server with fake AWS (moto) and fake sign-in
tests/                   pytest suite
scripts/                 package frontend, make admin, smoke test
```

## Limits and next steps

Matching scans Resources filtered by PIN (fine for a city; next: a GSI on PIN). Next: SNS / SMS
alerts to volunteers, Bedrock Guardrails on report text, map view for coordinators, CloudWatch alarms.

## AI tools and credits

Built with help from Claude (Anthropic) for planning and code. UI effects (snowfall, shiny text,
count-up, spotlight cards) are our own implementations inspired by [React Bits](https://reactbits.dev).
Libraries: React, React Router, amazon-cognito-identity-js, Vite, boto3, moto.
