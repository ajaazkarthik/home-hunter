"""Scenario only, separate from advertised bills and production ranking."""
from decimal import Decimal as D,ROUND_CEILING,ROUND_HALF_UP
import datetime as dt
SOURCE='https://www.revenue.nsw.gov.au/taxes-duties-levies-royalties/transfer-duty/understanding-transfer-duty/calculate-transfer-duty'
FH='https://www.nsw.gov.au/housing-and-construction/buying-and-selling-property/home-buying-assistance/first-home-buyers-assistance-scheme'
FORMULA='https://legislation.nsw.gov.au/view/html/inforce/current/act-1997-123#sec.78A'
def money(n):return float(D(str(n)).quantize(D('.01'),rounding=ROUND_HALF_UP))
def ordinary(v):
 if not 387000<=v<=1290000:raise ValueError('Only verified 2026/27 family-home band supported')
 return D('11602')+D('4.50')*(D(v-387000)/100).to_integral_value(rounding=ROUND_CEILING)
def duty(v):
 n=ordinary(v);f=D(0) if v<=800000 else n-ordinary(800000)*D(1000000-v)/200000 if v<1000000 else n
 return dict(ordinary_aud=money(n),conditional_first_home_aud=money(f),conditional_saving_aud=money(n-f))
def repayment(price,lvr,rate,years=30):
 r=rate/1200;n=years*12
 return round(price*lvr*r/(1-(1+r)**(-n)),2)
def scenarios(x,costs,asof=None):
 asof=asof or dt.date.today()
 q=dict(status='NO_QUALIFIED_PRICE_SCENARIO',assumptions={'as_of':str(asof),'duty_period':'2026-07-01 to 2027-06-30','purchase_price_equals_dutiable_value':True,'first_home_eligibility':'Conditional, not established; higher market value may alter duty','term_years':30,'annual_interest_rates_pct':[6.6,6.7],'loan_to_value_ratios':[.90,.95],'maintenance':'House only: illustrative separate 0.5% of assumed purchase price per year, not building assessment; no strata common-property double count','special_levies':'Unknown, not zero','acquisition':'Conveyancing, inspections, registration, LMI and bank charges not quoted and excluded from subtotal'},sources=[SOURCE,FH,FORMULA,'https://moneysmart.gov.au/home-loans/buying-a-house'],points=0,rows=[])
 if not dt.date(2026,7,1)<=asof<=dt.date(2027,6,30):q['status']='DUTY_RATE_PERIOD_EXPIRED';return q
 lo,hi=x.get('lo'),x.get('hi')
 if x.get('auction') or not x.get('bounded') or type(lo) is not int or type(hi) is not int or not 387000<=lo<=hi<=1000000:return q
 q['status']='CONDITIONAL_SCENARIO'
 attached=bool(x.get('strata')) or x.get('ty')=='townhouse'
 for p in sorted({lo,hi}):
  d=duty(p);reserve=None if attached else money(p*.005/12)
  for lvr in (.90,.95):
   for rate in (6.6,6.7):
    monthly=repayment(p,lvr,rate)
    base=costs.get('conditional_total_range_monthly')
    combined=[money(monthly+v+reserve) for v in base] if not attached and reserve is not None and base and len(base)==2 else None
    q['rows'].append(dict(price_aud=p,lvr=lvr,rate_pct=rate,deposit_aud=money(p*(1-lvr)),loan_aud=money(p*lvr),monthly_pi_aud=monthly,maintenance_reserve_monthly_aud=reserve,stamp_duty=d,deposit_plus_conditional_duty_aud=money(p*(1-lvr)+d['conditional_first_home_aud']),partial_monthly_budget_range_aud=combined,scope='Partial subtotal only; excludes unquoted special levies, fees, utilities and other unresolved charges. Attached property total withheld to avoid shared outgoings double-count.'))
 return q
