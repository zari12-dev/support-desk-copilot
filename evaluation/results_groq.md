# Evaluation results — mode: `groq`

* Run at: 2026-12-15 07:16 UTC
* Model: `openai/gpt-oss-20b` · retrieval threshold `0.12` · top-k 3
* Cases: 9 (from `data/eval_cases.json`; expected labels are never sent to the provider)

## Metrics

| Metric | Value |
|---|---|
| Category accuracy | **100.0%** |
| Required citation coverage | **100.0%** |
| Outcome (draft / manual_review) accuracy | **100.0%** |
| Supported-claim pass rate (heuristic) | **100.0%** |
| Latency median / max | 866 ms / 2301 ms |

## Expected vs. actual

| ID | Subject | Expected | Actual | Citations (exp → act) | Outcome (exp → act) | Latency | Cat | Cite | Out | Claims |
|---|---|---|---|---|---|---|---|---|---|---|
| E01 | Tracking link | `shipping` | `shipping` | P01 → P01 | draft → draft | 2301 ms | ✅ | ✅ | ✅ | ✅ |
| E02 | Tracking stalled | `shipping` | `shipping` | P01 → P01 | draft → draft | 803 ms | ✅ | ✅ | ✅ | ✅ |
| E03 | Return request | `returns` | `returns` | P02 → P02 | draft → draft | 768 ms | ✅ | ✅ | ✅ | ✅ |
| E04 | Late return | `returns` | `returns` | P02 → P02 | draft → draft | 1193 ms | ✅ | ✅ | ✅ | ✅ |
| E05 | Refund status | `refund` | `refund` | P03 → P03 | draft → draft | 866 ms | ✅ | ✅ | ✅ | ✅ |
| E06 | Update shipping address | `address_change` | `address_change` | P04 → P04 | draft → draft | 892 ms | ✅ | ✅ | ✅ | ✅ |
| E07 | Damaged item | `damaged_item` | `damaged_item` | P05 → P05 | manual_review → manual_review | 805 ms | ✅ | ✅ | ✅ | ✅ |
| E08 | Discount codes | `other` | `other` | none → none | manual_review → manual_review | 0 ms | ✅ | ✅ | ✅ | ✅ |
| E09 | Return request | `returns` | `returns` | P02 → P02 | draft → draft | 1206 ms | ✅ | ✅ | ✅ | ✅ |

## Generated drafts / reasons

* **E01 Tracking link** — You can track your order using the tracking link included in the shipping confirmation email. If you haven’t seen any updates after 5 business days, please let us know your order number so we can investigate further.
* **E02 Tracking stalled** — Thank you for reaching out. I see that your order hasn't had a tracking update for more than 5 business days. Could you please provide your order number so we can check the status and, if needed, forward the issue to our delivery team? Thank you for your patience.
* **E03 Return request** — Thank you for reaching out. To process your return, could you please provide your order number and the exact delivery date? Once we have that information, we can confirm your eligibility and guide you through the return steps.
* **E04 Late return** — I’m sorry, but returns must be requested within 14 calendar days of delivery. Since your item was delivered 20 days ago, we can’t accept a return. Could you please provide your order number and the delivery date so we can review your case?
* **E05 Refund status** — Thank you for reaching out. Since your return passed inspection yesterday, the refund will be initiated within 5 business days. It may take up to 7 additional business days for the amount to appear in your bank account. Could you please provide your order number so we can confirm the status?
* **E06 Update shipping address** — Thank you for reaching out. To check if your order is still in a stage where the address can be updated, could you please provide your order number? If the order has already been packed, we won't be able to change the shipping address.
* **E07 Damaged item** — _(no draft)_ — reason: Missing order number and photo of the damaged item.
* **E08 Discount codes** — _(no draft)_ — reason: No policy passage reached the retrieval threshold (0.12); a human must handle this request.
* **E09 Return request** — Thank you for reaching out. We can accept a return for an unused item in its original packaging within 14 calendar days of delivery. Could you please provide your order number and the delivery date so we can proceed?
