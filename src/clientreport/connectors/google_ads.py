"""Google Ads connector — REST `searchStream` with a GAQL query.

Google Ads auth has three parts: an OAuth2 access token, a developer token, and
the customer id (no dashes). If you manage the account through an MCC, also set
`login_customer_id`.

    [[source]]
    type = "google_ads"
    customer_id = "1234567890"
    developer_token = "env:GADS_DEV_TOKEN"
    access_token = "env:GADS_ACCESS_TOKEN"
    login_customer_id = "0987654321"   # optional (MCC)
"""

from __future__ import annotations

from ..model import Metric, Period, Section, Table
from .base import Connector, ConnectorError, http_post_json

_ENDPOINT = (
    "https://googleads.googleapis.com/v26/customers/{cid}/googleAds:searchStream"
)


class GoogleAdsConnector(Connector):
    key = "google_ads"
    name = "Google Ads"
    required = ("customer_id", "developer_token", "access_token")

    def fetch(self, period: Period) -> Section:
        self._require("customer_id", "developer_token", "access_token")
        cid = str(self.options.get("customer_id")).replace("-", "")
        headers = {
            "Authorization": f"Bearer {self.options.get('access_token')}",
            "developer-token": str(self.options.get("developer_token")),
        }
        login_cid = self.options.get("login_customer_id")
        if login_cid:
            headers["login-customer-id"] = str(login_cid).replace("-", "")

        query = (
            "SELECT campaign.name, metrics.cost_micros, metrics.clicks, "
            "metrics.conversions, metrics.impressions "
            "FROM campaign "
            f"WHERE segments.date BETWEEN '{period.start.isoformat()}' "
            f"AND '{period.end.isoformat()}'"
        )
        data = http_post_json(
            _ENDPOINT.format(cid=cid), {"query": query}, headers=headers
        )

        # searchStream returns a JSON array of result batches.
        batches = data if isinstance(data, list) else [data]
        rows = []
        for batch in batches:
            rows.extend(batch.get("results", []))
        if not rows:
            raise ConnectorError(
                f"Google Ads customer {cid} returned no data for {period.label}."
            )

        spend = clicks = conversions = impressions = 0.0
        table_rows = []
        for r in rows:
            m = r.get("metrics", {})
            cost = _f(m.get("costMicros")) / 1_000_000
            c = _f(m.get("clicks"))
            conv = _f(m.get("conversions"))
            imp = _f(m.get("impressions"))
            spend += cost
            clicks += c
            conversions += conv
            impressions += imp
            table_rows.append(
                [r.get("campaign", {}).get("name", "—"), f"${cost:,.0f}", f"{int(c):,}", f"{conv:,.0f}"]
            )

        cpa = (spend / conversions) if conversions else 0
        return Section(
            title="Paid Media — Google Ads",
            source="google_ads",
            kpis=[
                Metric("Ad spend", spend, fmt="currency", higher_is_better=False),
                Metric("Clicks", clicks, fmt="compact"),
                Metric("Conversions", conversions, fmt="number"),
                Metric("Cost / conversion", cpa, fmt="currency", higher_is_better=False),
            ],
            tables=[
                Table(
                    columns=["Campaign", "Spend", "Clicks", "Conv."],
                    rows=table_rows[:10],
                    title="Campaign performance",
                )
            ]
            if table_rows
            else [],
        )


def _f(value) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0
