#!/usr/bin/env python3
"""Optional read-only Domain partner API. Requires owner's valid licensed Bearer token."""
import argparse,datetime,json,os,pathlib,urllib.request,urllib.error
from zoneinfo import ZoneInfo
ROOT=pathlib.Path(__file__).resolve().parent
ENDPOINT="https://api.domain.com.au/v1/listings/residential/_search"
def payload(suburb, dwelling="House", include_house_stretch=False):
 # None means broad state-wide search. Domain's documented 1,000-result cap
 # means it is a DRY-RUN planning request, never a claim of complete coverage.
 if suburb is not None and (not suburb or len(suburb)>70):raise ValueError("Invalid suburb")
 types={"House":["House"],"Townhouse":["Townhouse","Villa","Duplex"],"Apartment":["ApartmentUnitFlat"]}
 if dwelling not in types:raise ValueError("Unknown property type")
 maxima={"House":1000000 if include_house_stretch else 950000,"Townhouse":900000,"Apartment":800000}
 return {"listingType":"Sale","propertyTypes":types[dwelling],"minBedrooms":3,"minBathrooms":2,
         "maxPrice":maxima[dwelling],"locations":[{"state":"NSW","region":"","area":"","suburb":suburb or "",
         "postCode":"","includeSurroundingSuburbs":False}],"pageNumber":1,"pageSize":50}
def get_listings(suburb,token,dwelling,include_house_stretch=False):
 body=json.dumps(payload(suburb,dwelling,include_house_stretch)).encode()
 req=urllib.request.Request(ENDPOINT,data=body,method="POST",
   headers={"Authorization":"Bearer "+token,"Content-Type":"application/json",
            "Accept":"application/json","User-Agent":"NSW First Home Hunter owner-authorized API v1"})
 with urllib.request.urlopen(req,timeout=25) as r:
  results=json.load(r)
 if not isinstance(results,list):raise RuntimeError("Domain API returned non-array")
 out=[]
 for item in results:
  if item.get("type")!="PropertyListing":continue
  listing=item.get("listing") or {}
  detail=listing.get("propertyDetails") or {}
  if (detail.get("bedrooms") or 0)<3 or (detail.get("bathrooms") or 0)<2:continue
  out.append({"id":listing.get("id"),"address":detail.get("displayableAddress"),
     "suburb":detail.get("suburb"),"postcode":detail.get("postcode"),
     "bedrooms":detail.get("bedrooms"),"bathrooms":detail.get("bathrooms"),
     "property_type":detail.get("propertyType"),"advertised_price":(listing.get("priceDetails") or {}).get("displayPrice"),
     "listing_slug":listing.get("listingSlug"),"source":"Domain licensed API",
     "search_tier":dwelling,"tier_price_cap":payload(suburb,dwelling,include_house_stretch)["maxPrice"],
     "price_numeric_not_verified":True,"title_type":"UNKNOWN - exact land title required"})
 return out
def main():
 p=argparse.ArgumentParser()
 p.add_argument("--suburb",action="append")
 p.add_argument("--all-nsw",action="store_true",help="Plan broad NSW property-first search; DRY-RUN ONLY until complete licensed pagination/partitioning is implemented")
 p.add_argument("--type",choices=["House","Townhouse","Apartment","All"],default="House")
 p.add_argument("--house-stretch",action="store_true",help="Optional $1m HOUSE ONLY search")
 p.add_argument("--live",action="store_true",help="Run only if licensed DOMAIN_API_TOKEN is present")
 args=p.parse_args()
 if bool(args.all_nsw)==bool(args.suburb):raise SystemExit("Specify either --all-nsw or --suburb one or more times")
 suburbs=[None] if args.all_nsw else args.suburb
 if len(suburbs)>12:raise SystemExit("Limit one dry-run to 12 suburbs")
 tiers=["House","Townhouse","Apartment"] if args.type=="All" else [args.type]
 if args.all_nsw and args.live:
  raise SystemExit("REFUSED: Domain's 1,000-result limit needs verified licensed pagination and region partitioning before claiming full NSW feed. No request made.")
 if not args.live:
  print(json.dumps({"dry_run":True,"endpoint":ENDPOINT,
    "scope":"NSW state-wide listing-first" if args.all_nsw else "suburb requests",
    "completeness_warning":"State-wide request is an unverified API example only; results capped at 1000 and partner licence needed.",
    "requests":[payload(x,t,args.house_stretch) for x in suburbs for t in tiers]},indent=2))
  return
 token=os.environ.get("DOMAIN_API_TOKEN","")
 if not token:raise SystemExit("DOMAIN_API_TOKEN missing. No request made; no API credentials stored.")
 allresults=[]
 for suburb in args.suburb:
  for tier in tiers:
   try:
    found=get_listings(suburb,token,tier,args.house_stretch)
   except urllib.error.HTTPError as e:
    raise SystemExit("Domain API HTTP "+str(e.code)+" for "+suburb+" / "+tier+" (check access level/quota; no retry)")
   allresults.extend(found)
 out=ROOT/"data"/"domain_results.json"
 out.write_text(json.dumps({"as_of":datetime.datetime.now(ZoneInfo("Australia/Sydney")).isoformat(),
    "source":ENDPOINT,"not_verified":"School, pricing, availability and legal aspects require agent checks","listings":allresults},indent=2)+"\n")
 print("Saved",len(allresults),"licenced API listings; needs due diligence",out)
if __name__=="__main__":main()
