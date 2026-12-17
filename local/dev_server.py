"""Run the WHOLE app on your laptop with a fake AWS (moto). No account, no cost.

    pip install -r requirements-dev.txt
    python local/dev_server.py            (Windows: py local\\dev_server.py)
    open http://localhost:8000

It runs the exact same four portal Lambdas that run on AWS. Sign-in is faked with demo
accounts (password demo1234): citizen@demo.in, volunteer@demo.in, admin@demo.in.
You can also sign up new accounts. Data lives in memory and resets when you stop it.
"""
import base64
import json
import os
import re
import sys
import uuid
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "backend"))
sys.path.insert(0, os.path.join(ROOT, "local"))
os.environ.setdefault("AWS_DEFAULT_REGION", "ap-southeast-2")
os.environ.setdefault("AWS_ACCESS_KEY_ID", "testing")
os.environ.setdefault("AWS_SECRET_ACCESS_KEY", "testing")
os.environ["MODEL_ID"] = ""  # local mode: free keyword parser

from moto import mock_aws  # noqa: E402

import admin_api  # noqa: E402
import citizen_api  # noqa: E402
import public_api  # noqa: E402
import volunteer_api  # noqa: E402
from fake_aws import create_tables  # noqa: E402

DIST = os.path.join(ROOT, "frontend", "dist")
PASSWORD = "demo1234"
# email -> claims; stands in for Amazon Cognito
ACCOUNTS = {
    "citizen@demo.in": {"sub": "demo-citizen", "email": "citizen@demo.in"},
    "volunteer@demo.in": {"sub": "demo-volunteer", "email": "volunteer@demo.in"},
    "admin@demo.in": {"sub": "demo-admin", "email": "admin@demo.in", "cognito:groups": "[admin]"},
}
PASSWORDS = {e: PASSWORD for e in ACCOUNTS}
PORTALS = [("/public/", public_api), ("/me", citizen_api), ("/citizen/", citizen_api),
           ("/volunteer/", volunteer_api), ("/admin/", admin_api)]
ROUTE_IDS = re.compile(r"^(/citizen/reports|/volunteer/resources|/volunteer/deliveries|/admin/cases|/admin/volunteers)/([^/]+)(/[a-z]+)?$")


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


def seed():
    """Demo data: an approved volunteer with 4 stock points, and a few reports."""
    vol = ACCOUNTS["volunteer@demo.in"]
    call("GET", "/me", claims=ACCOUNTS["admin@demo.in"])
    call("PUT", "/me", json.dumps({"display_name": "Asha", "role": "volunteer", "org": "Jaipur Warmth Network",
                                   "phone": "90000 00000", "area": "Malviya Nagar", "pin": "302017"}), vol)
    call("POST", "/admin/volunteers/demo-volunteer/approve", claims=ACCOUNTS["admin@demo.in"])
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
    cit = ACCOUNTS["citizen@demo.in"]
    call("PUT", "/me", json.dumps({"display_name": "Rohan", "area": "Mansarovar", "pin": "302020"}), cit)
    call("POST", "/citizen/reports", json.dumps({"text": "5 bachche thand me bahar so rahe hain, Mansarovar", "pin": "302020"}), cit)
    call("POST", "/public/reports", json.dumps({"text": "ek budhe baba ko garam kapde chahiye, Vaishali Nagar", "pin": "302021"}))
    call("POST", "/public/reports", json.dumps({"text": "station ke bahar 6 log bhookhe hain", "pin": "302017", "category": "food"}))
    call("POST", "/public/reports", json.dumps({"text": "ek aunty ko tez bukhar hai, dawai chahiye", "pin": "302021"}))
    # a second volunteer waiting for approval
    pending = {"sub": "demo-pending", "email": "ravi@demo.in"}
    ACCOUNTS["ravi@demo.in"] = pending
    PASSWORDS["ravi@demo.in"] = PASSWORD
    call("PUT", "/me", json.dumps({"display_name": "Ravi", "role": "volunteer", "org": "Ravi Seva Samiti",
                                   "phone": "98000 00000", "area": "C-Scheme", "pin": "302001"}), pending)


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

    def api(self, method):
        path = urlparse(self.path).path[len("/api"):]
        raw = self.body()
        if path in ("/dev/login", "/dev/signup") and method == "POST":
            data = json.loads(raw or "{}")
            email = str(data.get("email", "")).strip().lower()
            password = str(data.get("password", ""))
            if path == "/dev/signup":
                if email in ACCOUNTS:
                    return self.send_json(400, {"error": "An account with this email already exists. Try signing in."})
                if len(password) < 8:
                    return self.send_json(400, {"error": "Password needs at least 8 characters"})
                ACCOUNTS[email] = {"sub": "local-" + uuid.uuid4().hex[:8], "email": email}
                PASSWORDS[email] = password
            elif PASSWORDS.get(email) != password:
                return self.send_json(400, {"error": "Wrong email or password."})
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
        seed()
        print("Sardi Saathi running on http://localhost:%d  (fake AWS, demo data loaded)" % port)
        print("Demo logins (password demo1234): citizen@demo.in  volunteer@demo.in  admin@demo.in")
        ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()


if __name__ == "__main__":
    main()
