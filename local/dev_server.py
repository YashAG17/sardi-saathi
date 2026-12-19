"""Run the WHOLE app on your laptop with a fake AWS (moto). No account, no cost.

    pip install -r requirements-dev.txt
    python local/dev_server.py            (Windows: py local\\dev_server.py)
    open http://localhost:8000

It runs the exact same four portal Lambdas that run on AWS. Sign-in is faked with demo
accounts (password demo1234): log in as rohan, asha, kabir or admin (or their emails
citizen@demo.in, volunteer@demo.in, admin@demo.in).
You can also sign up new accounts. Data lives in memory and resets when you stop it.
"""
import base64
import json
import os
import re
import sys
import uuid
from email.parser import BytesParser
from email.policy import HTTP
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "backend"))
sys.path.insert(0, os.path.join(ROOT, "local"))
os.environ.setdefault("AWS_DEFAULT_REGION", "ap-southeast-2")
os.environ.setdefault("AWS_ACCESS_KEY_ID", "testing")
os.environ.setdefault("AWS_SECRET_ACCESS_KEY", "testing")
os.environ["MODEL_ID"] = ""  # local mode: free keyword parser
os.environ["PROOF_BUCKET"] = "sardi-proof-local"
os.environ["LOCAL_UPLOADS"] = "1"  # proof uploads go to this server, which stores them in fake S3

import boto3  # noqa: E402
from moto import mock_aws  # noqa: E402

import admin_api  # noqa: E402
import citizen_api  # noqa: E402
import public_api  # noqa: E402
import volunteer_api  # noqa: E402
from fake_aws import create_proof_bucket, create_tables  # noqa: E402

DIST = os.path.join(ROOT, "frontend", "dist")
DEMO_PROOF = os.path.join(ROOT, "local", "demo_proof")
MAX_UPLOAD = 25 * 1024 * 1024
PASSWORD = "demo1234"
# email -> claims; stands in for Amazon Cognito
ACCOUNTS = {
    "citizen@demo.in": {"sub": "demo-citizen", "email": "citizen@demo.in", "cognito:username": "rohan"},
    "volunteer@demo.in": {"sub": "demo-volunteer", "email": "volunteer@demo.in", "cognito:username": "asha"},
    "admin@demo.in": {"sub": "demo-admin", "email": "admin@demo.in", "cognito:username": "admin",
                      "cognito:groups": "[admin]"},
}
PASSWORDS = {e: PASSWORD for e in ACCOUNTS}
PORTALS = [("/public/", public_api), ("/me", citizen_api), ("/citizen/", citizen_api),
           ("/volunteer/", volunteer_api), ("/admin/", admin_api)]
USERNAME = re.compile(r"^[a-z0-9_.]{3,20}$")
ROUTE_IDS = re.compile(r"^(/citizen/reports|/volunteer/resources|/volunteer/deliveries|/admin/cases|/admin/reports|/admin/volunteers)/([^/]+)(/[a-z]+)?$")


def token_for(email):
    return "dev." + base64.urlsafe_b64encode(json.dumps(ACCOUNTS[email]).encode()).decode()


def claims_from(header):
    if not header or not header.startswith("Bearer dev."):
        return None
    try:
        return json.loads(base64.urlsafe_b64decode(header[len("Bearer dev."):].encode()))
    except ValueError:
        return None


def call(method, path, body=None, claims=None):
    """Turn an HTTP request into the same event API Gateway sends, and run the right Lambda."""
    event = {"routeKey": method + " " + path, "body": body}
    m = ROUTE_IDS.match(path)
    if m:
        event["routeKey"] = "%s %s/{id}%s" % (method, m.group(1), m.group(3) or "")
        event["pathParameters"] = {"id": m.group(2)}
    if claims:
        event["requestContext"] = {"authorizer": {"jwt": {"claims": claims}}}
    for prefix, module in PORTALS:
        if path.startswith(prefix):
            if prefix != "/public/" and claims is None:  # what the JWT authorizer does on AWS
                return 401, {"message": "Unauthorized"}
            r = module.lambda_handler(event, None)
            return r["statusCode"], json.loads(r["body"])
    return 404, {"error": "Not found"}


def placeholder_png(w=320, h=210):
    """A plain night-sky picture, used if the demo photos in local/demo_proof are missing."""
    import struct
    import zlib
    rows = b"".join(b"\x00" + bytes((20 + y // 8, 28 + y // 7, 60 + y // 5) if y < h * 2 // 3 else (70, 70, 75)) * w
                    for y in range(h))

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def put_demo_proof(claims, filename):
    """Seed helper: what the browser does, with one of the demo photos in local/demo_proof."""
    path = os.path.join(DEMO_PROOF, filename)
    if os.path.exists(path):
        with open(path, "rb") as f:
            data, ctype = f.read(), "image/jpeg"
    else:
        data, ctype = placeholder_png(), "image/png"
    _, ticket = call("POST", "/citizen/proof-upload", json.dumps({"content_type": ctype, "size": len(data)}), claims)
    boto3.client("s3").put_object(Bucket=os.environ["PROOF_BUCKET"], Key=ticket["key"], Body=data, ContentType=ctype)
    return ticket["key"]


def demo_report(claims, photo, verified=False, **body):
    body["proof"] = [put_demo_proof(claims, photo)]
    _, case = call("POST", "/citizen/reports", json.dumps(body), claims)
    if verified:
        call("POST", "/admin/cases/%s/verify" % case["case_id"], json.dumps({"genuine": True}), ACCOUNTS["admin@demo.in"])
    return case


def deliver(case_id, vol, steps=("picked_up", "on_the_way", "delivered"), eta=None, trail=()):
    """Seed helper: a coordinator approves, then the volunteer moves the delivery along."""
    _, out = call("POST", "/admin/cases/%s/approve" % case_id, claims=ACCOUNTS["admin@demo.in"])
    return move_trip(out.get("delivery_id"), vol, steps, eta, trail)


def move_trip(did, vol, steps=("picked_up", "on_the_way", "delivered"), eta=None, trail=()):
    for step in steps:
        if step == "delivered":
            call("POST", "/volunteer/deliveries/%s/delivered" % did, claims=vol)
        else:
            body = {"status": step}
            if step == "on_the_way" and eta:
                body["eta_minutes"] = eta
            call("POST", "/volunteer/deliveries/%s/status" % did, json.dumps(body), vol)
            if step == "on_the_way":
                for lat, lng in trail:
                    call("POST", "/volunteer/deliveries/%s/location" % did, json.dumps({"lat": lat, "lng": lng}), vol)
    return did


def seed():
    """Demo data: an approved volunteer with stock in every category, and reports with proof photos."""
    vol = ACCOUNTS["volunteer@demo.in"]
    call("GET", "/me", claims=ACCOUNTS["admin@demo.in"])
    call("PUT", "/me", json.dumps({"display_name": "Asha", "role": "volunteer", "org": "Jaipur Warmth Network",
                                   "phone": "90000 00000", "area": "Malviya Nagar", "pin": "302017"}), vol)
    call("POST", "/admin/volunteers/demo-volunteer/approve", claims=ACCOUNTS["admin@demo.in"])
    call("PUT", "/me", json.dumps({"display_name": "Asha", "area": "Malviya Nagar", "pin": "302017",
                                   "show_org": True}), vol)  # listed on the "Who's helping" board
    stock = [("Rain Basera, Malviya Nagar", "Malviya Nagar", "302017", "blankets", 20, "shelter"),
             ("Rain Basera, Malviya Nagar", "Malviya Nagar", "302017", "shelter", 12, "shelter"),
             ("Annapurna Rasoi", "Malviya Nagar", "302017", "food", 40, "ngo"),
             ("Mansarovar Seva Kendra", "Mansarovar", "302020", "blankets", 8, "ngo"),
             ("Mansarovar Seva Kendra", "Mansarovar", "302020", "warm_clothes", 15, "ngo"),
             ("Asha's pharmacy kit", "Vaishali Nagar", "302021", "medicine", 6, "volunteer"),
             ("Vaishali Community Hall", "Vaishali Nagar", "302021", "food", 25, "shelter"),
             ("Vaishali Community Hall", "Vaishali Nagar", "302021", "hygiene", 10, "shelter")]
    for name, area, pin, cat, n, kind in stock:
        call("POST", "/volunteer/resources", json.dumps({"name": name, "area": area, "pin": pin, "category": cat,
                                                         "quantity": n, "type": kind}), vol)
    # a second verified volunteer, so the Santa banner has more than one face
    kabir = {"sub": "demo-kabir", "email": "kabir@demo.in", "cognito:username": "kabir"}
    ACCOUNTS["kabir@demo.in"] = kabir
    PASSWORDS["kabir@demo.in"] = PASSWORD
    call("PUT", "/me", json.dumps({"display_name": "Kabir", "role": "volunteer", "org": "Pink City Rotaract",
                                   "phone": "91000 00000", "area": "Mansarovar", "pin": "302020"}), kabir)
    call("POST", "/admin/volunteers/demo-kabir/approve", claims=ACCOUNTS["admin@demo.in"])
    call("PUT", "/me", json.dumps({"display_name": "Kabir", "area": "Mansarovar", "pin": "302020",
                                   "show_face": True, "show_org": True}), kabir)  # Kabir chose to appear by name
    for name, cat, n in [("Rotaract van", "warm_clothes", 30), ("Rotaract van", "food", 50),
                         ("Rotaract van", "blankets", 6)]:
        call("POST", "/volunteer/resources", json.dumps({"name": name, "area": "Mansarovar", "pin": "302020",
                                                         "category": cat, "quantity": n, "type": "ngo"}), kabir)
    cit = ACCOUNTS["citizen@demo.in"]
    call("PUT", "/me", json.dumps({"display_name": "Rohan", "area": "Mansarovar", "pin": "302020"}), cit)
    # finished deliveries (they appear as Santas on the home page)
    done = demo_report(cit, "flyover.jpg", verified=True, text="5 bachche thand me bahar so rahe hain",
                       area="Mansarovar flyover", pin="302020", people=5,
                       items=[{"category": "blankets", "quantity": 5}, {"category": "food", "quantity": 5}])
    for item in done["items"]:
        deliver(item["case_id"], vol if item["need"] == "blankets" else kabir)
    old = demo_report(cit, "flyover.jpg", verified=True, text="ek budhe baba ko sweater chahiye",
                      area="Mansarovar sector 7", pin="302020", people=1,
                      items=[{"category": "warm_clothes", "quantity": 2}])
    deliver(old["case_id"], kabir)
    # one on the way right now, with a live location trail (Rohan can watch it on "My reports")
    live = demo_report(cit, "station.jpg", verified=True, text="teen log thand me hain, khana aur kambal chahiye",
                       area="Malviya Nagar, near Gaurav Tower", pin="302017", people=3, contact="98290 00000",
                       lat="26.8530", lng="75.8120",
                       items=[{"category": "blankets", "quantity": 3}, {"category": "food", "quantity": 3}])
    # a big one waiting on the board: more blankets than any one NGO has (split + "still waiting"),
    # and the words say a different head count than the form (the coordinator sees a warning)
    demo_report(cit, "flyover.jpg", verified=True, area="Mansarovar bus stand", pin="302020", people=15,
                text="Mansarovar bus stand pe 12 log raat ko thand me hain, 15 kambal aur garam kapde chahiye. "
                     "Do logon ko bukhar bhi hai.", contact="98290 11111",
                items=[{"category": "blankets", "quantity": 15}, {"category": "warm_clothes", "quantity": 15},
                       {"category": "medicine", "quantity": 2}])
    meera = {"sub": "demo-meera", "email": "meera@demo.in", "cognito:username": "meera"}
    ACCOUNTS["meera@demo.in"] = meera
    PASSWORDS["meera@demo.in"] = PASSWORD
    call("PUT", "/me", json.dumps({"display_name": "Meera", "area": "Malviya Nagar", "pin": "302017"}), meera)
    demo_report(meera, "station.jpg", text="station ke bahar 6 log bhookhe hain", pin="302017", people=6,
                area="Gandhinagar station", items=[{"category": "food", "quantity": 6}])
    demo_report(meera, "medicine.jpg", text="ek aunty ko tez bukhar hai, dawai chahiye", pin="302021", people=1,
                area="Vaishali Nagar", items=[{"category": "medicine", "quantity": 1}])
    demo_report(cit, "flyover.jpg", text="ek budhe baba ko garam kapde chahiye, Vaishali Nagar", pin="302021",
                people=1, items=[{"category": "warm_clothes", "quantity": 1}])
    # a second volunteer waiting for approval
    pending = {"sub": "demo-pending", "email": "ravi@demo.in", "cognito:username": "ravi"}
    ACCOUNTS["ravi@demo.in"] = pending
    PASSWORDS["ravi@demo.in"] = PASSWORD
    call("PUT", "/me", json.dumps({"display_name": "Ravi", "role": "volunteer", "org": "Ravi Seva Samiti",
                                   "phone": "98000 00000", "area": "C-Scheme", "pin": "302001"}), pending)
    for account in list(ACCOUNTS.values()):  # old seed messages count as read...
        call("POST", "/me/notifications/read", claims=account)
    # ...so the bell shows what is happening right now: Asha is on her way to Rohan's report
    # food and blankets both come from Asha's shelves: one decision, one trip with both
    _, out = call("POST", "/admin/reports/%s/decide" % live["group_id"],
                  json.dumps({"send": [i["case_id"] for i in live["items"]]}), ACCOUNTS["admin@demo.in"])
    move_trip(out["deliveries"][0], vol, steps=("picked_up", "on_the_way"), eta=12,
              trail=[("26.8712", "75.7905"), ("26.8655", "75.7990"), ("26.8601", "75.8050")])


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=DIST, **kw)

    def log_message(self, fmt, *args):
        if "/api/" in self.path:
            super().log_message(fmt, *args)

    def send_json(self, code, data):
        raw = json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(n).decode() if n else None

    def upload(self):
        """Stands in for the S3 presigned POST: multipart form with key, Content-Type and file."""
        claims = claims_from(self.headers.get("Authorization"))
        n = int(self.headers.get("Content-Length") or 0)
        if not claims:
            return self.send_json(401, {"error": "Please log in"})
        if n > MAX_UPLOAD + 10000:
            return self.send_json(400, {"error": "That file is too big"})
        head = ("Content-Type: %s\r\n\r\n" % self.headers.get("Content-Type", "")).encode()
        msg = BytesParser(policy=HTTP).parsebytes(head + self.rfile.read(n))
        parts = {p.get_param("name", header="content-disposition"): p for p in msg.iter_parts()}
        key = parts["key"].get_content().strip() if "key" in parts else ""
        ctype = parts["Content-Type"].get_content().strip() if "Content-Type" in parts else ""
        data = parts["file"].get_payload(decode=True) if "file" in parts else b""
        if not key.startswith(("proofs/%s/" % claims["sub"], "avatars/%s/" % claims["sub"])) or not data:
            return self.send_json(403, {"error": "Upload refused"})
        boto3.client("s3").put_object(Bucket=os.environ["PROOF_BUCKET"], Key=key, Body=data, ContentType=ctype)
        self.send_response(204)
        self.end_headers()

    def proof(self):
        """Local only: shows a proof file. On AWS, coordinators get 10-minute presigned S3 links."""
        key = parse_qs(urlparse(self.path).query).get("key", [""])[0]
        try:
            obj = boto3.client("s3").get_object(Bucket=os.environ["PROOF_BUCKET"], Key=key)
        except Exception:
            return self.send_error(404)
        raw = obj["Body"].read()
        self.send_response(200)
        self.send_header("Content-Type", obj.get("ContentType", "application/octet-stream"))
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def api(self, method):
        path = urlparse(self.path).path[len("/api"):]
        if path == "/dev/upload" and method == "POST":
            return self.upload()
        if path == "/dev/proof" and method == "GET":
            return self.proof()
        raw = self.body()
        if path in ("/dev/login", "/dev/signup") and method == "POST":
            data = json.loads(raw or "{}")
            password = str(data.get("password", ""))
            taken = {a.get("cognito:username") for a in ACCOUNTS.values()}
            if path == "/dev/signup":
                email = str(data.get("email", "")).strip().lower()
                username = str(data.get("username", "")).strip().lower()
                if not USERNAME.match(username):
                    return self.send_json(400, {"error": "Username: 3 to 20 letters, numbers, _ or ."})
                if username in taken:
                    return self.send_json(400, {"error": "That username is taken. Try another one."})
                if email in ACCOUNTS:
                    return self.send_json(400, {"error": "An account with this email already exists. Try signing in."})
                if len(password) < 8:
                    return self.send_json(400, {"error": "Password needs at least 8 characters"})
                ACCOUNTS[email] = {"sub": "local-" + uuid.uuid4().hex[:8], "email": email, "cognito:username": username}
                PASSWORDS[email] = password
            else:  # like Cognito with an email alias: log in with the username or the email
                login = str(data.get("login") or data.get("email") or "").strip().lower()
                email = next((e for e, a in ACCOUNTS.items() if login in (e, a.get("cognito:username"))), "")
                if not email or PASSWORDS.get(email) != password:
                    return self.send_json(400, {"error": "Wrong username/email or password."})
            return self.send_json(200, {"token": token_for(email)})
        code, out = call(method, path, raw, claims_from(self.headers.get("Authorization")))
        self.send_json(code, out)

    def do_GET(self):
        if self.path.startswith("/api/"):
            return self.api("GET")
        if self.path.startswith("/config.js"):
            raw = b"window.SARDI_CONFIG = { mode: 'local', apiUrl: '/api', banners: [] };\n"
            self.send_response(200)
            self.send_header("Content-Type", "application/javascript")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            return self.wfile.write(raw)
        return super().do_GET()

    def do_POST(self):
        return self.api("POST") if self.path.startswith("/api/") else self.send_error(404)

    def do_PUT(self):
        return self.api("PUT") if self.path.startswith("/api/") else self.send_error(404)


def main():
    if not os.path.exists(os.path.join(DIST, "index.html")):
        sys.exit("frontend/dist is missing. Run:  cd frontend && npm install && npm run build")
    port = int(os.environ.get("PORT", "8000"))
    with mock_aws():
        create_tables()
        create_proof_bucket(os.environ["PROOF_BUCKET"])
        seed()
        print("Sardi Saathi running on http://localhost:%d  (fake AWS, demo data loaded)" % port)
        print("Demo logins (password demo1234): rohan (neighbour)  asha, kabir (volunteers)  admin (coordinator)")
        ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()


if __name__ == "__main__":
    main()
