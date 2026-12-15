import unittest
from property_size import parse_area,text_areas,geometry_area,parcel_candidates
class SizeTests(unittest.TestCase):
 def test_area(self):
  self.assertEqual(parse_area('1,002 m²'),1002)
  self.assertEqual(parse_area('110 sqm'),110)
  self.assertEqual(set(text_areas('Land size: 350 m². Internal area: 110 sqm.')), {('land',350),('floor',110)})
  self.assertEqual(list(text_areas('Large 20 sqm bedroom')),[])
 def test_geometry(self):
  self.assertEqual(geometry_area({'rings':[[[300000,6200000],[300020,6200000],[300020,6200015],[300000,6200015],[300000,6200000]]]}),300)
 def test_scope(self):
  p={'lotidstring':'1//DP100','planlabel':'DP100','planlotarea':350,'planlotareaunits':'Meters'}
  a='12 Test Road, Example'; n={'check':'parcel','summary':{'address':a,'verification':'ADDRESS_POINT_MATCHED__CADASTRE_PARCELS_FOUND','cadastre_parcels':[p]}}
  self.assertEqual(parcel_candidates({'address':a,'notes':[n],'market':{}}),[p])
  self.assertEqual(parcel_candidates({'address':'2/'+a,'notes':[n],'market':{}}),[])
  self.assertEqual(parcel_candidates({'address':a,'notes':[n],'market':{'strata_plan':{'plan':'SP123'}}}),[])
