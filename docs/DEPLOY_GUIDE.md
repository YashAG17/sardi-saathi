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
| `rohan` (citizen@demo.in) | Report one or several needs with a photo/video, follow each item, watch Asha come, cancel |
| `asha` (volunteer@demo.in) | Change stock, move a trip Picked up → On my way → Delivered, upload a Santa photo and join the Who's helping board (Account) |
| `kabir` (volunteer) | Second volunteer with warm clothes, food and blankets |
| `admin` (admin@demo.in) | Check proof, tick / cross the items of a report (try the Mansarovar bus stand one: blankets split over two helpers), verify the waiting volunteer "Ravi" |

Stop with Ctrl+C. Data resets on every restart. Run the tests with `py -m pytest -q` (48 pass).

**Changing the design?** Install Node.js LTS, then in `frontend\`: `npm install`, then
`npm run build`, and restart the dev server. (`npm run dev` gives live reload on port 5173
while `dev_server.py` keeps running.)

---

## Part B. Put it on AWS (about 45 minutes, browser only)

Cost: pennies. Everything is pay-per-request and nothing runs while idle.

```
Browser (Amplify) -> API Gateway (Cognito login check) -> 4 Lambdas -> 5 DynamoDB tables
                                                             \-> Bedrock (Nova Lite), S3 (proof photos)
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

(`sam build` is not needed: there are no extra Python packages. In CloudShell it can fail on a
Python 3.13 check, so skip it.)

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
1. **Home page:** the cold-wave notice (Open-Meteo), the "From the field" photos, the live
   "people helped" counter, the Who's helping board and the Santa parade. "Every Santa is a real delivery."
2. **Citizen (rohan):** tick **Food** and **Blankets**, set how many of each and how many people,
   describe what you see (try a different head count to show the warning), area + PIN, add a photo.
   Point at the 🔔: "Your report is on the board".
3. **Admin:** one note for the whole report. **Check proof → Looks genuine.** Read the live plan
   ("6 from Kabir + 3 from Asha · 6 will wait"). Cross one item and pick a reason, then **Send**.
   Stock drops in one DynamoDB transaction, split across helpers.
4. **Citizen again:** each item shows Approved, Waiting for stock or Not sent with "Reason: …",
   and the 🔔 has a message for each one.
5. **Volunteer (asha):** one slip with everything for this trip. Picked up → On my way (pick 15 min)
   → the citizen's page shows the rider and the ETA. Then **Delivered**.
6. **Home page again:** the counter goes up and a new Santa joins the parade.
7. Press **Night** for the intro or outro shot.
8. 10 seconds of the AWS console: Cognito users, the 5 DynamoDB tables, S3 bucket, 4 Lambdas, Bedrock.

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

### Updating a live deploy
Upload the new `sardi-saathi.zip` to CloudShell, then:
```bash
cp sardi-saathi/samconfig.toml ~/ 2>/dev/null; rm -rf sardi-saathi
unzip -o sardi-saathi.zip && cp ~/samconfig.toml sardi-saathi/ 2>/dev/null
cd sardi-saathi && sam deploy && bash scripts/package_frontend.sh
```
Download `sardi-saathi/frontend.zip` and drop it in **Amplify > sardi-saathi > Deploy updates**.

### After the hackathon
Empty the proof bucket first (S3 > the bucket named `sardi-saathi-proofbucket-…` > Empty), then
`sam delete --stack-name sardi-saathi`, then delete the Amplify app.
