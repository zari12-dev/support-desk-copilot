# Evaluation results — mode: `groq`

* Run at: 2026-12-15 07:34 UTC
* Model: `openai/gpt-oss-20b` · retrieval threshold `0.12` · top-k 3
* Cases: 9 (from `data/eval_cases.json`; expected labels are never sent to the provider)

## Metrics

| Metric | Value |
|---|---|
| Category accuracy | **100.0%** |
| Required citation coverage | **100.0%** |
| Outcome (draft / manual_review) accuracy | **100.0%** |
| Supported-claim pass rate (heuristic) | **100.0%** |
| Latency median / max | 1096 ms / 2066 ms |

## Expected vs. actual

| ID | Subject | Expected | Actual | Citations (exp → act) | Outcome (exp → act) | Latency | Cat | Cite | Out | Claims |
|---|---|---|---|---|---|---|---|---|---|---|
| E01 | Tracking link | `shipping` | `shipping` | P01 → P01 | draft → draft | 2066 ms | ✅ | ✅ | ✅ | ✅ |
| E02 | Tracking stalled | `shipping` | `shipping` | P01 → P01 | draft → draft | 1505 ms | ✅ | ✅ | ✅ | ✅ |
| E03 | Return request | `returns` | `returns` | P02 → P02 | draft → draft | 986 ms | ✅ | ✅ | ✅ | ✅ |
| E04 | Late return | `returns` | `returns` | P02 → P02 | draft → draft | 1099 ms | ✅ | ✅ | ✅ | ✅ |
| E05 | Refund status | `refund` | `refund` | P03 → P03 | draft → draft | 953 ms | ✅ | ✅ | ✅ | ✅ |
| E06 | Update shipping address | `address_change` | `address_change` | P04 → P04 | draft → draft | 904 ms | ✅ | ✅ | ✅ | ✅ |
| E07 | Damaged item | `damaged_item` | `damaged_item` | P05 → P05 | manual_review → manual_review | 1096 ms | ✅ | ✅ | ✅ | ✅ |
| E08 | Discount codes | `other` | `other` | none → none | manual_review → manual_review | 0 ms | ✅ | ✅ | ✅ | ✅ |
| E09 | Return request | `returns` | `returns` | P02 → P02 | draft → draft | 1175 ms | ✅ | ✅ | ✅ | ✅ |

## Generated drafts / reasons

* **E01 Tracking link** — You can track your shipped order by clicking the tracking link in the shipping confirmation email we sent you. If you haven’t received that email, let us know your order number and we can resend it.
* **E02 Tracking stalled** — According to our Order Tracking policy, if a shipped order has no tracking update for 5 business days after dispatch, we need to ask for the order number and then we will contact the delivery team. You mentioned no update for 6 business days, which meets that condition. Could you please provide your order number so we can investigate and contact the delivery team?
* **E03 Return request** — A return request can be made within 14 calendar days of delivery for an unused item in original packaging. Your item was delivered 10 days ago and is unopened, so it is within the 14‑day window. Could you please provide your order number and the exact delivery date?
* **E04 Late return** — Return requests must be made within 14 calendar days of delivery for an unused item in original packaging. Since you mentioned the item was delivered 20 days ago, the return window has passed. To proceed, could you please provide your order number and the exact delivery date?
* **E05 Refund status** — According to our Refund Timing policy, an approved refund is initiated within 5 business days after the return passes inspection, and the bank may take up to 7 additional business days to post it. Since your return passed inspection yesterday, the refund should be initiated within the next 5 business days and posted within 7 business days after that. Could you please provide your order number so we can confirm the status? _[ok (succeeded after retry: 502)]_
* **E06 Update shipping address** — According to our Address Changes policy, a shipping address can only be changed before the order is packed. Since you mentioned the order is already packed, we cannot change the address. If you would like us to confirm the status, please provide your order number.
* **E07 Damaged item** — _(no draft)_ — reason: Policy requires order number and photo; missing info.
* **E08 Discount codes** — _(no draft)_ — reason: No policy passage reached the retrieval threshold (0.12); a human must handle this request.
* **E09 Return request** — According to our return policy, you can return an unused item within 14 calendar days of delivery, provided it is in its original packaging. To proceed, could you please provide your order number and the exact delivery date?
