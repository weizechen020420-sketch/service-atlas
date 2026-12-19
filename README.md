# Service Atlas

[**Open the incident dashboard**](https://weizechen020420-sketch.github.io/service-atlas/) · [Request counters](windows.csv) · [Replay engine](atlas.py) · [Computed windows](replay.json)

A model endpoint meets its global target while one region misses 408 requests in fifteen minutes. A fallback restores the on-time rate there, but the share of valid replies drops below the quality target. Which decision should the next shift take?

Service Atlas reconstructs 120 views of one synthetic incident. It compares reliability, answer quality and estimated spend for the same original requests. This is an AI-assisted personal project built with Python, JavaScript and synthetic counters. No production traffic, API keys, provider bills or live paging services are involved.

## A two-minute incident review

1. Open **APAC → Primary only** at **09:40 UTC**. The preceding 15 minutes contain 5,876 requests. Of those, 398 fail and 10 arrive late. Only 58 misses are allowed. The team is 350 over budget.
2. Switch to **Global**. Other regions bring the total to 73,414 requests. The combined on-time rate is 99.037%, just above target. Weighting by request volume hides the regional problem.
3. Return to **APAC**. Compare the routes in the table. Select **Checked fallback** to see what the extra check costs. Move the slider to **09:45** to see the short window recover while the longer window still has too many misses.
4. Click **Export handoff** to save the selected window, scope, policy, target status, raw counts, spend assumptions and next steps as Markdown.

| APAC · 09:25–09:40 UTC | On time | Valid among on-time replies | Misses | Estimated USD | Both targets met |
| --- | ---: | ---: | ---: | ---: | --- |
| Primary only | 93.057% | 99.927% | 408 | 23.5040 | No |
| Fallback | 99.404% | 99.127% | 35 | 24.0612 | No |
| Checked fallback | 98.570% | 99.879% | 84 | 24.2850 | No |

**Decision for this example.** Escalate the regional incident. Hold an automatic routing change. Inspect failed primary calls and review invalid rescue replies. The checker blocks 49 timely rescues, including five that were actually valid. Check the next complete window and report the remaining trade-off.

## Reproduce the numbers

Use Python 3.9+ with its standard library. Run from the repository root.

```sh
python3 -B -m unittest discover
python3 -B atlas.py --check
python3 -B atlas.py --fixture > generated.csv
python3 -B atlas.py --csv generated.csv --out local.json
```

The checker rebuilds every saved window. Exit 0 means byte equality, 1 means a snapshot difference and 2 indicates an input or file error. The check concerns reproduction. The alert state lives inside the report. Without output options the CLI prints the replay JSON. `--out` refuses to overwrite an existing file.

Open [index.html](index.html) locally and choose `local.json` under **Open a different replay offline**. Hosted pages fetch the bundled JSON automatically. Local files stay in your browser. The file picker validates shape and basic consistency, and expects trusted output from the CLI.

For an optional UI check, use Node.js 18+ without extra packages.

```sh
node dashboard_test.js
```

The script exercises the inline dashboard code with minimal DOM substitutes. It checks all 120 selections and their handoff data, plus invalid inputs. It does not test browser layout or the operating system download dialog.

## Definitions and assumptions

- Each window includes the three five-minute slots immediately before its end. Windows overlap. Use a single window for a cost estimate. Adding adjacent windows double-counts requests.
- An on-time reply completes within two seconds. A slow reply and a failed request each count as one miss. Primary failures may trigger one rescue call. Slow primary successes never do.
- The 99% target allows `floor(requests / 100)` misses per window. The burn rate is the observed miss fraction divided by 0.01. A page requires a 15-minute rate above 1× **and** a five-minute rate above 2×. Equality does not page. The budget resets for each rolling window. This short teaching example makes no monthly availability claim.
- The second target is 99.5% validity among on-time replies. Validity uses fixed reference labels. A window with no timely reply fails this check. Quality breaches request review even when the two-window page is quiet.
- Costs use integer microdollars. Assumed rates per 1,000 calls are $4.00 primary, $1.40 rescue and $0.60 verification. Every attempt costs money. Only original requests count toward the availability denominator. Checked fallback verifies every on-time rescue. Only accepted results inside the original deadline count as on time.
- The alternative routes use synthetic shadow outcomes. The model assumes those completions are possible within the original deadline. It ignores contention, correlated retry amplification, token length and discounts. Validate these assumptions before making a real routing decision.

## Replace the input

Supply a UTF-8 CSV with exactly the [sample header](windows.csv), one hour of contiguous five-minute slots, and one row per region per slot. Start times are UTC. Row order is arbitrary. Missing rows, duplicates, impossible counts and unknown regions fail validation. Counts must be integers between 0 and 99,999,999 with no leading zeros.

| Column | Meaning |
| --- | --- |
| `start_utc`, `region` | Five-minute boundary such as `2026-06-08T09:25Z` and one of `APAC`, `EMEA`, `AMER` |
| `requests` | Original requests, at least one per region and slot |
| `slow`, `failed` | Disjoint counts of late primary successes and primary failures |
| `valid` | Valid primary replies delivered on time |
| `recovered`, `recovered_valid` | Timely rescues among failures, and their valid subset |
| `accepted`, `accepted_valid` | Timely rescues that pass verification within deadline, and their valid subset |

The validator checks both accepted positives and accepted errors against the corresponding rescue counts. A checker cannot admit more wrong answers than the rescue path produced. Global views sum counts before computing ratios.

## 中文导读

打开演示，先看 09:40 的亚太地区和全球。全球正常时，亚太可能已经出现故障。切换备用模型后，准时回复变多，但有效率降低。再加校验，错误变少，也会挡掉正确回答。三个方案在这个时间窗都没能同时达标。所有数据和价格均为模拟，右上角可以导出英文交接单。
