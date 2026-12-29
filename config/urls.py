from django.urls import path
from ledger import views
urlpatterns=[
    path("healthz",views.health),
    path("api/v1/session",views.session),
    path("api/v1/login",views.sign_in),
    path("api/v1/logout",views.sign_out),
    path("api/v1/orgs/<uuid:org_id>/parties",views.parties),
]
from ledger import finance
urlpatterns += [
 path("api/v1/orgs/<uuid:org_id>/invoices",finance.invoices),
 path("api/v1/orgs/<uuid:org_id>/movements",finance.moves),
 path("api/v1/orgs/<uuid:org_id>/invoices/void",finance.void),
 path("api/v1/orgs/<uuid:org_id>/parties/<uuid:party_id>/statement",finance.statement),
]
from ledger import records
urlpatterns += [
 path("api/v1/orgs/<uuid:org_id>/profile",records.profile),
 path("api/v1/orgs/<uuid:org_id>/buyers",records.buyers),
 path("api/v1/orgs/<uuid:org_id>/catalog",records.catalog),
]
from ledger import stamp_assets
urlpatterns += [path("api/v1/orgs/<uuid:org_id>/print-assets",stamp_assets.assets)]
from ledger import drafts
urlpatterns += [
 path("api/v1/orgs/<uuid:org_id>/drafts",drafts.drafts),
 path("api/v1/orgs/<uuid:org_id>/drafts/issue",drafts.issue),
 path("api/v1/orgs/<uuid:org_id>/drafts/discard",drafts.discard),
 path("api/v1/orgs/<uuid:org_id>/invoices/<uuid:invoice_id>",drafts.detail),
]
urlpatterns += [
 path("api/v1/orgs/<uuid:org_id>/buyers/archive",records.archive_party),
 path("api/v1/orgs/<uuid:org_id>/catalog/archive",records.archive_catalog),
]
from ledger import pdf
urlpatterns += [path("api/v1/orgs/<uuid:org_id>/invoices/<uuid:invoice_id>/pdf",pdf.invoice),path("api/v1/orgs/<uuid:org_id>/parties/<uuid:party_id>/statement/pdf",pdf.statement_pdf)]
from ledger import statements
urlpatterns += [path("api/v1/orgs/<uuid:org_id>/statement-documents",statements.documents),path("api/v1/orgs/<uuid:org_id>/statement-documents/<uuid:doc_id>",statements.detail),path("api/v1/orgs/<uuid:org_id>/statement-documents/<uuid:statement_id>/pdf",pdf.saved_statement_pdf)]
from ledger import passkeys
urlpatterns += [path("api/v1/passkeys/register/start",passkeys.register_start),path("api/v1/passkeys/register/finish",passkeys.register_finish),path("api/v1/passkeys/auth/start",passkeys.auth_start),path("api/v1/passkeys/auth/finish",passkeys.auth_finish),path("api/v1/passkeys",passkeys.list_keys),path("api/v1/passkeys/revoke",passkeys.revoke)]
from ledger import dashboard
urlpatterns += [path("api/v1/orgs/<uuid:org_id>/summary",dashboard.summary)]
from ledger import counterparty_lookup
urlpatterns += [path("api/v1/orgs/<uuid:org_id>/counterparty-lookup",counterparty_lookup.lookup),path("api/v1/orgs/<uuid:org_id>/profile-lookup",counterparty_lookup.lookup,{"profile":True})]
from ledger.workspace_urls import urlpatterns as workspace_patterns
urlpatterns += workspace_patterns
from ledger import realization
urlpatterns += [path("api/v1/orgs/<uuid:org_id>/realizations",realization.documents),path("api/v1/orgs/<uuid:org_id>/realizations/prepare",realization.finalize),path("api/v1/orgs/<uuid:org_id>/realizations/discard",realization.discard),path("api/v1/orgs/<uuid:org_id>/realizations/<uuid:doc_id>",realization.detail),path("api/v1/orgs/<uuid:org_id>/realizations/<uuid:doc_id>/preview",realization.preview)]
urlpatterns += [path("api/v1/orgs/<uuid:org_id>/realizations/paper",realization.paper_reserve),path("api/v1/orgs/<uuid:org_id>/realizations/<uuid:doc_id>/paper",realization.paper_download)]
urlpatterns += [path("api/v1/orgs/<uuid:org_id>/realizations/copy",realization.copy_reserve),path("api/v1/orgs/<uuid:org_id>/realizations/<uuid:doc_id>/copy",realization.copy_download)]
from ledger.updates import updates
urlpatterns += [path("api/v1/updates", updates)]
from ledger import bank
urlpatterns += [
 path("api/v1/orgs/<uuid:org_id>/bank/accounts",bank.accounts),
 path("api/v1/orgs/<uuid:org_id>/bank/journal",bank.journal),
 path("api/v1/orgs/<uuid:org_id>/bank/preview",bank.preview),
 path("api/v1/orgs/<uuid:org_id>/bank/commit",bank.commit),
]
from ledger import reconciliation_reviews as br
urlpatterns += [
 path("api/v1/orgs/<uuid:org_id>/bank/reconciliation/inventory",br.inventory),
 path("api/v1/orgs/<uuid:org_id>/bank/reconciliation/review",br.confirm_review),
 path("api/v1/orgs/<uuid:org_id>/bank/reconciliation/review/<uuid:review_id>",br.review_detail),
 path("api/v1/orgs/<uuid:org_id>/bank/reconciliation/snapshot",br.save_snapshot),
 path("api/v1/orgs/<uuid:org_id>/bank/reconciliation/snapshot/<uuid:snapshot_id>",br.snapshot_detail),
]



from ledger import reconciliation_preview_pdf as br_print
urlpatterns += [
 path("api/v1/orgs/<uuid:org_id>/bank/reconciliation/snapshot/<uuid:snapshot_id>/preview.pdf",br_print.preview_pdf),
]
from ledger.web import shell
urlpatterns += [path("",shell),path("<path:asset>",shell)]
