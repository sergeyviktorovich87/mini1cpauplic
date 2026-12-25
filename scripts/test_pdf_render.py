"""Synthetic PDF fixture verification with Poppler; no actual organization data."""
import os,sys,subprocess,re
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("DJANGO_SETTINGS_MODULE","config.settings")
from django.core.wsgi import get_wsgi_application
get_wsgi_application()
from ledger.pdf import invoice_document,statement_document
p=Path(sys.argv[1]);p.mkdir(parents=True,exist_ok=True)
d={"number":27,"date":"2026-12-22","due":"2026-12-29","status":"issued","demo":True,"seller":{"name":"ООО «Демонстрация»","inn":"","kpp":"","address":"Тестовый адрес","bank":"Демонстрационный банк","bic":"","acc":"","corr":"","sign":"Тестовый подписант"},"buyer":{"name":"ООО «Учебный контрагент»","address":"Тестовый адрес покупателя"},"contract":"ТЕСТ № 12","vat":"22","total":123456,"vat_total":22263,"paid":30000,"lines":[{"name":"Техническое обслуживание (демо)","unit":"шт","qty":1000,"price":123456,"total":123456}],"note":"Синтетический пример, не для оплаты."}
def check(name,data,phrases):
    f=p/(name+".pdf");f.write_bytes(data)
    text=subprocess.check_output(["pdftotext","-layout",str(f),"-"],text=True)
    for phrase in phrases:assert " ".join(phrase.split()) in " ".join(text.split()),(name,phrase)
    return text
check("invoice",invoice_document(d),["ДЕМО · НЕ ДЛЯ ОПЛАТЫ","1 234,56","222,63","К оплате осталось: 934,56","Учтено оплат: 300,00"])
check("paid",invoice_document(d|{"paid":123456}),["ДЕМО · ОПЛАЧЕН · НЕ ОПЛАЧИВАТЬ ПОВТОРНО","К оплате осталось: 0,00"])
check("void",invoice_document(d|{"status":"void","paid":0}),["ДЕМО · АННУЛИРОВАН · НЕ ОПЛАЧИВАТЬ","Аннулирован · к оплате:"])
maxrow={"name":"Максимум количества","unit":"ед.","qty":999999999,"price":1000,"total":999999999}
check("max-qty",invoice_document(d|{"lines":[maxrow],"total":999999999,"vat":"none","vat_total":0,"paid":0}),["999999,999","9 999 999,99"])
rows=[{"name":f"Строка {i:03d} — "+("Техническое обслуживание и демонстрационная проверка. "*4),"unit":"шт","qty":1000,"price":123456,"total":123456} for i in range(1,101)]
text=check("invoice-long",invoice_document(d|{"lines":rows,"total":12345600,"vat":"none","vat_total":0,"paid":0}),["123 456,00"])
for i in range(1,101):assert f"Строка {i:03d}" in text
s={"seller":"ООО «Демонстрация»","buyer":"Учебный контрагент","demo":True,"from":"2026-12-01","to":"2026-12-22","contract":"ТЕСТ № 12","start":100000,"debit":123456,"credit":30000,"end":193456,"rows":[{"date":"2026-12-12","kind":"sale","value":123456,"reference":"Реализация № 27","contract":"ТЕСТ № 12"},{"date":"2026-12-22","kind":"pay","value":30000,"reference":"Оплата № 10","contract":"ТЕСТ № 12"}]}
check("statement",statement_document(s),["Реализация № 27","Оплата № 10","Сальдо на конец: 1 934,56"])
print("PDF_RENDER_OK: all 100 lines, paid/void warning, max quantity and exact sums")
