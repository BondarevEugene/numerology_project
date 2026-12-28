# Marketing aggregates (web portal)

The endpoint `GET /api/ops/v1/marketing?from_day=YYYY-MM-DD&through_day=YYYY-MM-DD`
uses the existing separate, owner-configured Numerology management **read**
Bearer token (the write token cannot read it). Exact inclusive Kyiv calendar dates,
at most 90 days, through today. The report checks the current verified local
web order ledger, never reaches out to a provider, and contains no account IDs,
reference IDs, addresses, names, birth dates, profile or diary records.

## Campaign link

`https://numerologyportal-production.up.railway.app/register?utm_source=instagram&utm_campaign=num-0123456789abcdef`

Choose a random 16-character lowercase hex suffix and an approved source
(`instagram`, `facebook`, `telegram`, `google`, `other`, `threads`, `email`, `partner`).
The report key is `<source>--<utm_campaign>`. These are opaque codes, not ad IDs,
and link-based attribution is not verification by an advertising platform.
All existing registration controls (pilot invitation, CSRF, password, rate limit)
remain. On registration users may explicitly opt in; it does not affect access,
cost or notification preferences. There is no tracking cookie or visitor record.
Existing users and duplicated registrations cannot overwrite their acquisition.
Invalid fields, declined consent and capacity exhaustion are treated as
unattributed; registration still works. Maximum 100 distinct local campaign codes.

A local account-to-code link is used only to group the verified website
purchases. The user's own export includes the link and they can revoke it
from Security and data. Account deletion cascades if the account is deleted.
Anonymous registration counters are not rewritten by consent withdrawal;
past and future purchases become unattributed when the account link is absent.

## Semantics and limitations

- `starts`: successful new opt-in registrations for the local campaign;
  not visits, impressions, unique visitors, or click-throughs.
- `actions`: null: no independently measured conversion event besides signup.
- `orders`: non-test web orders **created** in the date range, including
  unsuccessful or subsequently refunded orders; not necessarily same cohort as paid.
- `paid_orders` and `gross`: current approved, signed, non-test UAH orders
  whose matching entitlement still exists, using the confirmed `paid_at` date.
  Refunded, duplicate, declined, unpaid and sandbox rows are excluded, and historical
  figures change after refunds or withdrawal. The total is integer minor UAH units,
  not settled bank proceeds, gross historical receipts, profit, or ROI.
- `unattributed`: orders and paid amounts outside current campaign-to-account
  mappings and anonymous signup count minus tagged successful signups.
- `registration_counting_since`: first UTC startup converted to Kyiv date;
  no registration timestamps existed before the release, so the first day can
  be partial. Entire prior periods return null for unattributed registrations
  and expose the history limitation. Existing account creation dates and prior
  attribution are not reconstructed.
- Telegram Stars purchases are held in a separate bot database/volume; they
  are not measured by this portal-only endpoint. No XTR zero is fabricated.
  Gross UAH and the count exclude any unverified charge; no cross-currency conversion.
- The API does not add spend, calculate CPA/ROAS/LTV, change orders, trigger
  marketing messages, create a campaign externally, or bypass purchase gates.
