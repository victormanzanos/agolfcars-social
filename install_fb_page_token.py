#!/usr/bin/env python3
"""Installs a NEW Facebook Page token for Art's Golf Cars that can also read form leads.

WHY (24-dec-2026): the ERP brings the leads of the Facebook instant forms into the ERP
(api/metaleads.php), but the Page token on the server was granted without `leads_retrieval`
and Meta answers (#200). A new user token with that permission is generated in the Graph API
Explorer (app "Art Golf Cars"); this script turns it into the Page token that never expires and
puts it in the two places that must stay equal:
  1. Keychain AGOLFCARS_FB_PAGE_TOKEN (the old one is kept as AGOLFCARS_FB_PAGE_TOKEN_PREV)
  2. VPS ~/social-engine/fb.json field page_token (inventory posts, ads catalog, form leads)

Use: copy the USER token (button Copy in the Graph API Explorer) and run
    /usr/bin/python3 ~/agolfcars-social/install_fb_page_token.py
No token is ever printed or passed in argv (stdin only) and the clipboard is emptied at the end.
Nothing is written unless the new Page token is valid, never expires, keeps every permission the
old one had (so the Facebook posts keep working) and can read the leads of a form.
"""
import datetime, json, os, shutil, subprocess, sys, urllib.error, urllib.parse, urllib.request

SECRETS = os.path.expanduser("~/Code/CyberSecurity/scripts/secrets.sh")
GRAPH = "https://graph.facebook.com/v21.0"   # same version as api/adscatalog.php (ADSCAT_GRAPH)
# WHY this list: what the token on the server had on 24-dec-2026; losing one would break the inventory
# posts or the ads catalog in silence, so a new token without any of them is refused.
MUST_KEEP = ["pages_show_list", "pages_read_engagement", "pages_manage_metadata", "pages_read_user_content",
             "pages_manage_ads", "pages_manage_posts", "pages_manage_engagement"]
NEW_SCOPE = "leads_retrieval"
SSHPASS = shutil.which("sshpass") or next((c for c in ("/usr/local/bin/sshpass", "/opt/homebrew/bin/sshpass") if os.path.exists(c)), "sshpass")
DRY = "--dry-run" in sys.argv   # checks everything, writes nothing


def sh(args, **kw):
    return subprocess.run(args, capture_output=True, text=True, **kw)


def fail(msg):
    print("ERROR:", msg)
    sys.exit(1)


def secret(name):
    r = sh([SECRETS, "get", name])
    if r.returncode != 0 or not r.stdout.strip():
        fail("Keychain item missing: " + name)
    return r.stdout.strip()


def graph(path, **params):
    url = GRAPH + "/" + path.lstrip("/") + "?" + urllib.parse.urlencode(params)
    try:
        with urllib.request.urlopen(url, timeout=30) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        try:
            return json.load(e)
        except Exception:
            return {"error": {"code": e.code, "message": "HTTP %s" % e.code}}
    except Exception as e:   # network down, DNS
        return {"error": {"code": 0, "message": type(e).__name__}}


def err(j):
    e = j.get("error") or {}
    # WHY only code and message: Meta's error text never contains the token; the URL (which does) is never shown
    return "(%s) %s" % (e.get("code"), str(e.get("message", ""))[:200])


def ssh(remote, stdin=None):
    env = {**os.environ, "SSHPASS": secret("AGOLFCARS_CPANEL_PASSWORD")}
    return subprocess.run([SSHPASS, "-e", "ssh", "-o", "StrictHostKeyChecking=accept-new", "-o", "LogLevel=ERROR",
                           "agolfcars@" + secret("GODADDY_VPS_HOST"), remote],
                          input=stdin, capture_output=True, text=True, env=env, timeout=90)


def main():
    user_tok = sh(["pbpaste"]).stdout.strip()
    # WHY these checks: an empty clipboard, a URL or a sentence must stop here, before any call is made with it
    if len(user_tok) < 100 or not user_tok.startswith("EAA") or any(c.isspace() for c in user_tok):
        fail("the clipboard does not hold a Facebook token (copy it with the Copy button of the Graph API Explorer)")
    app_id, app_secret, page_id = secret("AGOLFCARS_META_APP_ID"), secret("AGOLFCARS_META_APP_SECRET"), secret("AGOLFCARS_FB_PAGE_ID")

    d = graph("debug_token", input_token=user_tok, access_token=app_id + "|" + app_secret).get("data") or {}
    if not d.get("is_valid"):
        fail("the token in the clipboard is not valid (expired, or copied only in part)")
    if str(d.get("app_id")) != app_id:
        fail("the token belongs to another Meta app, not to Art Golf Cars: choose that app in the Explorer")
    if NEW_SCOPE not in (d.get("scopes") or []):
        fail("the token was generated without the permission leads_retrieval: add it in the Explorer and generate again")

    long_tok = graph("oauth/access_token", grant_type="fb_exchange_token", client_id=app_id, client_secret=app_secret, fb_exchange_token=user_tok)
    if "access_token" not in long_tok:
        fail("Meta did not exchange the token for a long-lived one: " + err(long_tok))
    pages = graph("me/accounts", fields="id,name,access_token", limit=100, access_token=long_tok["access_token"])
    if "error" in pages:
        fail("could not list the Pages of the user: " + err(pages))
    page = next((p for p in pages.get("data", []) if str(p.get("id")) == page_id), None)
    if not page:
        # WHY: a Page managed through a Business portfolio is often missing from me/accounts (seen 24-dec-2026: empty
        # list while every permission pointed at the Page); asking for the Page itself returns its token.
        direct = graph(page_id, fields="id,name,access_token", access_token=long_tok["access_token"])
        if str(direct.get("id")) == page_id:
            page = direct
    if not page or not page.get("access_token"):
        fail("the user's token does not include the Art's Golf Cars Page: tick that Page in Facebook's permission dialog")
    page_tok = page["access_token"]

    pd = graph("debug_token", input_token=page_tok, access_token=app_id + "|" + app_secret).get("data") or {}
    scopes = pd.get("scopes") or []
    if not pd.get("is_valid") or pd.get("type") != "PAGE":
        fail("the Page token Meta returned is not valid")
    if pd.get("expires_at") not in (0, None):
        fail("the Page token would expire; expected one that never expires (the exchange for a long-lived token did not work)")
    missing = [s for s in MUST_KEEP + [NEW_SCOPE] if s not in scopes]
    if missing:
        fail("the new Page token lacks permissions the server needs: " + ", ".join(missing) + ". Nothing was changed. "
             "In the Explorer add them next to leads_retrieval and generate again.")
    forms = graph(page_id + "/leadgen_forms", fields="id,name,status", limit=20, access_token=page_tok)
    if "error" in forms:
        fail("the new token cannot list the forms of the Page: " + err(forms))
    active = [f for f in forms.get("data", []) if str(f.get("status", "")).upper() == "ACTIVE"]
    if not active:
        fail("the Page has no active form to test the reading of leads on")
    leads = graph(active[0]["id"] + "/leads", fields="id", limit=1, access_token=page_tok)
    if "error" in leads:
        fail("the new token still cannot read leads: " + err(leads))
    print("checked: Page '%s', token never expires, %d permissions, reads the leads of form '%s' (%d active forms)"
          % (page.get("name"), len(scopes), active[0].get("name"), len(active)))
    if DRY:
        print("dry run: nothing written"); return

    old = sh([SECRETS, "get", "AGOLFCARS_FB_PAGE_TOKEN"]).stdout.strip()
    if old and old != page_tok:
        if sh([SECRETS, "set", "AGOLFCARS_FB_PAGE_TOKEN_PREV"], input=old + "\n").returncode != 0:
            fail("could not keep the old token in the Keychain; nothing changed")
    if sh([SECRETS, "set", "AGOLFCARS_FB_PAGE_TOKEN"], input=page_tok + "\n").returncode != 0 or secret("AGOLFCARS_FB_PAGE_TOKEN") != page_tok:
        fail("could not store the new token in the Keychain; the server was not touched")
    print("Keychain updated (the old token is kept as AGOLFCARS_FB_PAGE_TOKEN_PREV)")

    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    # the token travels on stdin; the server keeps a dated copy of the old file and writes the new one whole
    remote = ("python3 -c '\n"
              "import json,sys,shutil,os\n"
              "p=os.path.expanduser(\"~/social-engine/fb.json\")\n"
              "tok=sys.stdin.read().strip()\n"
              "j=json.load(open(p))\n"
              "assert str(j.get(\"page_id\"))==sys.argv[1], \"page id on the server differs\"\n"
              "shutil.copy2(p,p+\".bak-token-\"+sys.argv[2])\n"
              "j[\"page_token\"]=tok\n"
              "t=p+\".tmp\"\n"
              "f=os.open(t,os.O_WRONLY|os.O_CREAT|os.O_TRUNC,0o600)\n"
              "os.write(f,json.dumps(j).encode()); os.close(f); os.replace(t,p)\n"
              "print(\"server fb.json updated, mode\",oct(os.stat(p).st_mode&0o777))\n"
              "' " + page_id + " " + stamp)
    r = ssh(remote, stdin=page_tok + "\n")
    if r.returncode != 0:
        fail("the server file was NOT updated (" + r.stderr.strip()[-200:] + "). The Keychain has the new token; run this again.")
    print(r.stdout.strip())
    sh(["pbcopy"], input="")
    print("clipboard emptied")


if __name__ == "__main__":
    main()
