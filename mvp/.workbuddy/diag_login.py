import json
import urllib.request
import http.cookiejar

BASE = "https://pv-triage-mvp.app.workbuddy.host"
CODE = "4EVYPD3QF4"

jar = http.cookiejar.CookieJar()
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))


def req(url, data=None, headers=None):
    body = json.dumps(data).encode() if data is not None else None
    h = {"Content-Type": "application/json"} if data is not None else {}
    h.update(headers or {})
    r = urllib.request.Request(url, data=body, headers=h)
    try:
        with opener.open(r, timeout=30) as resp:
            return resp.status, resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")


s, b = req(f"{BASE}/?sharecode={CODE}")
print("INDEX", s, "cookies", [c.name for c in jar])

s, b = req(f"{BASE}/auth/login?sharecode={CODE}", {"username": "asset", "password": "demo1234"})
print("LOGIN", s, b[:250])
token = json.loads(b).get("data", {}).get("token") if s == 200 else None
print("TOKEN_LEN", len(token or ""))

if token:
    for label, url in [
        ("ME_NOCODE", f"{BASE}/auth/me"),
        ("ME_CODE", f"{BASE}/auth/me?sharecode={CODE}"),
    ]:
        s, b = req(url, headers={"Authorization": f"Bearer {token}"})
        print(label, s, b[:350])
