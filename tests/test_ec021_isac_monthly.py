"""EC021 ISAC monthly: fail-closed parser and guardrails, synthetic fixtures."""
import csv
import io
import json
import unittest
from datetime import date
from decimal import Decimal

from scripts.ec021_isac_monthly import (
    FIELDS, SOURCE_COLUMNS, START, compare_published, dec, month_after,
    month_before, target_month, parse_index, parse_inputs, source_report
)

class TestISACMonthly(unittest.TestCase):
    def test_publication_lag_two_months(self):
        self.assertEqual(target_month("2026-12"),date(2026,10,1))
        self.assertEqual(target_month("2027-01"),date(2026,11,1))
        self.assertEqual(target_month("2026-11"),date(2026,9,1))
    def test_month_math(self):
        self.assertEqual(month_before("2027-01"),date(2026,12,1))
        self.assertEqual(month_after(date(2026,12,1)),date(2027,1,1))
    def test_incorrect_or_nonfinite_values_rejected(self):
        for x in ["NaN", "Infinity", "-1", "0"]:
            with self.assertRaises(ValueError):dec(x)
    def test_adjusted_source_with_duplicate_month_rejected(self):
        rows=[["2024-01-01",100+i] for i in range(25)]
        with self.assertRaises(ValueError):parse_index(json.dumps({"data":rows}).encode())
    def test_input_source_maps_all_columns(self):
        buf=io.StringIO()
        columns=["indice_tiempo"]+[SOURCE_COLUMNS.get(f,"isac_"+f) for f in FIELDS]
        writer=csv.DictWriter(buf,fieldnames=columns)
        writer.writeheader()
        for i in range(1,25):
            row={k:"100.2" for k in columns[1:]}
            row["indice_tiempo"]=f"{2024+(i-1)//12}-{(i-1)%12+1:02d}-01"
            writer.writerow(row)
        d=parse_inputs(buf.getvalue().encode())
        self.assertEqual(len(d),24)
        self.assertEqual(set(d[date(2025,12,1)]),set(FIELDS))
    def test_missing_input_column_is_error(self):
        with self.assertRaises(ValueError):parse_inputs(b"indice_tiempo,isac_asfalto\n2026-09-01,100\n")
    def test_existing_period_mismatch_fails(self):
        with self.assertRaises(ValueError):
            compare_published({"fecha":"2026-10-01","indice":"150","variacion_mensual":"2"},
                              {"fecha":"2026-10-01","indice":"140","variacion_mensual":"2"},
                              ("fecha","indice","variacion_mensual"))
    def test_tolerance_for_precision_preserved(self):
        self.assertTrue(compare_published({"fecha":"2026-10-01","indice":Decimal("153.0001")},
                                          {"fecha":"2026-10-01","indice":"153"},
                                          ("fecha","indice")))
    def test_release_input_rejects_invalid_dates(self):
        with self.assertRaises(ValueError):source_report("2026-13")
    def _http(self, last_index, last_inputs):
        months=lambda last:[date(2024+(i)//12,i%12+1,1) for i in range(0,36) if date(2024+(i)//12,i%12+1,1)<=last]
        idx=json.dumps({"data":[[d.isoformat(),100+i] for i,d in enumerate(months(last_index))]}).encode()
        buf=io.StringIO()
        columns=["indice_tiempo"]+[SOURCE_COLUMNS.get(f,"isac_"+f) for f in FIELDS]
        w=csv.DictWriter(buf,fieldnames=columns); w.writeheader()
        for i,d in enumerate(months(last_inputs)):
            row={k:str(100+i) for k in columns[1:]}; row["indice_tiempo"]=d.isoformat(); w.writerow(row)
        csv_bytes=buf.getvalue().encode()
        class R:
            def __init__(self,url,content): self.url,self.content,self.history=url,content,[]
            def raise_for_status(self): pass
        class H:
            @staticmethod
            def get(url,**kw):
                return R(url,idx if "apis.datos.gob.ar" in url else csv_bytes)
        return H
    def test_one_source_one_month_behind_waits_inside_grace(self):
        for lag in ((date(2026,9,1),date(2026,10,1)),(date(2026,10,1),date(2026,9,1))):
            r=source_report("2026-12",http=self._http(*lag),today=date(2026,12,10))
            self.assertEqual(r["status"],"awaiting_source_sync")
            self.assertFalse(r["writes_to_supabase"])
    def test_out_of_sync_fails_after_grace(self):
        with self.assertRaises(ValueError):
            source_report("2026-12",http=self._http(date(2026,9,1),date(2026,10,1)),today=date(2026,12,21))
    def test_out_of_sync_by_more_than_one_month_fails(self):
        with self.assertRaises(ValueError):
            source_report("2026-12",http=self._http(date(2026,8,1),date(2026,10,1)),today=date(2026,12,10))
    def test_both_sources_ready(self):
        r=source_report("2026-12",http=self._http(date(2026,10,1),date(2026,10,1)),today=date(2026,12,10))
        self.assertEqual(r["status"],"source_ready")
    def test_start_cutoff(self):
        self.assertEqual(START,date(2026,10,1))
if __name__=="__main__":unittest.main()

class TestIndecFirst(unittest.TestCase):
    """El Excel del INDEC manda cuando ya trae el mes; si no, la copia de datos.gob.ar."""
    def _fake(self, indec_last):
        import scripts.ec021_isac_monthly as m
        months=[date(2024+i//12,i%12+1,1) for i in range(36)]
        months=[d for d in months if d<=indec_last]
        idx={d:Decimal(100+i) for i,d in enumerate(months)}
        inp={d:{f:Decimal(100+i) for f in FIELDS} for i,d in enumerate(months)}
        return m,idx,inp
    def test_indec_used_when_it_has_target(self):
        m,idx,inp=self._fake(date(2026,10,1))
        orig=(m.fetch_xls,m.parse_xls)
        m.fetch_xls=lambda year,http: (b"x","https://www.indec.gob.ar/ftp/cuadros/economia/sh_isac_%d.xls"%year)
        m.parse_xls=lambda content:(idx,inp)
        try:
            r=m.source_report("2026-12",http=None,today=date(2026,12,10))
        finally:
            m.fetch_xls,m.parse_xls=orig
        self.assertEqual(r["status"],"source_ready")
        self.assertEqual(r["source_name"],"indec")
        self.assertEqual(r["source_index_sha"],r["source_inputs_sha"])
        self.assertEqual(r["activity"]["indice"],str(idx[date(2026,10,1)]))
    def test_sha_ignores_months_after_target(self):
        from scripts.ec021_isac_indec_xls import canonical_sha
        m,idx,inp=self._fake(date(2026,10,1))
        a=canonical_sha(idx,inp,date(2026,9,1))
        idx2=dict(idx); idx2[date(2026,10,1)]=Decimal(1)
        self.assertEqual(a,canonical_sha(idx2,inp,date(2026,9,1)))
        self.assertNotEqual(a,canonical_sha(idx,inp,date(2026,10,1)))
    def test_falls_back_to_datos_when_indec_fails(self):
        r=source_report("2026-12",http=TestISACMonthly._http(TestISACMonthly(),date(2026,10,1),date(2026,10,1)),today=date(2026,12,10))
        self.assertEqual(r["source_name"],"datos.gob.ar")
    def test_real_excel_layout_if_present(self):
        import os
        from scripts.ec021_isac_indec_xls import parse_xls
        path=os.environ.get("ISAC_XLS_FIXTURE")
        if not path: self.skipTest("sin archivo local del INDEC")
        idx,inp=parse_xls(open(path,"rb").read())
        self.assertGreaterEqual(len(idx),177); self.assertEqual(set(inp[max(inp)]),set(FIELDS))

class TestAuditSeriesCode(unittest.TestCase):
    def test_indec_source_keeps_the_series_code_the_audit_table_requires(self):
        import scripts.ec021_isac_monthly as m
        months=[date(2024+i//12,i%12+1,1) for i in range(36)]
        months=[d for d in months if d<=date(2026,10,1)]
        idx={d:Decimal(100+i) for i,d in enumerate(months)}
        inp={d:{f:Decimal(100+i) for f in FIELDS} for i,d in enumerate(months)}
        orig=(m.fetch_xls,m.parse_xls)
        m.fetch_xls=lambda year,http:(b"x","https://www.indec.gob.ar/ftp/cuadros/economia/sh_isac_2026.xls")
        m.parse_xls=lambda c:(idx,inp)
        try:
            r=m.source_report("2026-12",http=None,today=date(2026,12,10))
        finally:
            m.fetch_xls,m.parse_xls=orig
        self.assertEqual(r["index_series"],"33.2_ISAC_SIN_EDAD_0_M_23_56")
        self.assertTrue(r["index_url"].startswith("https://www.indec.gob.ar/"))
