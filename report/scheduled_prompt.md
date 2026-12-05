Make today's "모닝 브리프" card news (US + Korea markets, in Korean) and email it. Be token-efficient: follow the steps exactly, do not read files or images that the steps don't ask for, and keep tool calls to a minimum.

1. Get the current KST date and weekday (월~금) with the current-time tool. Then run in one Bash call:
   `git clone -q --depth 1 https://github.com/carasong00-spec/morning-brief /home/claude/mb 2>/dev/null || git -C /home/claude/mb pull -q; cd /home/claude/mb && pip install -q weasyprint pandas pypdfium2 --break-system-packages 2>/dev/null; python scripts/digest.py`
   The digest is the only market data you need. Do NOT open docs/data/latest.json or any chart image. If the digest's 생성 date is not today, wait 10 minutes, pull and run digest again once; if still old, mention it in data_notes. If a market is stale, say so in data_notes.

2. News: run exactly 3 web searches, each including the session date: (a) why US stocks moved on the US session date, (b) why KOSPI moved on the Korean session date, (c) today's key economic calendar (KST times, consensus). Work from the search snippets; fetch at most 1 page only if a key reason is missing. All numbers must come from the digest, never from news.

3. Write /home/claude/mb/commentary.json (do not read the sample file; use this shape). Keep every string short:
{"date_kst":"YYYY-MM-DD","weekday":"월","data_notes":[],
"headline":"≤45자 핵심 한 줄",
"key_points":["🇺🇸 …","🇰🇷 …","⚠️ 리스크·수급·환율 …","👀 오늘 볼 것 …"],
"take":{"us":{"main":"…","sub":"→ …"},"us_why":{"main":"…"},"rotation":{"main":"…","sub":"→ …"},"bigtech":{"main":"…","sub":"→ …"},"kr":{"main":"…","sub":"→ …"},"kr_why":{"main":"A → B → C"},"today":{"main":"…"},"weekly":{"main":"…","sub":"→ …"}},
"why_moved":["…","…","…"],"kr_why":["…","…","…"],
"calendar":[{"time":"22:30","country":"미국","event":"…","consensus":"…","previous":"…"}],
"scenario":{"title":"…","a_title":"🔥 예상보다 강하면 (…)","a":"…","b_title":"❄️ 예상보다 약하면 (…)","b":"…"},
"morning_comment":"[M/D(요일) Morning]\n■ 美: …\n■ 國: …\n■ 금리·FX: …\n■ 오늘: …\n마무리 인사",
"keywords":[{"term":"…","desc":"1~2문장"},{"term":"…","desc":"…"}],
"sources":[{"title":"…","url":"…"}],
"dashboard_url":"https://carasong00-spec.github.io/morning-brief/"}
Rules: key_points ≤45자 each; take.main ≤45자, take.sub ≤50자 starting "→ "; why_moved/kr_why 3 bullets ≤35자 each; calendar ≤4 rows, most important first, "–" if unknown; `rotation` must match the digest's 사분면 labels (계속강함/최근반등/계속약함/최근주춤); include `weekly` only on Monday (last week's 5d moves + this week's key events). Flows: say "다음 금융 기준". No "[예시]".

4. Run `cd /home/claude/mb && python scripts/build_cards.py --commentary commentary.json`. If it prints LAYOUT_PROBLEMS, shorten the text on the listed card(s) and run again (open only that card's PNG if you really need to see it). Repeat until LAYOUT_OK. Do not open the other cards.

5. Run `cat out/email_cards.html; cat out/attachments.json; sha256sum out/cards/card_*.png` in one call. Send ONE email with the Gmail send_message tool:
   - to: carasong00@gmail.com only
   - subject: `[모닝 브리프] YYYY-MM-DD(요일) 미국·국내 시장`
   - htmlBody: the exact content of out/email_cards.html
   - body: headline + the 4 key points
   - attachments: every entry of attachments.json in that exact order (the HTML uses cid:att0, att1, … by position), each {"content":"sha256:<hex>:<absolute path>","filename":<filename>,"mimeType":"image/png","inline":true}
   If it fails with a sha256 mismatch, recompute once and retry. If it still fails, send the headline, key points and morning comment with SendUserMessage and say why. Do not verify the sent message, create artifacts, or commit anything.
