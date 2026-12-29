import copy
import unittest
import datetime as dt
import scripts.ec021_agro_fob_writer as writer
from scripts.ec021_agro_fob_writer import decide,AgroFOBError,backfill_date,previous_date_query
from scripts.ec021_agro_magyp_fob_reader import SOURCE,CODES

DATE="2026-11-27"
DATA=[
    {"fecha":DATE,"serie":"soja_fob_granel","posicion":"12019000190C","precio_usd_tn":493.0,"circular":"2109","embarque_desde":"2026-11-01","embarque_hasta":"2027-04-01","fuente":SOURCE},
    {"fecha":DATE,"serie":"maiz_fob_granel","posicion":"10059010120A","precio_usd_tn":211.0,"circular":"2109","embarque_desde":"2026-11-01","embarque_hasta":"2026-12-01","fuente":SOURCE},
    {"fecha":DATE,"serie":"trigo_pan_fob_granel","posicion":"10019900110W","precio_usd_tn":220.0,"circular":"2109","embarque_desde":"2026-11-01","embarque_hasta":"2026-11-01","fuente":SOURCE},
    {"fecha":DATE,"serie":"girasol_fob","posicion":"12060090910Y","precio_usd_tn":587.0,"circular":"2109","embarque_desde":"2026-11-01","embarque_hasta":"2026-11-01","fuente":SOURCE},
]


class FOBWriterDecisions(unittest.TestCase):
    def fails(self,batch=None,db=None,last=None,date=DATE):
        with self.assertRaises(AgroFOBError):
            decide(batch if batch is not None else DATA,
                   db if db is not None else [],last,date)
    def test_no_change_exact(self):
        self.assertEqual(decide(DATA,copy.deepcopy(DATA),DATE,DATE),"no_change")
    def test_identical_decimal_formats(self):
        rows=copy.deepcopy(DATA);rows[0]["precio_usd_tn"]="493.00"
        self.assertEqual(decide(DATA,rows,DATE,DATE),"no_change")
    def test_insert_on_next_business_day(self):
        self.assertEqual(decide(DATA,[],"2026-11-26",DATE),"insert")
    def test_insert_after_weekend(self):
        self.assertEqual(decide(DATA,[],"2026-11-24",DATE),"insert")
    def test_source_revision_rejected(self):
        rows=copy.deepcopy(DATA);rows[0]["precio_usd_tn"]=494
        self.fails(db=rows,last=DATE)
    def test_window_revision_rejected(self):
        rows=copy.deepcopy(DATA);rows[0]["embarque_hasta"]="2027-05-01"
        self.fails(db=rows,last=DATE)
    def test_circular_revision_rejected(self):
        rows=copy.deepcopy(DATA);rows[0]["circular"]="2108"
        self.fails(db=rows,last=DATE)
    def test_partial_db_rejected(self):
        self.fails(db=DATA[:3],last=DATE)
    def test_partial_source_rejected(self):
        self.fails(batch=DATA[:3],last="2026-11-26")
    def test_wrong_tariff_rejected(self):
        rows=copy.deepcopy(DATA);rows[0]["posicion"]="12019000299C"
        self.fails(batch=rows,last="2026-11-26")
    def test_wrong_date_rejected(self):
        self.fails(last="2026-11-26",date="2026-11-28")
    def test_source_older_rejected(self):
        self.fails(last="2026-11-28")
    def test_large_gap_rejected(self):
        self.fails(last="2026-11-01")
    def test_unapproved_bootstrap_rejected(self):
        self.fails()
    def test_duplicate_identity_rejected(self):
        rows=copy.deepcopy(DATA);rows[1]["serie"]=rows[0]["serie"]
        self.fails(batch=rows,last="2026-11-26")



class FOBBackfillDate(unittest.TestCase):
    TODAY=dt.date(2026,12,10)
    def test_valid_business_day(self):
        self.assertEqual(backfill_date("2026-12-02",today=self.TODAY),dt.date(2026,12,2))
    def test_rejects_weekend_future_old_and_garbage(self):
        for value in ("2026-12-05","2026-12-11","2026-11-26","02/12/2026","2026-12-02; rm -rf /",""):
            with self.assertRaises(AgroFOBError):
                backfill_date(value,today=self.TODAY)
    def test_ordered_backfill_passes_gap_guard(self):
        last="2026-12-01"
        for day in ("2026-12-02","2026-12-03","2026-12-04","2026-12-09","2026-12-10"):
            batch=[dict(x,fecha=day) for x in DATA]
            self.assertEqual(decide(batch,[],last,day),"insert")
            last=day
    def test_out_of_order_backfill_rejected(self):
        batch=[dict(x,fecha="2026-12-02") for x in DATA]
        with self.assertRaises(AgroFOBError):
            decide(batch,[],"2026-12-03","2026-12-02")
    def test_explicit_date_is_compared_with_the_previous_stored_one(self):
        sql,params=previous_date_query("2026-12-23")
        self.assertTrue(sql.endswith("WHERE fecha < %s"))
        self.assertEqual(params,(dt.date(2026,12,23),))
    def test_daily_run_is_compared_with_the_latest(self):
        sql,params=previous_date_query(None)
        self.assertNotIn("WHERE",sql)
        self.assertEqual(params,())
    def test_gap_is_filled_although_a_newer_edition_is_stored(self):
        # Guardadas: 22/12 y 28/12. Faltan 23 y 24.
        stored=["2026-12-22","2026-12-28"]
        for day in ("2026-12-23","2026-12-24"):
            limit=previous_date_query(day)[1][0].isoformat()
            last=max(x for x in stored if x<limit)
            self.assertEqual(decide([dict(x,fecha=day) for x in DATA],[],last,day),"insert")
            stored.append(day)
    def test_date_without_publication_rejected(self):
        old=writer.fetch_official
        writer.fetch_official=lambda day:{"posts":[]}
        try:
            with self.assertRaises(AgroFOBError):
                writer.fetch_report("2026-12-08")
        finally:
            writer.fetch_official=old


if __name__=="__main__": unittest.main()


class CatchUp(unittest.TestCase):
    TODAY=dt.date(2026,12,28)
    def test_missing_business_days_in_order(self):
        stored={"2026-12-22","2026-12-23","2026-12-24"}
        got=writer.missing_dates(stored,today=self.TODAY,days=7)
        self.assertEqual([d.isoformat() for d in got],["2026-12-21","2026-12-25","2026-12-28"])
    def test_never_before_backfill_start(self):
        got=writer.missing_dates(set(),today=dt.date(2026,12,1),days=60)
        self.assertEqual(got[0],writer.BACKFILL_START)
    def test_skips_only_no_publication(self):
        calls=[]
        def runner(**kw):
            calls.append(kw["date_text"])
            if kw["date_text"]=="2026-12-25":
                raise AgroFOBError(writer.NO_PUBLICATION)
            return {"applied":True}
        import os
        os.environ["EC021_AGRO_FOB_DB_DSN"]="x"
        res=writer.run_catch_up(apply=True,today=self.TODAY,runner=runner,
            reader=lambda dsn:{d.isoformat() for d in writer.missing_dates(set(),today=self.TODAY,days=30)}-{"2026-12-24","2026-12-25"})
        self.assertEqual(res["skipped_no_publication"],["2026-12-25"])
        self.assertEqual(res["inserted"],["2026-12-24"])
    def test_other_error_stops_run(self):
        def runner(**kw):
            raise AgroFOBError("Official API unavailable on both allowed endpoints (URLError)")
        import os
        os.environ["EC021_AGRO_FOB_DB_DSN"]="x"
        res=writer.run_catch_up(apply=True,today=self.TODAY,runner=runner,reader=lambda dsn:set())
        self.assertEqual(res["status"],"stopped")
        self.assertEqual(res["failed_date"],"2026-12-14")
    def test_incomplete_edition_is_reported_not_blocking(self):
        def runner(**kw):
            if kw["date_text"]=="2026-12-15":
                raise AgroFOBError("Incomplete official 4-product / shipment batch")
            return {"applied":kw["date_text"]=="2026-12-16"}
        import os
        os.environ["EC021_AGRO_FOB_DB_DSN"]="x"
        res=writer.run_catch_up(apply=True,today=dt.date(2026,12,16),runner=runner,
            reader=lambda dsn:{"2026-12-14"}|{"2026-12-02","2026-12-03"})
        self.assertEqual(res["status"],"caught_up")
        self.assertEqual(res["skipped_incomplete"],["2026-12-15"])
        self.assertEqual(res["inserted"],["2026-12-16"])

    def test_today_not_yet_published_is_not_an_error(self):
        def runner(**kw):
            raise AgroFOBError("Official API unavailable on both allowed endpoints (JSONDecodeError,HTTPError)")
        import os
        os.environ["EC021_AGRO_FOB_DB_DSN"]="x"
        stored={d.isoformat() for d in writer.missing_dates(set(),today=dt.date(2026,12,29),days=14)}-{"2026-12-29"}
        res=writer.run_catch_up(apply=True,today=dt.date(2026,12,29),runner=runner,reader=lambda dsn:stored)
        self.assertEqual(res["status"],"caught_up")
        self.assertEqual(res["skipped_no_publication"],["2026-12-29"])
    def test_source_down_for_a_past_day_still_stops(self):
        def runner(**kw):
            raise AgroFOBError("Official API unavailable on both allowed endpoints (URLError)")
        import os
        os.environ["EC021_AGRO_FOB_DB_DSN"]="x"
        res=writer.run_catch_up(apply=True,today=dt.date(2026,12,29),runner=runner,reader=lambda dsn:set())
        self.assertEqual(res["status"],"stopped")
