from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.io as pio


def build_master_table(base_dir: Path) -> pd.DataFrame:
	sales_path = base_dir / "sales_data.csv"
	stores_path = base_dir / "stores.csv"
	products_path = base_dir / "products.csv"

	sales_df = pd.read_csv(sales_path)
	stores_df = pd.read_csv(stores_path)
	products_df = pd.read_csv(products_path)

	# Keep sales as the transaction grain and append store/product attributes.
	master_df = (
		sales_df.merge(stores_df, on="store_id", how="left")
		.merge(
			products_df,
			on="product_id",
			how="left",
			suffixes=("_sales", "_catalog"),
		)
	)

	output_path = base_dir / "master_table.csv"
	master_df.to_csv(output_path, index=False)

	return master_df


class BusinessHealthAgent:
	def __init__(self, base_dir: Path) -> None:
		self.base_dir = base_dir
		self.master_path = base_dir / "master_table.csv"

	def _normalize_category(self, value: str) -> str:
		if pd.isna(value):
			return "Unknown"
		key = str(value).strip().lower()
		mapping = {
			"electronics": "Electronics",
			"electronic": "Electronics",
			"elec.": "Electronics",
			"apparel": "Apparel",
			"clothing": "Apparel",
			"home & kitchen": "Home & Kitchen",
			"home": "Home & Kitchen",
			"sports": "Sports",
			"sport": "Sports",
			"sporting goods": "Sports",
			"beauty": "Beauty",
			"cosmetics": "Beauty",
		}
		return mapping.get(key, str(value).strip().title())

	def _normalize_segment(self, value: str) -> str:
		if pd.isna(value):
			return "Unknown"
		key = str(value).strip().lower()
		mapping = {
			"loyal": "Loyal",
			"lyl": "Loyal",
			"premium": "Premium",
			"prem": "Premium",
			"standard": "Standard",
			"std": "Standard",
			"budget": "Budget",
			"bgt": "Budget",
		}
		return mapping.get(key, str(value).strip().title())

	def load_data(self) -> pd.DataFrame:
		if not self.master_path.exists():
			build_master_table(self.base_dir)
		df = pd.read_csv(self.master_path)

		df["transaction_date_clean"] = pd.to_datetime(
			df["transaction_date"], errors="coerce", format="mixed"
		)
		df["category_normalized"] = df["category_sales"].apply(self._normalize_category)
		df["segment_normalized"] = df["customer_segment"].apply(self._normalize_segment)

		for col in ["quantity", "unit_price", "total_amount", "standard_price"]:
			df[col] = pd.to_numeric(df[col], errors="coerce")

		return df

	def compute_kpis(self, df: pd.DataFrame) -> dict:
		sales_df = df[df["quantity"] > 0].copy()
		returns_df = df[df["quantity"] < 0].copy()

		gross_sales = sales_df["total_amount"].sum()
		returns_value = abs(returns_df["total_amount"].sum())
		net_sales = df["total_amount"].sum()
		orders = len(sales_df)
		return_lines = len(returns_df)
		net_units = df["quantity"].sum()
		avg_order_value = gross_sales / orders if orders else 0

		sales_df["discount_gap"] = (
			sales_df["standard_price"] - sales_df["unit_price"]
		).clip(lower=0) * sales_df["quantity"]
		discount_loss = sales_df["discount_gap"].sum()

		sales_df["premium_gain"] = (
			sales_df["unit_price"] - sales_df["standard_price"]
		).clip(lower=0) * sales_df["quantity"]
		premium_gain = sales_df["premium_gain"].sum()

		return_rate = returns_value / gross_sales if gross_sales else 0

		return {
			"gross_sales": gross_sales,
			"returns_value": returns_value,
			"net_sales": net_sales,
			"return_rate": return_rate,
			"sales_lines": orders,
			"return_lines": return_lines,
			"net_units": net_units,
			"avg_order_value": avg_order_value,
			"discount_loss_estimate": discount_loss,
			"premium_gain_estimate": premium_gain,
		}

	def category_summary(self, df: pd.DataFrame) -> pd.DataFrame:
		summary = (
			df.groupby("category_normalized", dropna=False)
			.agg(
				net_sales=("total_amount", "sum"),
				gross_sales=("total_amount", lambda s: s[s > 0].sum()),
				returns_value=("total_amount", lambda s: abs(s[s < 0].sum())),
				units=("quantity", "sum"),
				lines=("transaction_id", "count"),
			)
			.reset_index()
		)
		summary["return_rate"] = summary.apply(
			lambda x: (x["returns_value"] / x["gross_sales"]) if x["gross_sales"] else 0,
			axis=1,
		)
		return summary.sort_values("net_sales", ascending=False)

	def region_summary(self, df: pd.DataFrame) -> pd.DataFrame:
		df = df.copy()
		df["region"] = df["region"].fillna("Unknown")
		summary = (
			df.groupby("region", dropna=False)
			.agg(
				net_sales=("total_amount", "sum"),
				gross_sales=("total_amount", lambda s: s[s > 0].sum()),
				returns_value=("total_amount", lambda s: abs(s[s < 0].sum())),
				lines=("transaction_id", "count"),
			)
			.reset_index()
		)
		summary["return_rate"] = summary.apply(
			lambda x: (x["returns_value"] / x["gross_sales"]) if x["gross_sales"] else 0,
			axis=1,
		)
		return summary.sort_values("net_sales", ascending=False)

	def quality_checks(self, df: pd.DataFrame) -> dict:
		missing_store = df["store_id"].isna().sum()
		missing_txn = df["transaction_id"].isna().sum()
		duplicate_txn = (
			df["transaction_id"].dropna().duplicated(keep=False).sum()
		)

		suspicious_price = df[
			(df["quantity"] > 0)
			& (
				(df["unit_price"] <= 1)
				| (
					df["standard_price"].notna()
					& (df["unit_price"] >= (df["standard_price"] * 5))
				)
			)
		]

		bad_date = df["transaction_date_clean"].isna().sum()

		return {
			"missing_store_id": int(missing_store),
			"missing_transaction_id": int(missing_txn),
			"duplicate_transaction_id_rows": int(duplicate_txn),
			"suspicious_price_rows": int(len(suspicious_price)),
			"unparsed_dates": int(bad_date),
		}

	def detect_anomalies(self, df: pd.DataFrame) -> pd.DataFrame:
		records = []

		price_anomalies = df[
			(df["quantity"] > 0)
			& (
				(df["unit_price"] <= 1)
				| (
					df["standard_price"].notna()
					& (
						(df["unit_price"] >= (df["standard_price"] * 5))
						| (df["unit_price"] <= (df["standard_price"] * 0.2))
					)
				)
			)
		]

		for _, row in price_anomalies.iterrows():
			records.append(
				{
					"anomaly_type": "Price Outlier",
					"transaction_id": row.get("transaction_id", ""),
					"store_name": row.get("store_name", "Unknown Store"),
					"category": row.get("category_normalized", "Unknown"),
					"metric_value": row.get("unit_price", 0),
					"reference_value": row.get("standard_price", 0),
					"notes": "Unit price outside expected range versus catalog price",
				}
			)

		duplicate_ids = (
			df["transaction_id"]
			.dropna()
			.astype(str)
			.value_counts()
		)
		duplicate_ids = duplicate_ids[duplicate_ids > 1]

		for txn_id, count in duplicate_ids.items():
			records.append(
				{
					"anomaly_type": "Duplicate Transaction",
					"transaction_id": txn_id,
					"store_name": "Multiple/Unknown",
					"category": "Data Quality",
					"metric_value": int(count),
					"reference_value": 1,
					"notes": "Transaction ID appears multiple times",
				}
			)

		return_spike_df = df.copy()
		return_spike_df["month"] = return_spike_df["transaction_date_clean"].dt.to_period("M").astype(str)
		monthly_category = (
			return_spike_df.groupby(["month", "category_normalized"], dropna=False)
			.agg(
				gross_sales=("total_amount", lambda s: s[s > 0].sum()),
				returns_value=("total_amount", lambda s: abs(s[s < 0].sum())),
			)
			.reset_index()
		)
		monthly_category["return_rate"] = monthly_category.apply(
			lambda x: (x["returns_value"] / x["gross_sales"]) if x["gross_sales"] else 0,
			axis=1,
		)
		return_spikes = monthly_category[
			(monthly_category["gross_sales"] >= 500)
			& (monthly_category["return_rate"] >= 0.08)
		]

		for _, row in return_spikes.iterrows():
			records.append(
				{
					"anomaly_type": "Return Spike",
					"transaction_id": row.get("month", ""),
					"store_name": "All Stores",
					"category": row.get("category_normalized", "Unknown"),
					"metric_value": row.get("return_rate", 0),
					"reference_value": 0.08,
					"notes": "Monthly category return rate above 8% threshold",
				}
			)

		anomaly_df = pd.DataFrame(records)
		if not anomaly_df.empty:
			anomaly_df = anomaly_df.sort_values("anomaly_type")
		return anomaly_df

	def create_powerbi_schema(self) -> str:
		schema_lines = [
			"# Power BI Starter Model Mapping",
			"",
			"## Fact Table",
			"- fact_sales: master_table.csv",
			"- Grain: One row per transaction line",
			"- Keys: transaction_id, store_id, product_id, transaction_date_clean",
			"",
			"## Dimension Tables (derived from master_table.csv)",
			"- dim_store: store_id, store_name, city, state, region",
			"- dim_product: product_id, product_name_catalog, category_catalog, standard_price",
			"- dim_date: transaction_date_clean, year, quarter, month, week",
			"- dim_customer_segment: segment_normalized",
			"",
			"## Recommended Relationships",
			"- fact_sales[store_id] -> dim_store[store_id]",
			"- fact_sales[product_id] -> dim_product[product_id]",
			"- fact_sales[transaction_date_clean] -> dim_date[date]",
			"- fact_sales[segment_normalized] -> dim_customer_segment[segment_normalized]",
			"",
			"## KPI Measures (DAX suggestions)",
			"- Net Sales = SUM(fact_sales[total_amount])",
			"- Gross Sales = CALCULATE(SUM(fact_sales[total_amount]), fact_sales[quantity] > 0)",
			"- Returns Value = ABS(CALCULATE(SUM(fact_sales[total_amount]), fact_sales[quantity] < 0))",
			"- Return Rate = DIVIDE([Returns Value], [Gross Sales])",
			"- AOV = DIVIDE([Gross Sales], CALCULATE(COUNTROWS(fact_sales), fact_sales[quantity] > 0))",
			"- Discount Leakage = SUMX(fact_sales, MAX(fact_sales[standard_price] - fact_sales[unit_price], 0) * fact_sales[quantity])",
			"- Pricing Uplift = SUMX(fact_sales, MAX(fact_sales[unit_price] - fact_sales[standard_price], 0) * fact_sales[quantity])",
		]

		schema_path = self.base_dir / "powerbi_starter_model.md"
		schema_path.write_text("\n".join(schema_lines), encoding="utf-8")
		return str(schema_path)

	def create_dashboard(self, df: pd.DataFrame, kpis: dict) -> str:
		df = df.copy()
		df["region"] = df["region"].fillna("Unknown")
		df["store_name"] = df["store_name"].fillna("Unknown Store")
		df["month_period"] = df["transaction_date_clean"].dt.to_period("M")
		df["month"] = df["month_period"].astype(str)

		monthly = (
			df.groupby("month", dropna=False)
			.agg(
				net_sales=("total_amount", "sum"),
				gross_sales=("total_amount", lambda s: s[s > 0].sum()),
				returns_value=("total_amount", lambda s: abs(s[s < 0].sum())),
			)
			.reset_index()
			.sort_values("month")
		)
		monthly["mom_net_sales_growth_pct"] = monthly["net_sales"].pct_change().fillna(0)

		latest_month = monthly.iloc[-1] if not monthly.empty else None
		latest_growth = (
			float(latest_month["mom_net_sales_growth_pct"])
			if latest_month is not None
			else 0
		)

		# Provisional leadership targets; these can be replaced by budget/plan values.
		targets = {
			"net_sales_target": 230000.0,
			"return_rate_target": 0.02,
			"avg_order_value_target": 1200.0,
		}

		target_vs_actual = pd.DataFrame(
			[
				{
					"metric": "Net Sales",
					"actual": kpis["net_sales"],
					"target": targets["net_sales_target"],
					"attainment_pct": (kpis["net_sales"] / targets["net_sales_target"]) if targets["net_sales_target"] else 0,
				},
				{
					"metric": "Return Rate",
					"actual": kpis["return_rate"],
					"target": targets["return_rate_target"],
					"attainment_pct": (targets["return_rate_target"] / kpis["return_rate"]) if kpis["return_rate"] else 0,
				},
				{
					"metric": "Avg Order Value",
					"actual": kpis["avg_order_value"],
					"target": targets["avg_order_value_target"],
					"attainment_pct": (kpis["avg_order_value"] / targets["avg_order_value_target"]) if targets["avg_order_value_target"] else 0,
				},
			]
		)

		anomaly_df = self.detect_anomalies(df)

		category = self.category_summary(df)
		region = self.region_summary(df)
		store = (
			df.groupby(["region", "store_name"], dropna=False)
			.agg(
				net_sales=("total_amount", "sum"),
				transactions=("transaction_id", "count"),
			)
			.reset_index()
			.sort_values("net_sales", ascending=False)
		)
		product = (
			df.groupby(["product_id", "product_name_catalog", "category_normalized"], dropna=False)
			.agg(
				net_sales=("total_amount", "sum"),
				units=("quantity", "sum"),
			)
			.reset_index()
			.sort_values("net_sales", ascending=False)
		)

		monthly.to_csv(self.base_dir / "dashboard_monthly_trend.csv", index=False)
		store.to_csv(self.base_dir / "dashboard_store_performance.csv", index=False)
		product.to_csv(self.base_dir / "dashboard_product_performance.csv", index=False)
		target_vs_actual.to_csv(self.base_dir / "dashboard_target_vs_actual.csv", index=False)
		anomaly_df.to_csv(self.base_dir / "dashboard_anomaly_alerts.csv", index=False)

		fig_monthly = px.line(
			monthly,
			x="month",
			y=["gross_sales", "returns_value", "net_sales"],
			title="Monthly Sales Trend",
			markers=True,
		)

		fig_category = px.bar(
			category,
			x="category_normalized",
			y="net_sales",
			color="return_rate",
			title="Category Performance: Net Sales vs Return Risk",
			color_continuous_scale="Reds",
		)

		known_region = region[region["region"] != "Unknown"]
		fig_region = px.bar(
			known_region,
			x="region",
			y="net_sales",
			color="return_rate",
			title="Regional Performance",
			color_continuous_scale="Blues",
		)

		fig_store = px.bar(
			store.head(10),
			x="store_name",
			y="net_sales",
			color="region",
			title="Top 10 Stores by Net Sales",
		)

		fig_products = px.bar(
			product.head(10),
			x="product_name_catalog",
			y="net_sales",
			color="category_normalized",
			title="Top 10 Products by Net Sales",
		)

		fig_target = px.bar(
			target_vs_actual,
			x="metric",
			y=["actual", "target"],
			barmode="group",
			title="Target vs Actual Performance",
		)

		anomaly_type_counts = (
			anomaly_df["anomaly_type"].value_counts().reset_index()
			if not anomaly_df.empty
			else pd.DataFrame({"anomaly_type": ["No Anomalies"], "count": [0]})
		)
		if not anomaly_df.empty:
			anomaly_type_counts.columns = ["anomaly_type", "count"]

		fig_anomaly = px.bar(
			anomaly_type_counts,
			x="anomaly_type",
			y="count",
			title="Anomaly Alerts Overview",
			color="anomaly_type",
		)

		anomaly_preview = (
			anomaly_df.head(15).to_html(index=False)
			if not anomaly_df.empty
			else "<p>No anomalies detected based on current rules.</p>"
		)

		cards = f"""
<div class='cards'>
  <div class='card'><h3>Net Sales</h3><p>${kpis['net_sales']:,.2f}</p></div>
  <div class='card'><h3>Gross Sales</h3><p>${kpis['gross_sales']:,.2f}</p></div>
  <div class='card'><h3>Returns Value</h3><p>${kpis['returns_value']:,.2f}</p></div>
  <div class='card'><h3>Return Rate</h3><p>{kpis['return_rate']:.2%}</p></div>
  <div class='card'><h3>Avg Order Value</h3><p>${kpis['avg_order_value']:,.2f}</p></div>
  <div class='card'><h3>Net Units</h3><p>{kpis['net_units']:.0f}</p></div>
	<div class='card'><h3>MoM Net Sales Growth</h3><p>{latest_growth:.2%}</p></div>
	<div class='card'><h3>Target Attainment</h3><p>{(target_vs_actual['attainment_pct'].mean() * 100):.1f}%</p></div>
</div>
"""

		html = f"""
<html>
<head>
  <meta charset='utf-8'>
  <title>Leadership BI Dashboard</title>
  <style>
    body {{ font-family: 'Segoe UI', Tahoma, sans-serif; margin: 24px; background: #f5f7fb; color: #1f2937; }}
    h1 {{ margin-bottom: 4px; }}
    .subtitle {{ color: #4b5563; margin-bottom: 20px; }}
    .cards {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 12px; margin-bottom: 20px; }}
    .card {{ background: white; border-radius: 10px; padding: 14px; box-shadow: 0 3px 10px rgba(0,0,0,0.08); }}
    .card h3 {{ margin: 0 0 6px; font-size: 14px; color: #374151; }}
    .card p {{ margin: 0; font-size: 22px; font-weight: 700; color: #0f172a; }}
    .chart {{ background: white; border-radius: 10px; padding: 10px; margin-bottom: 14px; box-shadow: 0 3px 10px rgba(0,0,0,0.08); }}
		.table-wrap {{ background: white; border-radius: 10px; padding: 10px; margin-bottom: 14px; box-shadow: 0 3px 10px rgba(0,0,0,0.08); overflow-x: auto; }}
		table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
		th, td {{ border: 1px solid #e5e7eb; padding: 6px 8px; text-align: left; }}
		th {{ background: #f3f4f6; }}
  </style>
</head>
<body>
  <h1>Leadership BI Dashboard</h1>
  <p class='subtitle'>Auto-generated from master_table.csv for executive monitoring</p>
  {cards}
  <div class='chart'>{pio.to_html(fig_monthly, full_html=False, include_plotlyjs='cdn')}</div>
  <div class='chart'>{pio.to_html(fig_category, full_html=False, include_plotlyjs=False)}</div>
  <div class='chart'>{pio.to_html(fig_region, full_html=False, include_plotlyjs=False)}</div>
  <div class='chart'>{pio.to_html(fig_store, full_html=False, include_plotlyjs=False)}</div>
  <div class='chart'>{pio.to_html(fig_products, full_html=False, include_plotlyjs=False)}</div>
	<div class='chart'>{pio.to_html(fig_target, full_html=False, include_plotlyjs=False)}</div>
	<div class='chart'>{pio.to_html(fig_anomaly, full_html=False, include_plotlyjs=False)}</div>
	<div class='table-wrap'>
		<h3>Anomaly Alert Details (Top 15)</h3>
		{anomaly_preview}
	</div>
</body>
</html>
"""

		dashboard_path = self.base_dir / "leadership_dashboard.html"
		dashboard_path.write_text(html, encoding="utf-8")
		return str(dashboard_path)

	def generate_report(self) -> dict:
		df = self.load_data()
		kpis = self.compute_kpis(df)
		category_df = self.category_summary(df)
		region_df = self.region_summary(df)
		quality = self.quality_checks(df)
		dashboard_path = self.create_dashboard(df, kpis)
		powerbi_schema_path = self.create_powerbi_schema()

		kpi_df = pd.DataFrame(
			[{"metric": key, "value": value} for key, value in kpis.items()]
		)

		kpi_df.to_csv(self.base_dir / "kpi_summary.csv", index=False)
		category_df.to_csv(self.base_dir / "kpi_by_category.csv", index=False)
		region_df.to_csv(self.base_dir / "kpi_by_region.csv", index=False)

		known_region_df = region_df[region_df["region"] != "Unknown"]

		top_category = category_df.iloc[0]
		lowest_category = category_df.iloc[-1]
		highest_return_category = category_df.sort_values("return_rate", ascending=False).iloc[0]
		top_region = known_region_df.iloc[0] if not known_region_df.empty else region_df.iloc[0]
		lowest_region = known_region_df.iloc[-1] if not known_region_df.empty else region_df.iloc[-1]

		report_lines = [
			"# Leadership Business Health Report",
			"",
			"## Executive Summary",
			f"- Net Sales: ${kpis['net_sales']:,.2f}",
			f"- Gross Sales: ${kpis['gross_sales']:,.2f}",
			f"- Returns Value: ${kpis['returns_value']:,.2f} ({kpis['return_rate']:.2%} of gross sales)",
			f"- Average Order Value: ${kpis['avg_order_value']:,.2f}",
			f"- Estimated Discount Leakage: ${kpis['discount_loss_estimate']:,.2f}",
			f"- Estimated Premium Uplift: ${kpis['premium_gain_estimate']:,.2f}",
			"",
			"## What Is Working",
			f"- Top category by net sales: {top_category['category_normalized']} (${top_category['net_sales']:,.2f}).",
			f"- Top region by net sales: {top_region['region']} (${top_region['net_sales']:,.2f}).",
			f"- Strong unit throughput with {kpis['net_units']:.0f} net units sold.",
			"",
			"## Areas of Improvement",
			f"- Lowest category contribution: {lowest_category['category_normalized']} (${lowest_category['net_sales']:,.2f}).",
			f"- Highest return rate category: {highest_return_category['category_normalized']} ({highest_return_category['return_rate']:.2%}).",
			f"- Lowest region contribution: {lowest_region['region']} (${lowest_region['net_sales']:,.2f}).",
			f"- Data quality gaps: missing store_id={quality['missing_store_id']}, missing transaction_id={quality['missing_transaction_id']}, duplicate transaction rows={quality['duplicate_transaction_id_rows']}, suspicious price rows={quality['suspicious_price_rows']}, unparsed dates={quality['unparsed_dates']}.",
			"",
			"## Recommendations to Reduce Losses",
			"- Tighten pricing guardrails with approval workflows for extreme discounts and floor-price enforcement at POS.",
			"- Launch category-level return reduction programs (quality checks, better product guidance, and return-reason tracking).",
			"- Improve master data governance: enforce mandatory transaction_id/store_id and standardize category and segment values.",
			"- Run weekly exception reporting for suspicious prices and duplicate transaction IDs.",
			"- Focus commercial push in weaker regions/categories with bundles and targeted promos tied to margin thresholds.",
		]

		report_path = self.base_dir / "leadership_report.md"
		report_path.write_text("\n".join(report_lines), encoding="utf-8")

		return {
			"kpis": kpis,
			"quality": quality,
			"report_path": str(report_path),
			"dashboard_path": dashboard_path,
			"powerbi_schema_path": powerbi_schema_path,
		}


if __name__ == "__main__":
	current_dir = Path(__file__).resolve().parent
	master = build_master_table(current_dir)
	print(f"Master table created: {current_dir / 'master_table.csv'}")
	print(f"Rows: {len(master)} | Columns: {len(master.columns)}")

	agent = BusinessHealthAgent(current_dir)
	results = agent.generate_report()
	print("Leadership analytics artifacts created:")
	print(f"- {current_dir / 'kpi_summary.csv'}")
	print(f"- {current_dir / 'kpi_by_category.csv'}")
	print(f"- {current_dir / 'kpi_by_region.csv'}")
	print(f"- {results['report_path']}")
	print(f"- {results['dashboard_path']}")
	print(f"- {current_dir / 'dashboard_monthly_trend.csv'}")
	print(f"- {current_dir / 'dashboard_store_performance.csv'}")
	print(f"- {current_dir / 'dashboard_product_performance.csv'}")
	print(f"- {current_dir / 'dashboard_target_vs_actual.csv'}")
	print(f"- {current_dir / 'dashboard_anomaly_alerts.csv'}")
	print(f"- {results['powerbi_schema_path']}")
