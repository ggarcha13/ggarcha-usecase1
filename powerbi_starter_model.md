# Power BI Starter Model Mapping

## Fact Table
- fact_sales: master_table.csv
- Grain: One row per transaction line
- Keys: transaction_id, store_id, product_id, transaction_date_clean

## Dimension Tables (derived from master_table.csv)
- dim_store: store_id, store_name, city, state, region
- dim_product: product_id, product_name_catalog, category_catalog, standard_price
- dim_date: transaction_date_clean, year, quarter, month, week
- dim_customer_segment: segment_normalized

## Recommended Relationships
- fact_sales[store_id] -> dim_store[store_id]
- fact_sales[product_id] -> dim_product[product_id]
- fact_sales[transaction_date_clean] -> dim_date[date]
- fact_sales[segment_normalized] -> dim_customer_segment[segment_normalized]

## KPI Measures (DAX suggestions)
- Net Sales = SUM(fact_sales[total_amount])
- Gross Sales = CALCULATE(SUM(fact_sales[total_amount]), fact_sales[quantity] > 0)
- Returns Value = ABS(CALCULATE(SUM(fact_sales[total_amount]), fact_sales[quantity] < 0))
- Return Rate = DIVIDE([Returns Value], [Gross Sales])
- AOV = DIVIDE([Gross Sales], CALCULATE(COUNTROWS(fact_sales), fact_sales[quantity] > 0))
- Discount Leakage = SUMX(fact_sales, MAX(fact_sales[standard_price] - fact_sales[unit_price], 0) * fact_sales[quantity])
- Pricing Uplift = SUMX(fact_sales, MAX(fact_sales[unit_price] - fact_sales[standard_price], 0) * fact_sales[quantity])