import unittest
from scripts.ec022_conexion import PROJECT,POOLER,validate_target

class PoolerTargetTests(unittest.TestCase):
    def test_each_exclusive_identity(self):
        for role in ('postgres','ec022_ingest_login','ec022_publish_login'):
            with self.subTest(role=role):
                validate_target(f'host={POOLER} port=5432 dbname=postgres user={role}.{PROJECT} sslmode=verify-full',role)
                validate_target(f'host=db.{PROJECT}.supabase.co dbname=postgres user={role} sslmode=verify-full',role)
    def test_rejects_wrong_project_endpoint_identity_and_tls(self):
        base=f'host={POOLER} port=5432 dbname=postgres user=ec022_ingest_login.{PROJECT} sslmode=verify-full'
        bad=[base.replace(PROJECT,'wrongproject'),base.replace(POOLER,'aws-0-us-east-2.pooler.supabase.com'),base.replace('5432','6543'),base.replace('verify-full','require'),base.replace('ec022_ingest_login','postgres'),base+' hostaddr=192.0.2.1',base+' service=other']
        for dsn in bad:
            with self.subTest(dsn=dsn),self.assertRaises(ValueError):validate_target(dsn,'ec022_ingest_login')

if __name__=='__main__':unittest.main()
