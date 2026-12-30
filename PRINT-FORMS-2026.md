# Approved paper layouts (source candidate; no production activation)
Separate future template versions: ordinary ACT paper v3, UPD paper v4,
plain illustrated copies v5/v6. Existing paper and copy templates are
unchanged; custom copy rendering is bound to the immutable parent paper
version and existing versioned layout snapshot. Ordinary saved statements
use statement-v2 only for new records; existing statement-v1 downloads and
explicit edits retain v1. The unsaved ordinary statement preview gets v2.
No data migration and no financial ledger changes.

## Limits
* UPD: status 2 primary paper document; not a tax invoice, EDI or proof of
  signature. The original paper date is left for actual signatures, event
  date and planned date retain their established meanings. The new row 5b
  is explicitly blank because advance tax-invoice details are not part of
  the frozen snapshot.
* Source references: [FNS 2013 recommendation](https://www.nalog.gov.ru/rn11/news/tax_doc_news/4345136/),
  [FNS 2026 VAT form 5b](https://www.nalog.gov.ru/rn92/news/activities_fts/16615358/),
  [FNS traceability guidance](https://www.nalog.gov.ru/rn77/about_fts/docs/11339923/).
  This is the ordinary nontraceable paper layout, not a certified
  statutory form for tax-invoice or traceable-goods reporting.
  Commodity classification, origin, declarations, excise and actual
  advance/transport invoice details not frozen remain blank; no inference.
* For taxable UPD, frozen prices are gross and only aggregate VAT is saved.
  Gross price/total are displayed and labeled; per-line net/VAT columns
  remain unspecified, aggregate tax and net are exact; no silent allocation.
* ACT: seller bank details only if present in already frozen seller
  requisites. Buyer bank details and IP registration details not present
  cannot be derived from contemporary master records.
* Ordinary reconciliation: existing movement direction and totals are
  printed unchanged on organization side. Counterparty side empty; no
  inferred or presumed agreement. No bank-import/formal bank act changes.
* Migration 0030 only modifies the insertion guards for the permitted
  parent/copy template pairs, preserving old guards and all frozen data.
  It is forward-only. This source candidate has not been packaged, released
  or deployed. Existing release checks/installers remain untouched and do not
  yet support this candidate.
