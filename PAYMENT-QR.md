# Payment QR: release gate (checked 22.12.2026)
Official sources:
- Bank of Russia, Universal payment code FAQ, updated 24.08.2026: https://www.cbr.ru/explan/Psystem/upc/
- Rosstandart ГОСТ Р 56042-2014 status: https://protect.gost.ru/gost/details/9e464cde-d0b4-4e96-8329-2c68ddb03f11
- NSPK service rules, linked from Bank of Russia: https://www.nspk.ru/file/616d6610/pravila-universalnogo-platezhnogo-kodav.1.0.pdf

The legacy standard is still listed as active. Since 01.09.2026 the Bank of Russia describes requirements for credit institutions to use UПK for electronically read payment details or links; scope and exceptions require checking the actual receiving bank and use case. This software is an invoicing tool, not a payment operator. Do not equate GOST formatting with supported or compliant payment acceptance by a specific bank. The FAQ separately discusses exceptions and a transitional letter for legacy codes (21.08.2026 № ИН-03-45/30). 

Production QR remains disabled. Prefer an actual issued UПK from the organization's bank/authorized provider (not a self-created URL). Implementation must bind bank-issued ID/link to organization, immutable seller banking snapshot, invoice number/date, amount due in kopecks, and lifecycle/status; verify bank response, expiry, cancellation and signature/auth. Never generate for demo/void/fully paid invoice, never treat display/scan as payment. A partial payment changes the remainder; old PDF and QR can still be shared, so the bank-side expiry/cancellation and a distinct payment status are essential. Never infer payment from a click, unverified webhook, or decoded text. No external bank API or account data has been accessed.

Before activating actual payment QR: confirm supported bank API (or provider workflow), read provider primary docs and sandbox specification, create only sandbox codes, verify recipient/amount/purpose in independent scanner and bank app preview without transferring money, audit organization access and signed webhook/idempotency/reconciliation. If bank cannot issue compatible codes, retain payable PDF with verified requisites and no QR; do not make unsupported self-generated payment claims.
