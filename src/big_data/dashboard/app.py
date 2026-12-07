import streamlit as st
import pandas as pd
import plotly.express as px

from control_center_data import (
    get_layer_inventory,
    get_incremental_summary,
    get_pipeline_runs,
)

from data_loader import (
    load_gold,
    load_upi_curated,
    load_upi_transactions,
    get_dataset_inventory,
)

st.set_page_config(
    page_title="FINTECH 360 | BIG DATA",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown("""
<style>
.stApp { background-color: #0B1220; color: #F8FAFC; }
[data-testid="stSidebar"] { background-color: #111C2E; }
[data-testid="stMetric"] {
    background: #111C2E;
    border: 1px solid #26364D;
    padding: 16px;
    border-radius: 12px;
}
[data-testid="stMetricLabel"] { color: #AAB8CC; }
[data-testid="stMetricValue"] { color: #F8FAFC; }
h1, h2, h3 { color: #F8FAFC; }
.dashboard-subtitle { color: #AAB8CC; font-size: 14px; }
</style>
""", unsafe_allow_html=True)


@st.cache_data(ttl=300, show_spinner="Loading FINTECH 360 datasets...")
def load_dashboard_data():
    return {
        "upi_transactions": load_upi_transactions(),
        "upi_daily": load_upi_curated("upi_daily_summary"),
        "upi_apps": load_upi_curated("upi_payment_app_summary"),
        "upi_bank": load_upi_curated("upi_bank_summary"),
        "upi_failures": load_upi_curated("upi_failure_analysis"),
        "mf_investors": load_gold("mutual_funds", "investor_summary"),
        "mf_schemes": load_gold("mutual_funds", "scheme_performance"),
        "mf_categories": load_gold("mutual_funds", "category_analytics"),
        "mf_daily": load_gold("mutual_funds", "daily_analytics"),
        "mf_failures": load_gold("mutual_funds", "failure_analytics"),
        "gold_customers": load_gold("digital_gold", "customer_summary"),
        "gold_daily": load_gold("digital_gold", "daily_analytics"),
        "gold_prices": load_gold("digital_gold", "price_analytics"),
        "gold_status": load_gold("digital_gold", "status_analytics"),
        "gold_wallets": load_gold("digital_gold", "wallet_summary"),
        "loan_customers": load_gold("cash_loans", "customer_loan_summary"),
        "loan_funnel": load_gold("cash_loans", "application_funnel"),
        "loan_disbursements": load_gold("cash_loans", "disbursement_analytics"),
        "loan_repayments": load_gold("cash_loans", "repayment_analytics"),
        "loan_delinquency": load_gold("cash_loans", "delinquency_analytics"),
        "loan_products": load_gold("cash_loans", "product_performance"),
    }


def crore(value):
    return f"₹{value / 10_000_000:,.2f} Cr"


def prepare_date(df, column):
    result = df.copy()
    result[column] = pd.to_datetime(result[column], errors="coerce")
    return result.dropna(subset=[column]).sort_values(column)


data = load_dashboard_data()

with st.sidebar:
    st.markdown("## FINTECH 360°")
    st.markdown("**BIG DATA INTELLIGENCE**")
    st.markdown("---")

    page = st.radio(
        "NAVIGATION",
        [
            "Executive Overview",
            "UPI Intelligence",
            "Mutual Fund Intelligence",
            "Digital Gold Intelligence",
            "Cash Loan Intelligence",
            "Data Engineering Control Center",
        ],
    )

    st.markdown("---")
    if st.button("Refresh dashboard data", width="stretch"):
        load_dashboard_data.clear()
        st.rerun()

    st.caption("Source: FINTECH 360 BIG DATA Parquet layers")
    st.caption("Analytics: Pandas + PyArrow + Plotly")

st.title("FINTECH 360°")
st.markdown(
    '<p class="dashboard-subtitle">'
    'Unified Financial Data Engineering, Analytics & Business Intelligence Platform'
    '</p>',
    unsafe_allow_html=True,
)

st.divider()

if page == "Executive Overview":
    st.subheader("Executive Overview")
    st.caption("Consolidated business performance across four financial domains")

    upi = data["upi_daily"]
    mf = data["mf_investors"]
    gold = data["gold_customers"]
    loans = data["loan_funnel"]
    loan_customers = data["loan_customers"]

    upi_total = upi["total_transactions"].sum()
    upi_success = upi["successful_transactions"].sum()
    upi_failed = upi["failed_transactions"].sum()
    upi_value = upi["total_transaction_value"].sum()
    upi_pending = upi_total - upi_success - upi_failed
    upi_rate = (upi_success / upi_total * 100) if upi_total else 0

    mf_investment = mf["total_invested"].sum()
    gold_investment = gold["total_invested"].sum()
    gold_bought = gold["total_gold_bought_grams"].sum()

    loan_applications = loans["application_count"].sum()
    loan_requested = loans["total_requested_amount"].sum()
    loan_approved = loans["total_approved_amount"].sum()
    loan_disbursed = loan_customers["total_disbursed_amount"].sum()

    st.markdown("#### UPI Payments")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Transactions", f"{upi_total:,.0f}")
    c2.metric("Transaction Value", crore(upi_value))
    c3.metric("Success Rate", f"{upi_rate:.2f}%")
    c4.metric("Failed Transactions", f"{upi_failed:,.0f}")

    st.markdown("#### Mutual Funds")
    c1, c2 = st.columns(2)
    c1.metric("Investors", f"{len(mf):,}")
    c2.metric("Total Investment", crore(mf_investment))

    st.markdown("#### Digital Gold")
    c1, c2, c3 = st.columns(3)
    c1.metric("Customers", f"{len(gold):,}")
    c2.metric("Total Investment", crore(gold_investment))
    c3.metric("Gold Purchased", f"{gold_bought:,.2f} g")

    st.markdown("#### Cash Loans")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Applications", f"{loan_applications:,.0f}")
    c2.metric("Requested", crore(loan_requested))
    c3.metric("Approved", crore(loan_approved))
    c4.metric("Disbursed", crore(loan_disbursed))

    st.caption(
        f"UPI status breakdown: {upi_success:,.0f} successful · "
        f"{upi_failed:,.0f} failed · {upi_pending:,.0f} other/pending"
    )

    st.divider()
    st.subheader("Business Trends")

    left, right = st.columns(2)

    with left:
        daily_upi = prepare_date(upi, "transaction_date")
        fig = px.line(
            daily_upi,
            x="transaction_date",
            y="total_transaction_value",
            title="UPI Daily Transaction Value",
            labels={
                "transaction_date": "Date",
                "total_transaction_value": "Transaction Value (₹)",
            },
        )
        fig.update_layout(template="plotly_dark", paper_bgcolor="#0B1220",
                          plot_bgcolor="#111C2E")
        st.plotly_chart(fig, width="stretch")

    with right:
        categories = data["mf_categories"].sort_values(
            "total_investment_amount", ascending=False
        )
        fig = px.bar(
            categories,
            x="fund_category",
            y="total_investment_amount",
            title="Mutual Fund Investment by Category",
            labels={
                "fund_category": "Fund Category",
                "total_investment_amount": "Investment (₹)",
            },
        )
        fig.update_layout(template="plotly_dark", paper_bgcolor="#0B1220",
                          plot_bgcolor="#111C2E")
        st.plotly_chart(fig, width="stretch")

    left, right = st.columns(2)

    with left:
        daily_gold = prepare_date(data["gold_daily"], "transaction_date")
        fig = px.area(
            daily_gold,
            x="transaction_date",
            y="total_amount",
            title="Digital Gold Daily Transaction Value",
            labels={
                "transaction_date": "Date",
                "total_amount": "Transaction Value (₹)",
            },
        )
        fig.update_layout(template="plotly_dark", paper_bgcolor="#0B1220",
                          plot_bgcolor="#111C2E")
        st.plotly_chart(fig, width="stretch")

    with right:
        funnel = loans.groupby("application_status", as_index=False)[
            "application_count"
        ].sum()
        fig = px.bar(
            funnel,
            x="application_status",
            y="application_count",
            title="Cash Loan Application Status",
            labels={
                "application_status": "Application Status",
                "application_count": "Applications",
            },
        )
        fig.update_layout(template="plotly_dark", paper_bgcolor="#0B1220",
                          plot_bgcolor="#111C2E")
        st.plotly_chart(fig, width="stretch")

    st.caption(
        "Financial figures are derived from curated and Gold-layer datasets. "
        "They represent the available dataset period, not live market totals."
    )

elif page == "UPI Intelligence":
    st.subheader("UPI Payments Intelligence")
    st.caption("Transaction performance, payment channels, banking and failure analysis")

    transactions = data["upi_transactions"]
    daily = data["upi_daily"].copy()
    apps = data["upi_apps"].copy()
    banks = data["upi_bank"].copy()
    failures = data["upi_failures"].copy()

    total = len(transactions)
    successful = int((transactions["status"] == "SUCCESS").sum())
    failed = int((transactions["status"] == "FAILED").sum())
    pending = int((transactions["status"] == "PENDING").sum())
    total_value = transactions["amount"].sum()
    success_rate = successful / total * 100 if total else 0
    failure_rate = failed / total * 100 if total else 0
    average_value = total_value / total if total else 0

    st.markdown("#### Transaction Performance")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Total Transactions", f"{total:,.0f}")
    c2.metric("Transaction Value", crore(total_value))
    c3.metric("Success Rate", f"{success_rate:.2f}%")
    c4.metric("Average Transaction", f"₹{average_value:,.2f}")

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Successful", f"{successful:,.0f}")
    c2.metric("Failed", f"{failed:,.0f}")
    c3.metric("Pending", f"{pending:,.0f}")
    c4.metric("Failure Rate", f"{failure_rate:.2f}%")

    st.caption(
        "Source transaction period: "
        f"{transactions['transaction_date'].min()} to "
        f"{transactions['transaction_date'].max()}"
    )

    st.divider()
    st.markdown("#### Transaction Trends and Status")

    left, right = st.columns(2)

    with left:
        daily = prepare_date(daily, "transaction_date")
        fig = px.line(
            daily,
            x="transaction_date",
            y=["successful_transactions", "failed_transactions",
               "pending_transactions"],
            title="Daily Transaction Status Trend",
            labels={"value": "Transactions", "transaction_date": "Date",
                    "variable": "Status"},
        )
        fig.update_layout(
            template="plotly_dark",
            paper_bgcolor="#0B1220",
            plot_bgcolor="#111C2E",
        )
        st.plotly_chart(fig, width="stretch")

    with right:
        status_data = pd.DataFrame({
            "Status": ["SUCCESS", "FAILED", "PENDING"],
            "Transactions": [successful, failed, pending],
        })
        fig = px.pie(
            status_data,
            names="Status",
            values="Transactions",
            hole=0.55,
            title="Transaction Status Distribution",
        )
        fig.update_layout(
            template="plotly_dark",
            paper_bgcolor="#0B1220",
            plot_bgcolor="#111C2E",
        )
        st.plotly_chart(fig, width="stretch")

    st.divider()
    st.markdown("#### Payment App and Bank Performance")

    left, right = st.columns(2)

    with left:
        fig = px.bar(
            apps.sort_values("total_transactions", ascending=False),
            x="payment_app",
            y="total_transactions",
            color="failure_rate_percentage",
            title="Payment App Transaction Volume",
            labels={"payment_app": "Payment App",
                    "total_transactions": "Transactions",
                    "failure_rate_percentage": "Failure Rate (%)"},
        )
        fig.update_layout(
            template="plotly_dark",
            paper_bgcolor="#0B1220",
            plot_bgcolor="#111C2E",
        )
        st.plotly_chart(fig, width="stretch")

    with right:
        fig = px.bar(
            banks.sort_values("total_transactions", ascending=False),
            x="payer_bank",
            y="total_transactions",
            color="failure_rate_percentage",
            title="Bank-wise Transaction Volume",
            labels={"payer_bank": "Payer Bank",
                    "total_transactions": "Transactions",
                    "failure_rate_percentage": "Failure Rate (%)"},
        )
        fig.update_layout(
            template="plotly_dark",
            paper_bgcolor="#0B1220",
            plot_bgcolor="#111C2E",
        )
        st.plotly_chart(fig, width="stretch")

    st.divider()
    st.markdown("#### Failure Analysis")

    failure_summary = failures.groupby(
        "failure_reason", as_index=False
    )["failed_transactions"].sum().sort_values(
        "failed_transactions", ascending=False
    )

    fig = px.bar(
        failure_summary,
        x="failure_reason",
        y="failed_transactions",
        title="Failed Transactions by Reason",
        labels={"failure_reason": "Failure Reason",
                "failed_transactions": "Failed Transactions"},
    )
    fig.update_layout(
        template="plotly_dark",
        paper_bgcolor="#0B1220",
        plot_bgcolor="#111C2E",
        xaxis_tickangle=-30,
    )
    st.plotly_chart(fig, width="stretch")

    st.divider()
    st.markdown("#### Transaction Behaviour")

    left, right = st.columns(2)

    with left:
        hourly = transactions.groupby(
            "transaction_hour", as_index=False
        ).size().rename(columns={"size": "transaction_count"})
        hourly = hourly.sort_values("transaction_hour")
        fig = px.bar(
            hourly,
            x="transaction_hour",
            y="transaction_count",
            title="Hourly Transaction Distribution",
            labels={"transaction_hour": "Hour of Day",
                    "transaction_count": "Transactions"},
        )
        fig.update_layout(
            template="plotly_dark",
            paper_bgcolor="#0B1220",
            plot_bgcolor="#111C2E",
            xaxis=dict(tickmode="linear", dtick=1),
        )
        st.plotly_chart(fig, width="stretch")

    with right:
        transaction_types = transactions.groupby(
            "transaction_type", as_index=False
        ).size().rename(columns={"size": "transaction_count"})
        fig = px.pie(
            transaction_types,
            names="transaction_type",
            values="transaction_count",
            hole=0.55,
            title="P2P vs P2M Transactions",
        )
        fig.update_layout(
            template="plotly_dark",
            paper_bgcolor="#0B1220",
            plot_bgcolor="#111C2E",
        )
        st.plotly_chart(fig, width="stretch")

    st.divider()
    st.markdown("#### Detailed Payment App Metrics")
    st.dataframe(
        apps.sort_values("total_transactions", ascending=False),
        width="stretch",
        hide_index=True,
    )

    st.markdown("#### Detailed Bank Metrics")
    st.dataframe(
        banks.sort_values("total_transactions", ascending=False),
        width="stretch",
        hide_index=True,
    )

    st.caption(
        "Analytics are derived from the available 10,000-record UPI "
        "transaction dataset and its curated summaries. "
        "They are not live payment-network metrics."
    )

elif page == "Mutual Fund Intelligence":
    st.subheader("Mutual Fund Intelligence")
    st.caption(
        "Investor behaviour, scheme performance, fund categories "
        "and transaction analysis"
    )

    investors = data["mf_investors"].copy()
    schemes = data["mf_schemes"].copy()
    categories = data["mf_categories"].copy()
    daily = data["mf_daily"].copy()
    failures = data["mf_failures"].copy()

    total_investors = len(investors)
    total_investment = investors["total_invested"].sum()
    total_units = investors["total_units"].sum()
    successful_transactions = investors["successful_transactions"].sum()
    scheme_count = len(schemes)

    daily["transaction_date"] = pd.to_datetime(
        daily["transaction_date"], errors="coerce"
    )
    daily = daily.dropna(subset=["transaction_date"])

    status_summary = daily.groupby(
        "transaction_status", as_index=False
    ).agg(
        transaction_count=("transaction_count", "sum"),
        transaction_amount=("transaction_amount", "sum"),
    )

    total_daily_transactions = daily["transaction_count"].sum()
    failed_transactions = failures["failed_transactions"].sum()
    failed_amount = failures["failed_transaction_amount"].sum()

    retail_count = int((investors["investor_segment"] == "RETAIL").sum())
    hni_count = int((investors["investor_segment"] == "HNI").sum())

    st.markdown("#### Investor and Investment Overview")

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Total Investors", f"{total_investors:,}")
    c2.metric("Total Investment", crore(total_investment))
    c3.metric("Successful Transactions", f"{successful_transactions:,.0f}")
    c4.metric("Active Schemes", f"{scheme_count:,}")

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Total Units", f"{total_units:,.2f}")
    c2.metric("Retail Investors", f"{retail_count:,}")
    c3.metric("HNI Investors", f"{hni_count:,}")
    c4.metric("Failed Transactions", f"{failed_transactions:,.0f}")

    st.caption(
        f"Daily analytics period: {daily['transaction_date'].min().date()} "
        f"to {daily['transaction_date'].max().date()} | "
        f"Daily transaction records: {total_daily_transactions:,.0f}"
    )

    st.divider()
    st.markdown("#### Fund Category Analysis")

    left, right = st.columns(2)

    with left:
        category_chart = categories.sort_values(
            "total_investment_amount", ascending=False
        )
        fig = px.bar(
            category_chart,
            x="fund_category",
            y="total_investment_amount",
            color="fund_category",
            title="Investment by Fund Category",
            labels={
                "fund_category": "Fund Category",
                "total_investment_amount": "Investment (₹)",
            },
        )
        fig.update_layout(
            template="plotly_dark",
            paper_bgcolor="#0B1220",
            plot_bgcolor="#111C2E",
            showlegend=False,
        )
        st.plotly_chart(fig, width="stretch")

    with right:
        segment_data = investors.groupby(
            "investor_segment", as_index=False
        ).size().rename(columns={"size": "investor_count"})
        fig = px.pie(
            segment_data,
            names="investor_segment",
            values="investor_count",
            hole=0.55,
            title="Investor Segment Distribution",
        )
        fig.update_layout(
            template="plotly_dark",
            paper_bgcolor="#0B1220",
            plot_bgcolor="#111C2E",
        )
        st.plotly_chart(fig, width="stretch")

    st.divider()
    st.markdown("#### Scheme Performance")

    left, right = st.columns(2)

    with left:
        top_schemes = schemes.nlargest(
            10, "total_investment_amount"
        ).sort_values("total_investment_amount")
        fig = px.bar(
            top_schemes,
            x="total_investment_amount",
            y="scheme_name",
            orientation="h",
            color="fund_category",
            title="Top 10 Schemes by Investment",
            labels={
                "total_investment_amount": "Investment (₹)",
                "scheme_name": "Scheme",
                "fund_category": "Category",
            },
        )
        fig.update_layout(
            template="plotly_dark",
            paper_bgcolor="#0B1220",
            plot_bgcolor="#111C2E",
        )
        st.plotly_chart(fig, width="stretch")

    with right:
        risk_data = schemes.groupby(
            "risk_level", as_index=False
        ).agg(
            scheme_count=("scheme_id", "count"),
            total_investment=("total_investment_amount", "sum"),
        )
        fig = px.bar(
            risk_data,
            x="risk_level",
            y="scheme_count",
            color="risk_level",
            title="Scheme Distribution by Risk Level",
            labels={
                "risk_level": "Risk Level",
                "scheme_count": "Number of Schemes",
            },
        )
        fig.update_layout(
            template="plotly_dark",
            paper_bgcolor="#0B1220",
            plot_bgcolor="#111C2E",
            showlegend=False,
        )
        st.plotly_chart(fig, width="stretch")

    st.divider()
    st.markdown("#### Daily Transaction Trends")

    daily_trend = daily.groupby(
        ["transaction_date", "transaction_status"], as_index=False
    ).agg(
        transaction_count=("transaction_count", "sum"),
        transaction_amount=("transaction_amount", "sum"),
    )

    left, right = st.columns(2)

    with left:
        fig = px.line(
            daily_trend,
            x="transaction_date",
            y="transaction_count",
            color="transaction_status",
            title="Daily Transaction Count by Status",
            labels={
                "transaction_date": "Date",
                "transaction_count": "Transactions",
                "transaction_status": "Status",
            },
        )
        fig.update_layout(
            template="plotly_dark",
            paper_bgcolor="#0B1220",
            plot_bgcolor="#111C2E",
        )
        st.plotly_chart(fig, width="stretch")

    with right:
        amount_trend = daily.groupby(
            "transaction_date", as_index=False
        )["transaction_amount"].sum()
        fig = px.area(
            amount_trend,
            x="transaction_date",
            y="transaction_amount",
            title="Daily Transaction Amount",
            labels={
                "transaction_date": "Date",
                "transaction_amount": "Transaction Amount (₹)",
            },
        )
        fig.update_layout(
            template="plotly_dark",
            paper_bgcolor="#0B1220",
            plot_bgcolor="#111C2E",
        )
        st.plotly_chart(fig, width="stretch")

    st.divider()
    st.markdown("#### Transaction Failure Analysis")

    left, right = st.columns(2)

    with left:
        fig = px.bar(
            failures.sort_values(
                "failed_transactions", ascending=False
            ),
            x="failure_reason",
            y="failed_transactions",
            title="Failed Transactions by Reason",
            labels={
                "failure_reason": "Failure Reason",
                "failed_transactions": "Failed Transactions",
            },
        )
        fig.update_layout(
            template="plotly_dark",
            paper_bgcolor="#0B1220",
            plot_bgcolor="#111C2E",
            xaxis_tickangle=-25,
        )
        st.plotly_chart(fig, width="stretch")

    with right:
        fig = px.pie(
            status_summary,
            names="transaction_status",
            values="transaction_count",
            hole=0.55,
            title="Transaction Status Distribution",
        )
        fig.update_layout(
            template="plotly_dark",
            paper_bgcolor="#0B1220",
            plot_bgcolor="#111C2E",
        )
        st.plotly_chart(fig, width="stretch")

    st.metric("Failed Transaction Amount", crore(failed_amount))

    st.divider()
    st.markdown("#### Detailed Scheme Performance")

    scheme_columns = [
        "scheme_name", "fund_house", "fund_category", "risk_level",
        "successful_transactions", "total_investment_amount",
        "total_units", "unique_investors", "expense_ratio", "benchmark",
    ]
    st.dataframe(
        schemes[scheme_columns].sort_values(
            "total_investment_amount", ascending=False
        ),
        width="stretch",
        hide_index=True,
    )

    st.markdown("#### Fund Category Summary")
    st.dataframe(
        categories.sort_values(
            "total_investment_amount", ascending=False
        ),
        width="stretch",
        hide_index=True,
    )

    st.markdown("#### Investor Segment Summary")
    investor_segments = investors.groupby(
        "investor_segment", as_index=False
    ).agg(
        investor_count=("investor_id", "count"),
        total_invested=("total_invested", "sum"),
        total_units=("total_units", "sum"),
        successful_transactions=("successful_transactions", "sum"),
    )
    st.dataframe(
        investor_segments,
        width="stretch",
        hide_index=True,
    )

    st.caption(
        "Metrics are derived from FINTECH 360 Mutual Fund Gold-layer "
        "datasets. Investment totals represent investor-level invested "
        "amounts; daily transaction amounts are shown separately."
    )

elif page == "Digital Gold Intelligence":
    st.subheader("Digital Gold Intelligence")
    st.caption(
        "Customer investments, gold holdings, wallet balances, "
        "transaction activity and gold-price intelligence"
    )

    customers = data["gold_customers"].copy()
    daily = data["gold_daily"].copy()
    prices = data["gold_prices"].copy()
    statuses = data["gold_status"].copy()
    wallets = data["gold_wallets"].copy()

    total_customers = customers["customer_id"].nunique()
    total_investment = customers["total_invested"].sum()
    total_bought = customers["total_gold_bought_grams"].sum()
    total_sold = customers["total_gold_sold_grams"].sum()
    successful_transactions = customers["successful_transactions"].sum()
    total_wallet_balance = wallets["latest_recorded_balance_grams"].sum()

    st.markdown("#### Customer and Investment Overview")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Total Customers", f"{total_customers:,.0f}")
    c2.metric("Total Investment", crore(total_investment))
    c3.metric("Gold Purchased", f"{total_bought:,.2f} g")
    c4.metric("Gold Sold", f"{total_sold:,.2f} g")

    c1, c2, c3 = st.columns(3)
    c1.metric("Successful Transactions", f"{successful_transactions:,.0f}")
    c2.metric("Wallet Gold Balance", f"{total_wallet_balance:,.2f} g")
    c3.metric("Average Customer Investment", crore(
        total_investment / total_customers if total_customers else 0
    ))

    st.divider()
    st.markdown("#### Gold Price Intelligence")

    price_data = prepare_date(prices, "price_date")
    left, right = st.columns(2)

    with left:
        fig = px.line(
            price_data,
            x="price_date",
            y=["average_gold_price", "average_buy_price", "average_sell_price"],
            title="Gold Price Movement",
            labels={
                "price_date": "Date",
                "value": "Price (₹)",
                "variable": "Price Type",
            },
        )
        fig.update_layout(
            template="plotly_dark",
            paper_bgcolor="#0B1220",
            plot_bgcolor="#111C2E",
        )
        st.plotly_chart(fig, width="stretch")

    with right:
        price_range = pd.DataFrame({
            "Metric": ["Minimum Price", "Maximum Price", "Average Price"],
            "Price (₹)": [
                prices["minimum_gold_price"].min(),
                prices["maximum_gold_price"].max(),
                prices["average_gold_price"].mean(),
            ],
        })
        fig = px.bar(
            price_range,
            x="Metric",
            y="Price (₹)",
            title="Gold Price Statistics",
            text_auto=".2f",
        )
        fig.update_layout(
            template="plotly_dark",
            paper_bgcolor="#0B1220",
            plot_bgcolor="#111C2E",
        )
        st.plotly_chart(fig, width="stretch")

    st.divider()
    st.markdown("#### Transaction Behaviour")

    left, right = st.columns(2)

    with left:
        daily_trends = daily.copy()
        daily_trends["transaction_date"] = pd.to_datetime(
            daily_trends["transaction_date"], errors="coerce"
        )
        daily_trends = daily_trends.dropna(subset=["transaction_date"])
        daily_trends = daily_trends.groupby(
            ["transaction_date", "transaction_type"], as_index=False
        ).agg(transaction_count=("transaction_count", "sum"))

        fig = px.line(
            daily_trends,
            x="transaction_date",
            y="transaction_count",
            color="transaction_type",
            title="Daily Transactions by Type",
            labels={
                "transaction_date": "Date",
                "transaction_count": "Transactions",
                "transaction_type": "Transaction Type",
            },
        )
        fig.update_layout(
            template="plotly_dark",
            paper_bgcolor="#0B1220",
            plot_bgcolor="#111C2E",
        )
        st.plotly_chart(fig, width="stretch")

    with right:
        status_chart = statuses.groupby(
            "transaction_status", as_index=False
        ).agg(transaction_count=("transaction_count", "sum"))

        fig = px.pie(
            status_chart,
            names="transaction_status",
            values="transaction_count",
            hole=0.55,
            title="Transaction Status Distribution",
        )
        fig.update_layout(
            template="plotly_dark",
            paper_bgcolor="#0B1220",
        )
        st.plotly_chart(fig, width="stretch")

    st.markdown("#### Daily Gold Transaction Value")
    daily_value = daily.copy()
    daily_value["transaction_date"] = pd.to_datetime(
        daily_value["transaction_date"], errors="coerce"
    )
    daily_value = daily_value.dropna(subset=["transaction_date"])
    daily_value = daily_value.groupby(
        "transaction_date", as_index=False
    ).agg(
        transaction_amount=("total_amount", "sum"),
        gold_grams=("total_gold_grams", "sum"),
    )

    left, right = st.columns(2)
    with left:
        fig = px.area(
            daily_value,
            x="transaction_date",
            y="transaction_amount",
            title="Daily Transaction Value",
            labels={
                "transaction_date": "Date",
                "transaction_amount": "Amount (₹)",
            },
        )
        fig.update_layout(
            template="plotly_dark",
            paper_bgcolor="#0B1220",
            plot_bgcolor="#111C2E",
        )
        st.plotly_chart(fig, width="stretch")

    with right:
        fig = px.line(
            daily_value,
            x="transaction_date",
            y="gold_grams",
            title="Daily Gold Volume",
            labels={
                "transaction_date": "Date",
                "gold_grams": "Gold Volume (grams)",
            },
        )
        fig.update_layout(
            template="plotly_dark",
            paper_bgcolor="#0B1220",
            plot_bgcolor="#111C2E",
        )
        st.plotly_chart(fig, width="stretch")

    st.divider()
    st.markdown("#### Customer Segment Analysis")

    segment_data = customers.groupby(
        "customer_segment", as_index=False
    ).agg(
        customer_count=("customer_id", "nunique"),
        total_investment=("total_invested", "sum"),
        gold_purchased=("total_gold_bought_grams", "sum"),
        gold_sold=("total_gold_sold_grams", "sum"),
    )

    left, right = st.columns(2)
    with left:
        fig = px.bar(
            segment_data,
            x="customer_segment",
            y="total_investment",
            title="Investment by Customer Segment",
            labels={
                "customer_segment": "Customer Segment",
                "total_investment": "Investment (₹)",
            },
        )
        fig.update_layout(
            template="plotly_dark",
            paper_bgcolor="#0B1220",
            plot_bgcolor="#111C2E",
        )
        st.plotly_chart(fig, width="stretch")

    with right:
        fig = px.pie(
            segment_data,
            names="customer_segment",
            values="customer_count",
            hole=0.55,
            title="Customer Segment Distribution",
        )
        fig.update_layout(
            template="plotly_dark",
            paper_bgcolor="#0B1220",
        )
        st.plotly_chart(fig, width="stretch")

    st.divider()
    st.markdown("#### Detailed Customer Investment")

    customer_columns = [
        "customer_id",
        "customer_name",
        "city",
        "customer_segment",
        "successful_transactions",
        "total_invested",
        "total_gold_bought_grams",
        "total_gold_sold_grams",
    ]
    st.dataframe(
        customers[customer_columns].sort_values(
            "total_invested", ascending=False
        ),
        width="stretch",
        hide_index=True,
    )

    st.markdown("#### Wallet Balance Summary")
    wallet_columns = [
        "customer_id",
        "customer_name",
        "city",
        "customer_segment",
        "latest_recorded_balance_grams",
        "ledger_entries",
        "total_credited_grams",
        "total_debited_grams",
    ]
    st.dataframe(
        wallets[wallet_columns].sort_values(
            "latest_recorded_balance_grams", ascending=False
        ),
        width="stretch",
        hide_index=True,
    )

    st.caption(
        "Metrics are derived from FINTECH 360 Digital Gold Gold-layer "
        "datasets. Customer investment, transaction value and wallet "
        "balance are separate measures. Gold prices represent the "
        "available historical dataset, not live market prices."
    )

elif page == "Cash Loan Intelligence":
    st.subheader("Cash Loan Intelligence")
    st.caption(
        "Loan applications, approvals, disbursements, repayments "
        "and portfolio risk analytics"
    )

    applications = data["loan_funnel"].copy()
    customers = data["loan_customers"].copy()
    disbursements = data["loan_disbursements"].copy()
    repayments = data["loan_repayments"].copy()
    products = data["loan_products"].copy()
    delinquency = data["loan_delinquency"].copy()

    total_applications = applications["application_count"].sum()
    total_requested = applications["total_requested_amount"].sum()
    total_approved = applications["total_approved_amount"].sum()
    approved_applications = customers["approved_applications"].sum()
    total_disbursed = customers["total_disbursed_amount"].sum()
    successful_disbursements = customers["successful_disbursements"].sum()

    approval_rate = (
        approved_applications / total_applications * 100
        if total_applications else 0
    )
    disbursement_rate = (
        successful_disbursements / approved_applications * 100
        if approved_applications else 0
    )

    st.markdown("#### Loan Portfolio Overview")

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Applications", f"{total_applications:,.0f}")
    c2.metric("Requested Amount", crore(total_requested))
    c3.metric("Approved Amount", crore(total_approved))
    c4.metric("Disbursed Amount", crore(total_disbursed))

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Customers", f"{customers['customer_id'].nunique():,}")
    c2.metric("Approved Applications", f"{approved_applications:,.0f}")
    c3.metric("Approval Rate", f"{approval_rate:.2f}%")
    c4.metric("Successful Disbursements", f"{successful_disbursements:,.0f}")

    st.caption(
        f"Disbursement conversion against approved applications: "
        f"{disbursement_rate:.2f}%"
    )

    st.divider()
    st.markdown("#### Application Funnel")

    status_summary = applications.groupby(
        "application_status", as_index=False
    ).agg(
        application_count=("application_count", "sum"),
        requested_amount=("total_requested_amount", "sum"),
        approved_amount=("total_approved_amount", "sum"),
    )

    left, right = st.columns(2)

    with left:
        fig = px.funnel(
            status_summary.sort_values(
                "application_count", ascending=False
            ),
            x="application_count",
            y="application_status",
            title="Applications by Status",
            labels={
                "application_count": "Applications",
                "application_status": "Application Status",
            },
        )
        fig.update_layout(
            template="plotly_dark",
            paper_bgcolor="#0B1220",
            plot_bgcolor="#111C2E",
        )
        st.plotly_chart(fig, width="stretch")

    with right:
        fig = px.bar(
            status_summary,
            x="application_status",
            y="application_count",
            color="application_status",
            title="Application Status Distribution",
            labels={
                "application_status": "Status",
                "application_count": "Applications",
            },
        )
        fig.update_layout(
            template="plotly_dark",
            paper_bgcolor="#0B1220",
            plot_bgcolor="#111C2E",
            showlegend=False,
        )
        st.plotly_chart(fig, width="stretch")

    st.divider()
    st.markdown("#### Disbursement Intelligence")

    disbursements["disbursement_date"] = pd.to_datetime(
        disbursements["disbursement_date"], errors="coerce"
    )
    disbursements = disbursements.dropna(
        subset=["disbursement_date"]
    )

    left, right = st.columns(2)

    with left:
        disbursement_trend = disbursements.groupby(
            "disbursement_date", as_index=False
        ).agg(
            disbursement_count=("disbursement_count", "sum"),
            disbursed_amount=("total_disbursed_amount", "sum"),
        )
        fig = px.line(
            disbursement_trend,
            x="disbursement_date",
            y="disbursed_amount",
            title="Daily Disbursed Amount",
            labels={
                "disbursement_date": "Date",
                "disbursed_amount": "Disbursed Amount (₹)",
            },
        )
        fig.update_layout(
            template="plotly_dark",
            paper_bgcolor="#0B1220",
            plot_bgcolor="#111C2E",
        )
        st.plotly_chart(fig, width="stretch")

    with right:
        disbursement_status = disbursements.groupby(
            "disbursement_status", as_index=False
        ).agg(
            disbursement_count=("disbursement_count", "sum"),
            total_amount=("total_disbursed_amount", "sum"),
        )
        fig = px.pie(
            disbursement_status,
            names="disbursement_status",
            values="disbursement_count",
            hole=0.55,
            title="Disbursement Status Distribution",
        )
        fig.update_layout(
            template="plotly_dark",
            paper_bgcolor="#0B1220",
        )
        st.plotly_chart(fig, width="stretch")

    st.divider()
    st.markdown("#### Repayment Intelligence")

    repayment_summary = repayments.groupby(
        "repayment_status", as_index=False
    ).agg(
        repayment_count=("repayment_count", "sum"),
        total_due=("total_due_amount", "sum"),
        total_paid=("total_amount_paid", "sum"),
        outstanding=("outstanding_amount", "sum"),
    )

    left, right = st.columns(2)

    with left:
        fig = px.bar(
            repayment_summary,
            x="repayment_status",
            y=["total_due", "total_paid", "outstanding"],
            barmode="group",
            title="Repayment Amount by Status",
            labels={
                "repayment_status": "Repayment Status",
                "value": "Amount (₹)",
                "variable": "Amount Type",
            },
        )
        fig.update_layout(
            template="plotly_dark",
            paper_bgcolor="#0B1220",
            plot_bgcolor="#111C2E",
        )
        st.plotly_chart(fig, width="stretch")

    with right:
        fig = px.pie(
            repayment_summary,
            names="repayment_status",
            values="repayment_count",
            hole=0.55,
            title="Repayment Status Distribution",
        )
        fig.update_layout(
            template="plotly_dark",
            paper_bgcolor="#0B1220",
        )
        st.plotly_chart(fig, width="stretch")

    st.metric(
        "Total Outstanding Amount",
        crore(repayment_summary["outstanding"].sum()),
    )

    st.divider()
    st.markdown("#### Delinquency and Risk Analysis")

    left, right = st.columns(2)

    with left:
        fig = px.bar(
            delinquency.sort_values(
                "total_overdue_amount", ascending=False
            ),
            x="repayment_status",
            y="total_overdue_amount",
            title="Overdue Amount by Repayment Status",
            labels={
                "repayment_status": "Repayment Status",
                "total_overdue_amount": "Overdue Amount (₹)",
            },
        )
        fig.update_layout(
            template="plotly_dark",
            paper_bgcolor="#0B1220",
            plot_bgcolor="#111C2E",
        )
        st.plotly_chart(fig, width="stretch")

    with right:
        fig = px.bar(
            delinquency.sort_values(
                "late_repayment_count", ascending=False
            ),
            x="repayment_status",
            y="late_repayment_count",
            title="Late Repayments by Status",
            labels={
                "repayment_status": "Repayment Status",
                "late_repayment_count": "Late Repayments",
            },
        )
        fig.update_layout(
            template="plotly_dark",
            paper_bgcolor="#0B1220",
            plot_bgcolor="#111C2E",
        )
        st.plotly_chart(fig, width="stretch")

    st.dataframe(
        delinquency.sort_values(
            "total_overdue_amount", ascending=False
        ),
        width="stretch",
        hide_index=True,
    )

    st.divider()
    st.markdown("#### Loan Product Performance")

    left, right = st.columns(2)

    with left:
        top_products = products.sort_values(
            "disbursed_amount", ascending=False
        )
        fig = px.bar(
            top_products,
            x="disbursed_amount",
            y="product_name",
            orientation="h",
            color="loan_type",
            title="Disbursed Amount by Loan Product",
            labels={
                "disbursed_amount": "Disbursed Amount (₹)",
                "product_name": "Loan Product",
                "loan_type": "Loan Type",
            },
        )
        fig.update_layout(
            template="plotly_dark",
            paper_bgcolor="#0B1220",
            plot_bgcolor="#111C2E",
        )
        st.plotly_chart(fig, width="stretch")

    with right:
        fig = px.scatter(
            products,
            x="annual_interest_rate",
            y="application_count",
            size="disbursed_amount",
            color="loan_type",
            hover_name="product_name",
            title="Interest Rate vs Application Volume",
            labels={
                "annual_interest_rate": "Annual Interest Rate (%)",
                "application_count": "Applications",
                "disbursed_amount": "Disbursed Amount (₹)",
                "loan_type": "Loan Type",
            },
        )
        fig.update_layout(
            template="plotly_dark",
            paper_bgcolor="#0B1220",
            plot_bgcolor="#111C2E",
        )
        st.plotly_chart(fig, width="stretch")

    st.markdown("#### Product Details")
    product_columns = [
        "product_name", "loan_type", "min_loan_amount",
        "max_loan_amount", "annual_interest_rate",
        "min_tenure_months", "max_tenure_months",
        "application_count", "approved_application_count",
        "successful_disbursement_count", "disbursed_amount",
    ]
    st.dataframe(
        products[product_columns].sort_values(
            "disbursed_amount", ascending=False
        ),
        width="stretch",
        hide_index=True,
    )

    st.divider()
    st.markdown("#### Customer Portfolio Analysis")

    customer_segments = customers.groupby(
        "customer_segment", as_index=False
    ).agg(
        customer_count=("customer_id", "nunique"),
        applications=("total_applications", "sum"),
        approved_applications=("approved_applications", "sum"),
        disbursed_amount=("total_disbursed_amount", "sum"),
    )

    left, right = st.columns(2)

    with left:
        fig = px.bar(
            customer_segments,
            x="customer_segment",
            y="customer_count",
            title="Customers by Segment",
            labels={
                "customer_segment": "Customer Segment",
                "customer_count": "Customers",
            },
        )
        fig.update_layout(
            template="plotly_dark",
            paper_bgcolor="#0B1220",
            plot_bgcolor="#111C2E",
        )
        st.plotly_chart(fig, width="stretch")

    with right:
        fig = px.bar(
            customer_segments,
            x="customer_segment",
            y="disbursed_amount",
            title="Disbursed Amount by Customer Segment",
            labels={
                "customer_segment": "Customer Segment",
                "disbursed_amount": "Disbursed Amount (₹)",
            },
        )
        fig.update_layout(
            template="plotly_dark",
            paper_bgcolor="#0B1220",
            plot_bgcolor="#111C2E",
        )
        st.plotly_chart(fig, width="stretch")

    st.markdown("#### Customer Loan Summary")
    customer_columns = [
        "customer_id", "customer_name", "city", "customer_segment",
        "total_applications", "approved_applications",
        "total_requested_amount", "total_approved_amount",
        "successful_disbursements", "total_disbursed_amount",
    ]
    st.dataframe(
        customers[customer_columns].sort_values(
            "total_disbursed_amount", ascending=False
        ),
        width="stretch",
        hide_index=True,
    )

    st.caption(
        "Metrics are derived from FINTECH 360 Cash Loans Gold-layer datasets. "
        "Approval and disbursement rates use application and customer "
        "summary counts. Repayment and delinquency metrics are shown "
        "separately to preserve their source definitions."
    )

elif page == "Data Engineering Control Center":
    st.subheader("Data Engineering Control Center")
    st.caption(
        "Unified pipeline observability, data-layer inventory "
        "and incremental ingestion monitoring"
    )

    runs = get_pipeline_runs()
    inventory = get_layer_inventory()
    incremental = get_incremental_summary()

    # 1. Unified pipeline health
    st.markdown("### Unified Pipeline Health")

    if runs:
        latest = runs[0]
        status = latest.get("final_status", "UNKNOWN")
        passed = latest.get("passed") or 0
        failed = latest.get("failed") or 0
        executed = latest.get("stages_executed") or 0
        configured = latest.get("stages_configured") or 0
        duration = latest.get("total_duration_seconds") or 0

        col1, col2, col3, col4 = st.columns(4)
        col1.metric("Pipeline Status", status)
        col2.metric("Stages Passed", f"{passed}/{configured or executed}")
        col3.metric("Failed Stages", failed)
        col4.metric("Execution Duration", f"{duration / 60:.1f} min")

        started = latest.get("started_at")
        if started:
            st.caption(
                f"Latest run: {started.strftime('%d %b %Y, %H:%M:%S')} "
                f"| Run ID: {latest.get('run_id') or 'Unavailable'}"
            )

        if status.upper() == "SUCCESS" and failed == 0:
            st.success("Latest unified pipeline completed successfully.")
        elif status.upper() == "INCOMPLETE":
            st.warning("Latest pipeline run is incomplete.")
        else:
            st.error(f"Latest pipeline status: {status}")
    else:
        latest = None
        st.warning("No unified pipeline execution logs were discovered.")

    # 2. Pipeline stage execution
    st.divider()
    st.markdown("### Pipeline Stage Execution")

    if latest and latest.get("stages"):
        stages_df = pd.DataFrame(latest["stages"])
        display_columns = [
            column for column in [
                "number", "name", "status", "duration_seconds"
            ] if column in stages_df.columns
        ]
        st.dataframe(
            stages_df[display_columns],
            width="stretch",
            hide_index=True
        )

        chart_df = stages_df.dropna(subset=["duration_seconds"]).copy()

        if not chart_df.empty:
            chart_df["stage_label"] = (
                chart_df["number"].astype(str)
                + ". "
                + chart_df["name"].astype(str)
            )

            fig = px.bar(
                chart_df,
                x="duration_seconds",
                y="stage_label",
                orientation="h",
                color="status",
                title="Stage Execution Duration",
                labels={
                    "duration_seconds": "Duration (seconds)",
                    "stage_label": "Pipeline stage",
                },
                color_discrete_map={
                    "PASS": "#22C55E",
                    "FAIL": "#EF4444",
                },
            )
            fig.update_layout(
                template="plotly_dark",
                paper_bgcolor="#0B1220",
                plot_bgcolor="#0B1220",
                font_color="#F8FAFC",
                height=max(350, len(chart_df) * 35),
                yaxis={"categoryorder": "total ascending"},
            )
            st.plotly_chart(fig, width="stretch")
    else:
        st.info("Stage-level execution details are not available.")

    # 3. Data lake layer inventory
    st.divider()
    st.markdown("### Data Lake Layer Inventory")

    inventory_df = pd.DataFrame(inventory)

    if not inventory_df.empty:
        valid_inventory = inventory_df[
            inventory_df["rows"].notna()
        ].copy()

        layer_summary = (
            valid_inventory.groupby("layer", as_index=False)
            .agg(
                datasets=("dataset", "nunique"),
                parquet_files=("file", "count"),
                total_rows=("rows", "sum"),
                size_mb=("size_mb", "sum"),
            )
        )

        layer_order = ["Bronze", "Silver", "Gold", "UPI Parquet"]
        layer_summary["_order"] = layer_summary["layer"].apply(
            lambda value: (
                layer_order.index(value)
                if value in layer_order
                else len(layer_order)
            )
        )
        layer_summary = (
            layer_summary.sort_values("_order").drop(columns="_order")
        )

        total_files = len(inventory_df)
        total_size = valid_inventory["size_mb"].sum()

        col1, col2, col3 = st.columns(3)
        col1.metric("Parquet Files", total_files)
        col2.metric("Available Files", len(valid_inventory))
        col3.metric("Storage Size", f"{total_size:.2f} MB")

        st.dataframe(
            layer_summary,
            width="stretch",
            hide_index=True
        )

        st.markdown("#### Dataset-Level Inventory")

        selected_layer = st.selectbox(
            "Filter by data layer",
            ["All Layers"] + sorted(inventory_df["layer"].unique()),
            key="control_center_layer_filter",
        )

        filtered_inventory = inventory_df.copy()

        if selected_layer != "All Layers":
            filtered_inventory = filtered_inventory[
                filtered_inventory["layer"] == selected_layer
            ]

        st.dataframe(
            filtered_inventory,
            width="stretch",
            hide_index=True
        )

        chart_data = layer_summary[
            layer_summary["total_rows"] > 0
        ]

        if not chart_data.empty:
            fig = px.bar(
                chart_data,
                x="layer",
                y="total_rows",
                color="layer",
                title="Physical Rows by Data Layer",
                labels={
                    "layer": "Data layer",
                    "total_rows": "Parquet rows",
                },
                color_discrete_map={
                    "Bronze": "#F59E0B",
                    "Silver": "#94A3B8",
                    "Gold": "#8B5CF6",
                    "UPI Parquet": "#4F8CFF",
                },
            )
            fig.update_layout(
                template="plotly_dark",
                paper_bgcolor="#0B1220",
                plot_bgcolor="#0B1220",
                font_color="#F8FAFC",
            )
            st.plotly_chart(fig, width="stretch")
    else:
        st.warning("No Parquet inventory is available.")

    # 4. UPI incremental ingestion monitoring
    st.divider()
    st.markdown("### UPI Incremental Ingestion Monitoring")
    st.caption(
        "Batch-level metrics from the ingestion manifest. "
        "These are separate from the unified pipeline totals."
    )

    if incremental["available"]:
        totals = incremental["totals"]

        col1, col2, col3 = st.columns(3)
        col1.metric(
            "Input Records",
            f"{totals.get('input_records', 0):,}"
        )
        col2.metric(
            "New / Output Records",
            f"{totals.get('output_records', 0):,}"
        )
        col3.metric(
            "Duplicates Skipped",
            f"{totals.get('duplicates_skipped', 0):,}"
        )

        col4, col5, col6 = st.columns(3)
        col4.metric(
            "Rejected Records",
            f"{totals.get('rejected_records', 0):,}"
        )
        col5.metric(
            "Quarantined Records",
            f"{totals.get('quarantine_records', 0):,}"
        )
        col6.metric(
            "Completed Batches",
            sum(
                1 for batch in incremental["batches"]
                if batch.get("status") == "COMPLETED"
            ),
        )

        batches_df = pd.DataFrame(incremental["batches"])

        # Display missing batch rejection counts as zero.
        for column in ["rejected_records", "quarantine_records"]:
            if column in batches_df.columns:
                batches_df[column] = batches_df[column].fillna(0).astype(int)

        batch_columns = [
            column for column in [
                "batch_id", "input_file", "input_records",
                "new_records", "output_records", "duplicates_skipped",
                "rejected_records", "quarantine_records",
                "status", "completed_at",
            ] if column in batches_df.columns
        ]

        st.markdown("#### Batch Execution Details")
        st.dataframe(
            batches_df[batch_columns],
            width="stretch",
            hide_index=True
        )
    else:
        st.info("UPI incremental ingestion manifest was not found.")

    st.caption(
        "Monitoring sources: unified pipeline logs, Parquet metadata "
        "and UPI ingestion manifest."
    )

st.divider()
st.caption("FINTECH 360° BIG DATA | Independent analytics dashboard")
