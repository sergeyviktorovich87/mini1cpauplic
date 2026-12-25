"""Number high-water metadata, no prior document versions. Called inside mutation lock."""
from .models import DocumentSequence
def next_number(org,kind,year,existing_max,requested):
    from .finance import integer,Reject
    seq,_=DocumentSequence.objects.get_or_create(organization=org,kind=kind,year=year,defaults={"high_water":existing_max})
    high=max(seq.high_water,existing_max)
    if requested is None and high>=99999999:raise Reject("number_range_exhausted",409)
    n=integer(high+1 if requested is None else requested,1,99999999)
    if max(high,n)!=seq.high_water:
        seq.high_water=max(high,n);seq.save(update_fields=["high_water"])
    return n
