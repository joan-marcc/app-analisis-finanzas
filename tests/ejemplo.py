"""Fabrica extractos consolidados inventados con el mismo formato que los de Revolut."""

import csv
import datetime as dt
import io
import zipfile
from xml.sax.saxutils import escape


def f(d):
    return f"{d:%b} {d.day}, {d.year}"


def e(c):
    return f"{'-' if c < 0 else ''}€{abs(c) / 100:,.2f}"


class Ejemplo:
    """Lleva el saldo por ti. `cripto()` cambia el saldo sin dejar rastro, como hace Revolut."""

    def __init__(self, desde, hasta, saldo=100000, fondo=0, cripto=0, acciones=0, titular="ANA GARCIA PEREZ"):
        self.desde, self.hasta = dt.date.fromisoformat(desde), dt.date.fromisoformat(hasta)
        self.inicial = self.saldo = saldo
        self.fondo = [fondo, 0]
        self.cri, self.acc = [cripto, cripto], [acciones, acciones]
        self.titular, self.filas = titular, []
        self.compras, self.ventas, self.intereses, self.acc_compras, self.acc_ventas = [], [], [], [], []
        self.viajes, self.filas_viajes = [0, 0], []

    def mov(self, dia, texto, importe, tipo="Merchant", comision=0):
        self.saldo += importe
        self.filas.append([f(dt.date.fromisoformat(dia)), texto, tipo, e(importe), e(self.saldo), "€0.00", "€0.00", e(comision)])
        return self

    def bolsillo(self, dia, texto, importe):
        """Movimiento dentro del bolsillo «Viajes». importe > 0: entra."""
        self.viajes[1] += importe
        self.filas_viajes.append([f(dt.date.fromisoformat(dia)), texto, "Others", e(importe), e(self.viajes[1]), "€0.00", "€0.00", "€0.00"])
        return self

    def cripto(self, dia, importe):
        """importe < 0: compra."""
        self.saldo += importe
        d = dt.date.fromisoformat(dia).strftime("%d.%m.%y")
        if importe < 0:
            self.compras.append([d, "BTC", "0.01", "€50,000.00", e(-importe), "€0.00"])
        else:
            self.ventas.append([d, "01.01.25", "BTC", "1 year", "0.01", "+ €50,000.00", "- €60,000.00", "+ " + e(importe), "- €9.00", "-€1.00", "€0.00"])
        return self

    @property
    def nombre(self):
        return f"consolidated-statement-v2_{self.desde}_{self.hasta}_en_abc123.csv"

    def tabla(self):
        t = [["Current Accounts Summaries"], [], ["Personal Account (EUR)"], [],
             ["Account Number (IBAN)", "ES0000000000000000000000", "Opening date", "Aug 24, 2023"],
             ["Average balance Q1 2026", "€1.00", "Opening balance", e(self.inicial)],
             ["Average balance Q2 2026", "€1.00", "Closing balance", e(self.saldo)], ["---------"],
             ["Viajes (EUR)"], ["Average balance Q1 2026", "€0.00", "Opening balance", e(self.viajes[0])],
             ["Average balance Q2 2026", "€0.00", "Closing balance", e(self.viajes[1])], ["---------"],
             ["Flexible Cash Funds Summaries"], ["Flexible Cash Funds  (EUR)"],
             ["Average balance Q1 2026", "€1.00", "Opening balance", e(self.fondo[0])],
             ["Average balance Q2 2026", "€1.00", "Closing balance", e(self.fondo[1])], ["---------"],
             ["Investment Services Summaries"], ["Brokerage account details"],
             ["Opening balance", e(self.acc[0]), "$1.00", "Closing balance", e(self.acc[1]), "$1.00"], ["---------"],
             ["Crypto Summaries"], ["Account name", self.titular, "Opening date", "15.12.25"],
             ["Average balance Q1 2026", "€1.00", "Opening balance", e(self.cri[0])],
             ["Average balance Q2 2026", "€1.00", "Closing balance", e(self.cri[1])], ["---------"],
             ["Current Accounts Transaction Statements"], ["Personal Account (EUR)"], ["Transaction statement"],
             ["Date", "Description", "Category", "Money in/out", "Balance", "Tax withheld", "Other taxes", "Fees"],
             *self.filas, ["Total", "", "", "€0.00"], ["---------"],
             *([["Viajes (EUR)"], ["Transaction statement"],
                ["Date", "Description", "Category", "Money in/out", "Balance", "Tax withheld", "Other taxes", "Fees"],
                *self.filas_viajes, ["Total", "", "", "€0.00"], ["---------"]] if self.filas_viajes else []),
             ["Flexible Cash Funds Transaction Statements"], ["Flexible Cash Funds  (EUR)"],
             ["Date", "Description", "Net return", "Tax withheld", "Other taxes", "Service fees", "Net return distributed and withdrawn"],
             *self.intereses, ["Total", "", "€0.00"], ["---------"],
             ["Investment Services Transaction Statements"], ["Other brokerage account transactions"],
             ["Date", "Description & symbol", "ISIN", "Quantity", "Country", "Gross value", "Gross value"],
             *self.acc_compras, ["---------"],
             ["Crypto Transaction Statements"], ["Transaction statement (only sales)"],
             ["Date (of Sale)", "Date (of Purchase)", "Description & symbol", "Age of units", "Units sold"], *self.ventas, ["Total"],
             ["Transaction statement (only acquisitions)"],
             ["Purchase date", "Description & symbol", "Units purchased", "Unit price", "Purchase value", "Fees"], *self.compras,
             ["Total"], ["---------"], ["Glossary"], ["Returns"]]
        return [fila + [""] * (23 - len(fila)) for fila in t]

    def csv(self):
        s = io.StringIO()
        csv.writer(s, lineterminator="\n").writerows(self.tabla())
        # Revolut entrega el UTF-8 codificado dos veces ("â¬")
        return s.getvalue().encode("utf-8").decode("latin-1").encode("utf-8")

    def xlsx(self):
        def letra(i):
            return chr(65 + i)
        filas = "".join(
            f'<row r="{n}">' + "".join(f'<c r="{letra(i)}{n}" t="inlineStr"><is><t>{escape(c)}</t></is></c>'
                                       for i, c in enumerate(fila) if c) + "</row>"
            for n, fila in enumerate(self.tabla(), 1))
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w") as z:
            z.writestr("xl/worksheets/sheet1.xml",
                       '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
                       + filas + "</sheetData></worksheet>")
        return b.getvalue()


def anual():
    """Un año corriente: nómina, gastos, Bizum, cripto, acciones, fondo y seguro."""
    x = Ejemplo("2026-01-01", "2026-12-28", saldo=50000, fondo=300000, cripto=200000)
    x.mov("2026-01-05", "Mercadona", -4520).mov("2026-01-07", "Bizum payment to: Luis P.M.", -2000, "Others")
    x.mov("2026-01-10", "From Flexible Cash Funds", 100000, "Others")
    x.intereses.append(["Jan 12, 2026", "Interest earned - Flexible Cash Funds", "€1.10", "€0.00", "€0.00", "€0.10", "€1.00"])
    x.cripto("2026-02-01", -30000).mov("2026-02-03", "Gimnas Central", -3000)
    x.mov("2026-03-03", "Gimnas Central", -3000).mov("2026-04-03", "Gimnas Central", -3000)
    x.mov("2026-04-10", "Payment from ANA GARCIA PEREZ", 60000, "Top up")
    x.mov("2026-05-03", "Gimnas Central", -3600).mov("2026-05-20", "Taller Ruedas SL", -32686)
    x.mov("2026-05-21", "Money added via BIZUM", 32700, "Top up").mov("2026-06-01", "Money added via BIZUM", 30000, "Top up")
    x.mov("2026-06-02", "Money added via BIZUM", 1500, "Top up").mov("2026-07-15", "Bar Nou", -350)
    x.mov("2026-08-01", "Decathlon", -10000).mov("2026-08-04", "Decathlon", 4000, "Refund")
    x.mov("2026-09-10", "Zumbidos Raros 33", -1234).cripto("2026-10-01", 80000)
    x.mov("2026-10-02", "To investment account", -80500, "Others", 500)
    x.acc_compras.append(["Oct 2, 2026", "VWCE", "IE00BK5BQT80", "6.1", "Ireland", "US$860", "€800.00", "US$0", "€0", "US$0", "€0", "US$1", "€1", "US$859", "€799.00"])
    x.mov("2026-11-24", "Payment from ACME SPAIN S.L.U.", 180000, "Top up").mov("2026-12-07", "Linea directa", -40000)
    x.mov("2026-12-24", "Payment from ACME SPAIN S.L.U.", 180000, "Top up").mov("2026-12-26", "To EUR Flexible Cash Funds", -50000, "Others")
    x.fondo[1] = 200100        # el último traspaso aún no lo suma Revolut
    x.cri[1], x.acc[1] = 140000, 82000
    return x
