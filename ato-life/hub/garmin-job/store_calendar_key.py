"""Store the Google service account key for the calendar line in Windows Credential Manager.

  python store_calendar_key.py <service-account-key.json> --calendar <calendar id>

Saves the generic credential "ato-hub-gcal" (user name = service account email,
comment = calendar id, secret = private key). Nothing is printed except the account
email. Delete the downloaded .json file afterwards: the job doesn't need it.
Add --check to test that the key can sign in and see the calendar.
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gcal      # noqa: E402
import wincred   # noqa: E402


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("keyfile", nargs="?", help="the service account .json key you downloaded from Google Cloud")
    p.add_argument("--calendar", help="calendar id, e.g. ...@group.calendar.google.com")
    p.add_argument("--check", action="store_true", help="only test the stored key against the calendar")
    a = p.parse_args()

    if not a.check:
        if not a.keyfile or not a.calendar:
            p.error("give the .json key file and --calendar")
        with open(a.keyfile, encoding="utf-8") as f:
            k = json.load(f)
        if k.get("type") != "service_account" or not k.get("client_email") or not k.get("private_key"):
            sys.exit("that file isn't a Google service account key")
        if not a.calendar.endswith("calendar.google.com") and "@" not in a.calendar:
            sys.exit("that doesn't look like a calendar id")
        wincred.write(gcal.CRED_TARGET, k["client_email"], k["private_key"].encode("utf-8"), a.calendar.strip())
        print(f'stored "{gcal.CRED_TARGET}" for {k["client_email"]}')
        print("now delete the downloaded .json key file")

    email, cal_id, pem = gcal.load_key()
    from datetime import date
    cal = gcal.Calendar(cal_id, gcal.access_token(email, pem))
    n = len(cal.ours(date.today(), date.today()))
    print(f"check ok: signed in and can read the calendar ({n} hub event(s) today)")


if __name__ == "__main__":
    main()
