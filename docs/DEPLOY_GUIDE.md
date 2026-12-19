# Sardi Saathi: run it and deploy it (beginner guide)

## Part A. Run it on your Windows laptop (10 minutes, free, no AWS)

You only need **Python** (python.org, tick "Add python.exe to PATH" while installing).
The website is already built (in `frontend/dist`), so you do **not** need Node.js for this.

Open PowerShell inside the project folder (the one with `README.md`), then:

```powershell
py -m pip install -r requirements-dev.txt
py local\dev_server.py
```

Open **http://localhost:8000**. Log in with a demo account (password `demo1234`):

| Account | What you can try |
|---|---|
| `rohan` (citizen@demo.in) | Report one or several needs with a photo/video, follow them, cancel |
| `asha` (volunteer@demo.in) | Change stock, move a delivery Picked up → On my way → Delivered, upload a Santa photo (Account) |
| `kabir` (volunteer) | Second volunteer with warm clothes and food |
| `admin` (admin@demo.in) | Check proof, approve matches, verify the waiting volunteer "Ravi", see everything |

Stop with Ctrl+C. Data resets on every restart. Run the tests with `py -m pytest -q` (47 pass).

**Changing the design?** Install Node.js LTS, then in `frontend\`: `npm install`, then
`npm run build`, and restart the dev server. (`npm run dev` gives live reload on port 5173
while `dev_server.py` keeps running.)

---

## Part B. Put it on AWS (about 45 minutes, browser only)

Cost: pennies. Everything is pay-per-request and nothing runs while idle.

```
Browser (Amplify) -> API Gateway (Cognito login check) -> 4 Lambdas -> 4 DynamoDB tables
                                                             \-> Bedrock (Nova Lite)
```

### 0. Pick ONE region (Sydney recommended)
Your account is on the new AWS "projects" plan, which blocks cross-Region features, so the AI model
must run inside your own region. Check your project's region at settings.aws.com/projects.
**Asia Pacific (Sydney) `ap-southeast-2`** runs Nova Lite in-Region. Select it in the console's
top-right menu and keep it there.

### 1. Safety (5 min)
Billing > Budgets > monthly budget with email alerts at $5 and $20. Turn on MFA for the root user.

### 2. Try the AI once (5 min)
Bedrock > Playground > Amazon Nova Lite. Ask: `Reply only JSON with people, need, area, pin: ek aunty ko tez bukhar hai, dawai chahiye, 302021`.
Accept any terms it asks for. The model ID should be `amazon.nova-lite-v1:0`.

### 3. Deploy the backend (15 min)
Click the `>_` **CloudShell** icon. Actions > Upload file > `sardi-saathi.zip`. Then:

```bash
unzip -q sardi-saathi.zip && cd sardi-saathi
sam build
sam deploy --guided
```

| Question | Answer |
|---|---|
| Stack Name | `sardi-saathi` (keep exactly this, the scripts use it) |
| AWS Region | `ap-southeast-2` (your region) |
| Parameter ModelId | press Enter (`amazon.nova-lite-v1:0`) |
| Confirm changes before deploy | `y` |
| Allow SAM CLI IAM role creation | `y` |
| Disable rollback | `n` |
| "... has no authentication. Is this okay?" (asked for the public stats route) | `y` |
| Save arguments to configuration file | `y` |

Type `y` at "Deploy this changeset?". After 3 to 4 minutes you get **Outputs**. Then:

```bash
bash scripts/smoke_test.sh https://YOUR-ApiUrl-FROM-OUTPUTS
```
Check you see numbers first and `Unauthorized` twice after. That means it works.
(Bedrock is checked when you send your first real report from the website.)

### 4. Put the website online (10 min)
```bash
bash scripts/package_frontend.sh
```
This writes your API and Cognito settings into the site and creates `frontend.zip`.
Actions > Download file > `sardi-saathi/frontend.zip`. Then **AWS Amplify > Create new app >
Deploy without Git**, name `sardi-saathi`, branch `main`, drop the zip, Save and deploy.
Open the `https://main.xxxx.amplifyapp.com` link.

### 5. Create your accounts (10 min)
1. On the live site, **Join** with a username and your own email, verify with the emailed code.
2. In CloudShell make yourself coordinator: `bash scripts/make_admin.sh your_username`.
   Log out and in again: the Admin portal appears.
3. Use a second email (or a friend) to **Join as volunteer**. Verify them from your Admin portal.
4. As the volunteer, add stock: pick a category tag, e.g. Food, 40 meals, "Demo Kitchen", Malviya Nagar, 302017.
   Add a second line, e.g. Blankets, 20, same PIN.

### 6. The demo story (for your video, under 3 minutes)
1. **Home page:** the cold-wave strip (tonight's low from Open-Meteo), the live "people helped"
   counter and the Santa parade. "Every Santa is a real delivery."
2. **Citizen (rohan):** tick **Food** and **Blankets**, set how many of each, 6 people, area + PIN 302017,
   add a photo. The receipt shows the match. Point at the 🔔: "Your report is on the board".
3. **Admin:** on a cold night warmth items come first. **Check proof → Looks genuine → Approve & send**.
   Stock drops in one DynamoDB transaction.
4. **Volunteer (asha):** Picked up → On my way (pick 15 min) → the citizen's page shows the rider on the
   road and the ETA, and the 🔔 says "Asha is on the way". Then **Delivered**.
5. **Home page again:** the counter goes up and a new Santa (with Asha's face if she chose it) joins the parade.
6. **No-oversell moment:** shelf of 5 blankets, two reports of 3: the second approve says
   "Not enough blankets left". Stock never goes below zero.
7. Press **Night** for the intro or outro shot.
8. 10 seconds of the AWS console: Cognito users, the 5 DynamoDB tables, S3 bucket, 4 Lambdas.

### When something breaks
| You see | Fix |
|---|---|
| Orange "Setup needed" bar | You uploaded a zip without running `package_frontend.sh` first |
| "Please verify your email" | Enter the code from the email (check spam) |
| Admin portal missing | Run `make_admin.sh`, then log out and back in |
| Volunteer sees "waiting for admin approval" | Approve them in Admin > Volunteers |
| "Server error" | CloudWatch > Log groups > `/aws/lambda/sardi-…` > newest stream |
| Photo upload fails on the live site | Re-run `package_frontend.sh` after every deploy; check the file is under 8 MB (videos 25 MB) |
| `parsed_by: keywords` | Bedrock refused; the log line `bedrock parse failed` says why (usually model/region) |
| `sam deploy` says a function name already exists | Delete old hand-made Lambdas named `sardi-*`, then deploy again |

### After the hackathon
Empty the proof bucket first (S3 > the bucket named `sardi-saathi-proofbucket-…` > Empty), then
`sam delete --stack-name sardi-saathi`, then delete the Amplify app.
