# Leadership Business Health Report

## Executive Summary
- Net Sales: $226,035.22
- Gross Sales: $231,657.52
- Returns Value: $5,622.30 (2.43% of gross sales)
- Average Order Value: $1,316.24
- Estimated Discount Leakage: $3,167.10
- Estimated Premium Uplift: $22,834.82

## What Is Working
- Top category by net sales: Electronics ($146,569.27).
- Top region by net sales: West ($79,107.85).
- Strong unit throughput with 733 net units sold.

## Areas of Improvement
- Lowest category contribution: Sports ($13,755.67).
- Highest return rate category: Home & Kitchen (9.71%).
- Lowest region contribution: Southeast ($26,268.32).
- Data quality gaps: missing store_id=5, missing transaction_id=8, duplicate transaction rows=24, suspicious price rows=4, unparsed dates=0.

## Recommendations to Reduce Losses
- Tighten pricing guardrails with approval workflows for extreme discounts and floor-price enforcement at POS.
- Launch category-level return reduction programs (quality checks, better product guidance, and return-reason tracking).
- Improve master data governance: enforce mandatory transaction_id/store_id and standardize category and segment values.
- Run weekly exception reporting for suspicious prices and duplicate transaction IDs.
- Focus commercial push in weaker regions/categories with bundles and targeted promos tied to margin thresholds.