import copy
import unittest
from scripts.ec022_ingesta_selectiva import verify_managed_memberships

BASE=[['postgres','ec021_bcra_writer','supabase_admin',True,False,False],['postgres','anon','supabase_admin',True,True,True]]
OBSERVED=[['postgres',r,'supabase_admin',True,False,False] for r in
          ('ec022_escritor_funcion','ec022_ingestor','ec022_lector_aprobaciones','ec022_validador')]

class ManagedMembershipTests(unittest.TestCase):
    def test_exact_observed_grants_and_unchanged_lab(self):
        self.assertEqual(verify_managed_memberships(BASE,BASE+OBSERVED),'managed_admin_grants')
        self.assertEqual(verify_managed_memberships(BASE,BASE),'unchanged')
        self.assertEqual(verify_managed_memberships(BASE,list(reversed(BASE+OBSERVED))),'managed_admin_grants')

    def test_no_preexisting_change_or_broader_or_extra_grant(self):
        variants=[]
        variants.append(BASE[1:]+OBSERVED)
        variants.append(BASE+OBSERVED[:-1])
        variants.append(BASE+OBSERVED+[OBSERVED[0]])
        variants.append(BASE+OBSERVED+[['postgres','other','supabase_admin',True,False,False]])
        for index,replacement in ((2,'postgres'),(3,False),(4,True),(5,True)):
            changed=copy.deepcopy(OBSERVED);changed[0][index]=replacement;variants.append(BASE+changed)
        for after in variants:
            with self.subTest(after=after),self.assertRaises(ValueError):verify_managed_memberships(BASE,after)

    def test_post_provision_allows_only_both_observed_login_memberships(self):
        logins=[['postgres',r,'supabase_admin',True,False,False] for r in ('ec022_ingest_login','ec022_publish_login')]
        self.assertEqual(verify_managed_memberships(BASE,BASE+OBSERVED+logins,allow_logins=True),'managed_admin_grants_with_logins')
        with self.assertRaises(ValueError):verify_managed_memberships(BASE,BASE+OBSERVED+logins)
        with self.assertRaises(ValueError):verify_managed_memberships(BASE,BASE+OBSERVED+logins[:1],allow_logins=True)
        for index,replacement in ((2,'postgres'),(3,False),(4,True),(5,True)):
            changed=copy.deepcopy(logins);changed[0][index]=replacement
            with self.subTest(index=index),self.assertRaises(ValueError):verify_managed_memberships(BASE,BASE+OBSERVED+changed,allow_logins=True)
        with self.assertRaises(ValueError):verify_managed_memberships(BASE,BASE+OBSERVED+logins+[logins[0]],allow_logins=True)

if __name__=='__main__':unittest.main()
