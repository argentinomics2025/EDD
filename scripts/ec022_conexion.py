"""Validate only the approved direct and session-pooler PostgreSQL targets."""
from psycopg.conninfo import conninfo_to_dict

PROJECT='fvyzacodrrmlxgzhneyt'
POOLER='aws-1-us-east-2.pooler.supabase.com'

def validate_target(dsn,role):
    p=conninfo_to_dict(dsn)
    host=p.get('host')
    expected_user=role+'.'+PROJECT if host==POOLER else role
    if (host not in (POOLER,f'db.{PROJECT}.supabase.co') or p.get('user')!=expected_user
        or p.get('dbname')!='postgres' or p.get('port','5432')!='5432'
        or p.get('sslmode')!='verify-full' or p.get('hostaddr') or p.get('service')):
        raise ValueError('Unexpected production database endpoint or identity')
