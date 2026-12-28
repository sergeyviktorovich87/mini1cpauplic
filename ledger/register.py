"""The organization's document register. Only explicit document links are shown."""
import re
from django.db.models import Case, Exists, F, Func, OuterRef, Q, TextField, Subquery, Value, When
from django.db.models.functions import Cast, Coalesce, NullIf
from .dashboard import folded_field, profile_flags
from .finance import Reject, day, string, uuid
from .models import Invoice, InvoiceDraft, InvoiceLine, Operation, Party, RealizationDocument
from .records import page_param

PAGE_SIZE = 50


def amount_query(text):
    """Match exact roubles and kopecks, including values pasted from the UI."""
    match = re.fullmatch(r'(\d{1,10})(?:[.,](\d{1,2}))?₽?', ''.join(text.split()))
    if match:
        return int(match[1]) * 100 + int((match[2] or '').ljust(2, '0'))
    return None


def filter_query(qs, text, party_field, amount_field, number_field="number"):
    if not text:
        return qs
    qs = qs.annotate(buyer_key=folded_field(party_field), number_key=Cast(number_field, TextField()))
    if text.startswith('№'):
        return qs.filter(number_key=text[1:].strip())
    match = Q(buyer_key__contains=text.casefold()) | Q(number_key__contains=text)
    amount = amount_query(text)
    if amount is not None:
        match |= Q(**{amount_field: amount})
    return qs.filter(match)


def documents(request, org):
    args = request.GET
    page = page_param(request)
    kind = args['register']
    missing = args.get('missing', '0')
    if kind not in ('invoices', 'act', 'upd2') or missing not in ('0', '1') or (kind != 'invoices' and missing == '1'):
        raise Reject('invalid_filter')
    text = string(args.get('q', ''), 150, True)
    party = None
    if args.get('party'):
        party = Party.objects.filter(organization=org, pk=uuid(args['party'])).first()
        if not party:
            raise Reject('not_found', 404)
    start = day(args['from']) if args.get('from') else None
    end = day(args['to']) if args.get('to') else None
    if start and end and end < start:
        raise Reject('invalid_period')
    filters = {'organization': org}
    if party:
        filters['party'] = party
    if start:
        filters['date__gte'] = start
    if end:
        filters['date__lte'] = end
    offset = (page - 1) * PAGE_SIZE
    window = slice(offset, offset + PAGE_SIZE)
    qs_real = RealizationDocument.objects.filter(organization=org)
    result = dict(profile_flags(org), page=page, register=kind, rows=[],
                  party_name=party.name if party else '',
                  drafts_count=InvoiceDraft.objects.filter(organization=org, issued_invoice__isnull=True).count())
    # Resolve lost acknowledgements after a tab reload without exposing other
    # actors' operations or keeping document data in the browser.
    key = request.headers.get('X-Mini-Issue-Key')
    if key:
        prior = Operation.objects.filter(organization=org, actor=request.user, key=uuid(key)).first()
        if prior and prior.result.get('status') == 'issued':
            issued = Invoice.objects.filter(organization=org, pk=prior.result['id']).first()
            if issued:
                result['receipt'] = dict(id=str(issued.pk), number=issued.number, total=issued.total, status=issued.status)
    if kind == 'invoices':
        qs = filter_query(Invoice.objects.filter(**filters), text, 'buyer_name', 'total')
        # A draft is actionable, but never counts as a completed document.
        prepared = qs_real.filter(invoice_id=OuterRef('pk'), status='prepared')
        open_invoices = qs.filter(status='issued').filter(~Exists(prepared))
        result['missing_count'] = open_invoices.count()
        if missing == '1':
            qs = open_invoices
        result['count'] = qs.count()
        first_line = InvoiceLine.objects.filter(invoice_id=OuterRef('pk')).order_by('position').values('name')[:1]
        rows = list(qs.annotate(title=Subquery(first_line)).order_by('-date', '-number', 'id')[window])
        # Only one extra query for all links on this page. The invoice date filter
        # must not hide a document prepared in a later accounting period.
        links = {}
        for doc in qs_real.filter(invoice_id__in=[i.pk for i in rows]).order_by('status', '-date', 'id').values(
                'invoice_id', 'id', 'kind', 'number', 'status'):
            doc["id"] = str(doc["id"])
            links.setdefault(doc.pop("invoice_id"), []).append(doc)
        result['rows'] = [dict(id=str(i.pk), date=i.date.isoformat(), number=i.number, buyer=i.buyer_name,
                               total=i.total, title=i.title or i.contract, status=i.status,
                               links=links.get(i.pk, [])) for i in rows]
    else:
        qs = qs_real.filter(kind=kind, **filters)
        if text:
            # Search the same number and buyer that the row displays. An
            # unnumbered draft must remain NULL, not the SQLite JSON 'null'.
            snapshot_number = Func(F('data'), Value('$.number'), function='JSON_EXTRACT', output_field=TextField())
            snapshot_buyer = Func(F('data'), Value('$.buyer.name'), function='JSON_EXTRACT', output_field=TextField())
            qs = qs.annotate(
                register_number=Coalesce(Cast('number', TextField()), Cast(snapshot_number, TextField())),
                register_buyer=Case(
                    When(status='prepared', then=Coalesce(NullIf(snapshot_buyer, Value('')), F('party__name'))),
                    default=F('party__name'), output_field=TextField(),
                ),
            )
            qs = filter_query(qs, text, 'register_buyer', 'data__total', 'register_number')
        result['count'] = qs.count()
        for doc in qs.select_related('party', 'invoice').order_by('-date', '-created_at', 'id')[window]:
            data = doc.data
            name = data.get('buyer', {}).get('name') if doc.status == 'prepared' else doc.party.name
            link = None
            if doc.invoice_id and doc.invoice.organization_id == org.pk:
                link = dict(id=str(doc.invoice_id), number=doc.invoice.number)
            result['rows'].append(dict(id=str(doc.pk), date=doc.date.isoformat(), number=doc.number or data.get('number'),
                                       buyer=name or doc.party.name, total=data['total'], title=data['lines'][0]['name'],
                                       status=doc.status, kind=kind, invoice=link))
    return result
