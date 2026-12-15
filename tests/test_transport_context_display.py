import unittest
import official_extra_context as extra

class TransportContextDisplayTests(unittest.TestCase):
    def value(self, field, payload):
        return extra.report_rows({field:payload})[0]['value']

    def test_hydro_negative_radius(self):
        v=self.value('hydro_context', {'status':'NO_MAPPED_HYDRO_LINE_WITHIN_500M'})
        self.assertIn('500 m',v)
        self.assertNotIn('1 km',v)
        self.assertIn('not drainage or flood clearance',v)

    def test_unlocated_road(self):
        self.assertIn('no verified address point',self.value('road_context',{'status':'NO_EXACT_LOCATION'}))

    def test_fire_name_date(self):
        v=self.value('historical_fire',{'status':'POINT_INTERSECTION','matches':[{'attributes':{'fire_type':'Bushfire','fire_name':'Lawson Road Fire','ignition_date':1009843200000}}]})
        self.assertIn('Lawson Road Fire (ignition 2002-01-01)',v)
        self.assertIn('not future risk',v)

if __name__=='__main__':
    unittest.main()
