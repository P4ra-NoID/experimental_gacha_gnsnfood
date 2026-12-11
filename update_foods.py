#!/usr/bin/env python3
"""HoYoWiki から「美味しそうな〜」料理を集めて foods.json を作る。

手打ちしていた name / image / flavor / link を、wiki のデータから
自動で組み立てるためのスクリプト。標準ライブラリだけで動く。

使い方:
    python3 update_foods.py

同じフォルダに foods.json ができる。件数が極端に少ないときは
（wiki 側の仕様変更などで壊れた可能性があるため）上書きせずに止まる。
"""

import html
import json
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

# テイワット物産（食べ物や素材が入っている分類）
MENU_ID = "9"
# 美味しい品質の料理だけを排出する、という今のガチャの仕様
NAME_PREFIX = "美味しそうな"
# これより少なかったら異常とみなして foods.json を上書きしない
MIN_EXPECTED = 50

LIST_URLS = [
    "https://sg-wiki-api.hoyolab.com/hoyowiki/genshin/wapi/get_entry_page_list",
    "https://sg-wiki-api-static.hoyolab.com/hoyowiki/genshin/wapi/get_entry_page_list",
]
ENTRY_URL = (
    "https://sg-wiki-api-static.hoyolab.com/hoyowiki/genshin/wapi/entry_page"
    "?entry_page_id={entry_id}&lang=ja-jp"
)

HEADERS = {
    "Content-Type": "application/json",
    "Accept": "application/json",
    "x-rpc-language": "ja-jp",
    "x-rpc-wiki_app": "genshin",
    "Origin": "https://wiki.hoyolab.com",
    "Referer": "https://wiki.hoyolab.com/",
    "User-Agent": (
        "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/126.0 Mobile Safari/537.36"
    ),
}


def request_json(url, payload=None, retries=3):
    """JSON を取得する。payload があれば POST、なければ GET。"""
    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
    last_error = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, data=data, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
            last_error = e
            if attempt < retries - 1:
                time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"取得に失敗しました: {url} ({last_error})")


def fetch_entry_list_page(page_num, page_size=100):
    """分類内の項目を1ページ分取る。filters の書き方は候補を順に試す。"""
    payload_variants = [
        {"filters": [], "menu_id": MENU_ID,
         "page_num": page_num, "page_size": page_size, "use_es": True},
        {"filters": {}, "menu_id": MENU_ID,
         "page_num": page_num, "page_size": page_size, "use_es": True},
        {"menu_id": MENU_ID,
         "page_num": page_num, "page_size": page_size, "use_es": True},
    ]
    errors = []
    for url in LIST_URLS:
        for payload in payload_variants:
            try:
                result = request_json(url, payload, retries=1)
            except RuntimeError as e:
                errors.append(str(e))
                continue
            if result.get("retcode") == 0 and result.get("data"):
                return result["data"]
            errors.append(f"{url}: retcode={result.get('retcode')} "
                          f"message={result.get('message')}")
    raise RuntimeError("項目一覧を取得できませんでした:\n" + "\n".join(errors))


def fetch_all_entries():
    entries = []
    page_num = 1
    while page_num <= 100:  # 念のための上限
        data = fetch_entry_list_page(page_num)
        page_entries = data.get("list") or []
        total = int(data.get("total") or 0)
        entries.extend(page_entries)
        print(f"一覧 {page_num}ページ目: {len(page_entries)}件"
              f"（合計 {len(entries)} / {total}）")
        if not page_entries or (total and len(entries) >= total):
            break
        page_num += 1
        time.sleep(0.2)
    return entries


def strip_html(text):
    text = re.sub(r"<br\s*/?>", "\n", text or "", flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", "", text)
    text = html.unescape(text)
    return re.sub(r"[ \t]+", " ", text).strip()


def fetch_food(entry_id):
    result = request_json(ENTRY_URL.format(entry_id=entry_id))
    if result.get("retcode") != 0:
        raise RuntimeError(f"entry {entry_id}: {result.get('message')}")
    page = (result.get("data") or {}).get("page") or {}
    name = (page.get("name") or "").strip()
    image = (page.get("icon_url") or "").strip()
    flavor = strip_html(page.get("desc") or "")
    if not name.startswith(NAME_PREFIX) or not image or not flavor:
        return None
    return {
        "name": name,
        "image": image,
        "flavor": flavor,
        "link": f"https://wiki.hoyolab.com/pc/genshin/entry/{entry_id}?lang=ja-jp",
    }


def main():
    entries = fetch_all_entries()
    targets = {}
    for entry in entries:
        name = (entry.get("name") or "").strip()
        entry_id = str(entry.get("entry_page_id") or "").strip()
        if entry_id and name.startswith(NAME_PREFIX):
            targets[entry_id] = name
    print(f"「{NAME_PREFIX}〜」の候補: {len(targets)}件")

    foods = []
    for i, entry_id in enumerate(sorted(targets, key=int), start=1):
        try:
            food = fetch_food(entry_id)
        except RuntimeError as e:
            print(f"  スキップ {entry_id} {targets[entry_id]}: {e}",
                  file=sys.stderr)
            continue
        if food:
            foods.append(food)
        if i % 50 == 0:
            print(f"  詳細取得 {i} / {len(targets)}")
        time.sleep(0.15)  # wiki に優しく

    print(f"取得できた料理: {len(foods)}件")
    if len(foods) < MIN_EXPECTED:
        print(f"{MIN_EXPECTED}件未満のため、foods.json は上書きしません。",
              file=sys.stderr)
        return 1

    out_path = Path(__file__).resolve().parent / "foods.json"
    out_path.write_text(
        json.dumps(foods, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"書き出しました: {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
