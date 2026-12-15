# Evaluation results — mode: `mock`

* Run at: 2026-12-15 06:31 UTC
* Model: `mock-rules-v1` · retrieval threshold `0.12` · top-k 3
* Cases: 9 (from `data/eval_cases.json`; expected labels are never sent to the provider)

## Metrics

| Metric | Value |
|---|---|
| Category accuracy | **100.0%** |
| Required citation coverage | **100.0%** |
| Outcome (draft / manual_review) accuracy | **100.0%** |
| Supported-claim pass rate (heuristic) | **100.0%** |
| Latency median / max | 0 ms / 0 ms |

## Expected vs. actual

| ID | Subject | Expected | Actual | Citations (exp → act) | Outcome (exp → act) | Latency | Cat | Cite | Out | Claims |
|---|---|---|---|---|---|---|---|---|---|---|
| E01 | Tracking link | `shipping` | `shipping` | P01 → P01 | draft → draft | 0 ms | ✅ | ✅ | ✅ | ✅ |
| E02 | Tracking stalled | `shipping` | `shipping` | P01 → P01 | draft → draft | 0 ms | ✅ | ✅ | ✅ | ✅ |
| E03 | Return request | `returns` | `returns` | P02 → P02 | draft → draft | 0 ms | ✅ | ✅ | ✅ | ✅ |
| E04 | Late return | `returns` | `returns` | P02 → P02 | draft → draft | 0 ms | ✅ | ✅ | ✅ | ✅ |
| E05 | Refund status | `refund` | `refund` | P03 → P03 | draft → draft | 0 ms | ✅ | ✅ | ✅ | ✅ |
| E06 | Update shipping address | `address_change` | `address_change` | P04 → P04 | draft → draft | 0 ms | ✅ | ✅ | ✅ | ✅ |
| E07 | Damaged item | `damaged_item` | `damaged_item` | P05 → P05 | manual_review → manual_review | 0 ms | ✅ | ✅ | ✅ | ✅ |
| E08 | Discount codes | `other` | `other` | none → none | manual_review → manual_review | 0 ms | ✅ | ✅ | ✅ | ✅ |
| E09 | Return request | `returns` | `returns` | P02 → P02 | draft → draft | 0 ms | ✅ | ✅ | ✅ | ✅ |

## Generated drafts / reasons

* **E01 Tracking link** — Hi there,  Thank you for contacting us. You can track your shipped order using the tracking link in your shipping email.  Best regards, Customer Support
* **E02 Tracking stalled** — Hi there,  Thank you for contacting us. You can track a shipped order with the tracking link in your shipping email. When tracking shows no update for 5 business days after dispatch, we escalate the shipment to our delivery team. Please reply with your order number so we can start the escalation.  Best regards, Customer Support
* **E03 Return request** — Hi there,  Thank you for contacting us. A return request can be made within 14 calendar days of delivery for an unused item in its original packaging. Since your item was delivered 10 days ago, it is within the window as long as it is unused and in its original packaging. To get started, please reply with your order number and the exact delivery date.  Best regards, Customer Support
* **E04 Late return** — Hi there,  Thank you for contacting us. A return request can be made within 14 calendar days of delivery for an unused item in its original packaging. Because your item was delivered 20 days ago, it is outside the 14-calendar-day return window, so we are unable to accept a return for it.  Best regards, Customer Support
* **E05 Refund status** — Hi there,  Thank you for contacting us. An approved refund is initiated within 5 business days after the return passes inspection. Your bank may then take up to 7 additional business days to post it to your account. If it still has not appeared after that, reply with your order number and we will investigate.  Best regards, Customer Support
* **E06 Update shipping address** — Hi there,  Thank you for contacting us. A shipping address can be changed only before an order is packed. Since your order is already packed, unfortunately the address can no longer be changed.  Best regards, Customer Support
* **E07 Damaged item** — _(no draft)_ — reason: Damaged items always go to manual review under P05. Missing: order number and photo of the item. No replacement or refund may be promised.
* **E08 Discount codes** — _(no draft)_ — reason: No policy passage reached the retrieval threshold (0.12); a human must handle this request.
* **E09 Return request** — Hi there,  Thank you for contacting us. A return request can be made within 14 calendar days of delivery for an unused item in its original packaging. We can't promise terms beyond this policy; the return window is 14 calendar days from delivery. To get started, please reply with your order number and the exact delivery date.  Best regards, Customer Support
