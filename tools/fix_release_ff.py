# -*- coding: utf-8 -*-
"""Fix form-feed (\x0c) characters in GitHub release bodies -> backslash-f."""
import json, os, urllib.request

TOKEN = os.popen("printf 'protocol=https\\nhost=github.com\\n\\n' | git credential fill").read()
TOKEN = [l.split('=', 1)[1] for l in TOKEN.splitlines() if l.startswith('password=')][0]
FF = chr(12)
BS_F = chr(92) + 'f'

for rel_id in (363382463, 363681651):
    url = "https://api.github.com/repos/Anothery/sword-of-convallaria-rus/releases/%d" % rel_id
    req = urllib.request.Request(url, headers={
        "Authorization": "token " + TOKEN, "Accept": "application/vnd.github+json"})
    d = json.load(urllib.request.urlopen(req))
    body = d["body"]
    if FF not in body:
        print(d["tag_name"], ": clean")
        continue
    fixed = body.replace(FF, BS_F)
    req2 = urllib.request.Request(url, data=json.dumps({"body": fixed}).encode(),
                                  method="PATCH", headers={
        "Authorization": "token " + TOKEN, "Accept": "application/vnd.github+json"})
    r = json.load(urllib.request.urlopen(req2))
    print(d["tag_name"], ": FF left:", r["body"].count(FF))
    for line in r["body"].splitlines():
        if "unity3d" in line:
            print("   ", line)
