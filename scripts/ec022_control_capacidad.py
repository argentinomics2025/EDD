"""Fail-closed shared capacity check. Values must come from current monitoring."""
import argparse
import json
from datetime import datetime,timezone,timedelta


def assess(usage,quota,growth,batch,measured_at,now=None):
    if any(not isinstance(x,int) or x<0 for x in (usage,quota,growth,batch)) or quota==0:raise ValueError('Missing or invalid capacity figures')
    t=datetime.fromisoformat(measured_at.replace('Z','+00:00'));now=now or datetime.now(timezone.utc)
    if t.tzinfo is None or t>now or now-t>timedelta(hours=24):raise ValueError('Capacity measurement is stale or lacks timezone')
    warning=usage>=400_000_000 or usage+growth>=425_000_000
    stop=usage>=425_000_000 or usage+batch+50_000_000>quota
    return {'usage_bytes':usage,'projected_90d_bytes':usage+growth,'quota_bytes':quota,'batch_bytes':batch,'warning':warning,'stop':stop,'measured_at':t.isoformat()}


def main():
    p=argparse.ArgumentParser();p.add_argument('--usage',type=int,required=True);p.add_argument('--quota',type=int,required=True);p.add_argument('--growth',type=int,required=True);p.add_argument('--batch',type=int,required=True);p.add_argument('--measured-at',required=True);a=p.parse_args()
    try:r=assess(a.usage,a.quota,a.growth,a.batch,a.measured_at)
    except ValueError as e:raise SystemExit(str(e)) from None
    print(json.dumps(r));
    if r['warning']:print('::warning::EC-022 shared capacity warning')
    if r['stop']:raise SystemExit('EC-022 blocked: shared capacity reserve exceeded')

if __name__=='__main__':main()
