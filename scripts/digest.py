#!/usr/bin/env python3
"""latest.json에서 해설 작성에 필요한 숫자만 짧게 출력 (예약 작업이 큰 JSON 전체를 읽지 않도록)."""
import json
from pathlib import Path

L = json.loads((Path(__file__).resolve().parents[1] / "docs" / "data" / "latest.json").read_text())
by = {r["ticker"]: r for r in L["rows"]}
K = L.get("kr", {})
for r in K.get("rows", []):
    by.setdefault(r["ticker"], r)


def p(v, u="%", d=2):
    return "na" if v is None else f"{v:+.{d}f}{u}"


def line(t, label=None):
    r = by.get(t)
    if not r or r.get("error"):
        return f"{label or t}: 확인불가"
    if r["kind"] == "yield":
        return f"{label or r['name']} {r['last']:.3f}% 1d{p(r.get('chg_1d_bp'), 'bp', 1)} 5d{p(r.get('chg_5d_bp'), 'bp', 0)} 20d{p(r.get('chg_20d_bp'), 'bp', 0)}"
    return f"{label or r['name']} {r['last']:,.2f} 1d{p(r.get('chg_1d'))} 5d{p(r.get('chg_5d'))} 20d{p(r.get('chg_20d'))}"


print(f"[META] 생성 {L['generated_at_kst']} | 미국장 {L['us_session_date']} (stale={L['us_data_stale_or_holiday']}) | 국내장 {K.get('session_date')} (stale={K.get('stale_or_holiday')})")
fails = L.get("failed_tickers", []) + K.get("failed_tickers", [])
if fails or K.get("notes"):
    print(f"[META] 실패 {fails} 메모 {K.get('notes')}")
print("[US]")
for t in ["^GSPC", "^IXIC", "^DJI", "^RUT", "^SOX", "^VIX", "^TNX", "DX-Y.NYB", "CL=F", "GC=F", "BTC-USD"]:
    print(" " + line(t))
tnx = by.get("^TNX", {})
print(f" 10Y 52주고점 {tnx.get('high_52w')} | DXY 52주고점대비 {p(by.get('DX-Y.NYB', {}).get('from_52w_high'))}")


def quad(r):
    a, b = r["chg_20d"] >= 0, r["chg_5d"] >= 0
    return {(True, True): "계속강함", (False, True): "최근반등", (False, False): "계속약함", (True, False): "최근주춤"}[(a, b)]


secs = [r for r in L["rows"] if r["group"] == "섹터" and r.get("chg_5d") is not None]
print("[US 섹터] 이름 1d/5d/20d 사분면")
for r in sorted(secs, key=lambda r: r["chg_1d"], reverse=True):
    print(f" {r['name']} {p(r['chg_1d'])}/{p(r['chg_5d'])}/{p(r['chg_20d'])} {quad(r)}")
print("[빅테크] 1d/20d/52주고점대비")
for t in ["NVDA", "MSFT", "META", "AAPL", "AMZN", "GOOGL", "TSLA"]:
    r = by.get(t)
    if r and not r.get("error"):
        print(f" {r['name']} {p(r['chg_1d'])}/{p(r['chg_20d'])}/{p(r['from_52w_high'])}")
s = L.get("summary", {})
hy = L.get("fred", {}).get("BAMLH0A0HYM2", {})
print(f"[스타일] 동일-시총 20d {p(s.get('equal_minus_cap_20d'), '%p')} | 성장-가치 20d {p(s.get('growth_minus_value_20d'), '%p')} | HY스프레드 {hy.get('value')} ({hy.get('date')})")
print("[KR]")
for t in ["^KS11", "^KQ11", "005930.KS", "000660.KS", "KRW=X", "KTB3Y", "KTB10Y"]:
    print(" " + line(t))
for m in ("KOSPI", "KOSDAQ"):
    f = K.get("flows", {}).get(m)
    if f:
        print(f" 수급 {m}(억원,{f['date']}) 전일 {f['latest']} 5일 {f.get('sum_5d')} 외국인연속 {f.get('foreign_streak')}")
ks = sorted([r for r in K.get("rows", []) if r["group"] == "국내 업종" and r.get("chg_1d") is not None], key=lambda r: r["chg_1d"])
if ks:
    print(" 업종ETF 1d 하위: " + ", ".join(f"{r['name']}{p(r['chg_1d'], '%', 1)}" for r in ks[:3])
          + " | 상위: " + ", ".join(f"{r['name']}{p(r['chg_1d'], '%', 1)}" for r in ks[::-1][:3]))
