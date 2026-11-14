"""Download every hand your team has played in the AI Poker Bots tournament.

    python fetch_hands.py

Your data token is on the AI Poker Bots page, under "Your table's data", once you're
logged in. Enter it at the prompt, use IMPERIAL_POKER_DATA_TOKEN, or pass --token.

Saves one JSON file per round in hands/, reusing existing downloads when possible. Each hand
has every action at your table, the board, every seat's chip result ("results"), your
own cards, and opponents' cards only when they reached showdown.

Event format (in "events"):
    ["post", seat, amount]                 blind posted
    ["act", seat, action, amount]          fold / check / call (chips added) / raise (raise-to total)
    ["board", street, cards]               flop / turn / river, all board cards so far
    ["refund", seat, amount]               uncalled bet returned
    ["win", seat, amount, hand_name]       chips won (hand_name is null if everyone else folded)
"""
import argparse
from getpass import getpass
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
import urllib.error
import urllib.parse
import urllib.request


def get(site, path, token):
    req = urllib.request.Request(site.rstrip("/") + path, headers={"Authorization": "Bearer " + token})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads(e.read()).get("error")
        except Exception:
            msg = None
        raise SystemExit("%s: %s" % (e.code, msg or e.reason))


def save_round(path, data):
    """Keep an existing replay intact if a write is interrupted."""
    temporary = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as handle:
            temporary = Path(handle.name)
            json.dump(data, handle)
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--token", help="your team's data token from the AI Poker Bots page")
    ap.add_argument("--site", default="https://imperialaihack.com")
    ap.add_argument("--out", type=Path, default=Path("hands"))
    a = ap.parse_args()
    token = (a.token or os.getenv("IMPERIAL_POKER_DATA_TOKEN") or getpass("Team data token: ")).strip()
    if not token:
        ap.error("the team data token is empty")
    res = get(a.site, "/api/poker/results", token)
    rounds = res.get("rounds", [])
    a.out.mkdir(parents=True, exist_ok=True)
    new = updated = 0
    for rd in rounds:
        ref = rd["ref"]
        dest = a.out / (ref.replace("/", "_") + ".json")
        existing = dest.is_file()
        if existing:
            data = json.loads(dest.read_text(encoding="utf-8-sig"))
            if data.get("ref") != ref or not isinstance(data.get("hands"), list):
                raise SystemExit(f"Unexpected replay contents in {dest}")
            if data.get("round") == rd:
                continue
        else:
            data = get(a.site, "/api/poker/hands?" + urllib.parse.urlencode({"ref": ref}), token)
            if data.get("ref") != ref or not isinstance(data.get("hands"), list):
                raise SystemExit(f"Unexpected replay returned for {ref}")
        data["round"] = rd
        save_round(dest, data)
        if existing:
            updated += 1
        else:
            new += 1
        print("updated" if existing else "saved", dest, "(%d hands, %+d chips)" % (len(data["hands"]), rd["chips"]))
    print(f"{new} new rounds, {updated} metadata updates, {len(rounds)} total in {a.out}")


if __name__ == "__main__":
    main()
