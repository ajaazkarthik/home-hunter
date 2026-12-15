"""Local stdio MCP for the public NSW planning/terrain cache."""
import contextlib,json,re,sys
import official_site_context as site
import property_size
from listing_facts import address_key

NAME="nsw_property_site_context"
SCHEMA={"name":NAME,"description":"Exact NSW property address: official elevation, gradient, zoning, height, lot size, FSR and heritage. Saves previously unattempted government evidence to local property DB. Not legal clearance.","inputSchema":{"type":"object","properties":{"address":{"type":"string","minLength":5,"maxLength":200},"fetch_missing":{"type":"boolean","default":True}},"required":["address"],"additionalProperties":False},"annotations":{"readOnlyHint":False,"destructiveHint":False,"idempotentHint":True,"openWorldHint":True}}

def lookup(address,fetch_missing=True):
    if not isinstance(address,str) or len(address)>200 or not re.match(r"^(?:unit )?\d",address,re.I) or "," not in address or any(ord(c)<32 for c in address):
        raise ValueError("Exact street address and NSW suburb required, including unit if applicable")
    if type(fetch_missing) is not bool:raise ValueError("fetch_missing must be boolean")
    address=re.sub(r"(?i)(?:,?\s+NSW)?\s+\d{4}$","",address.strip()).strip()
    address=re.sub(r"(?i),?\s+NSW$","",address).strip()
    found=[d for d in property_size.current_review()["dossiers"].values() if address_key(d["address"])==address_key(address)]
    if len(found)>1:raise ValueError("Ambiguous dwelling")
    d=found[0] if found else {"address":address,"notes":[],"availability":"Owner-requested address; availability unverified"}
    site.recovered_points.cache_clear()
    receipt=site.enrich_new([d]) if fetch_missing and site.active(d) else {"status":"CACHE_ONLY" if not fetch_missing else "EXCLUDED_INACTIVE","new_source_documents":0}
    context=site.for_dossier(d)
    import official_extra_context as extra
    extra_receipt=extra.enrich_new([d]) if fetch_missing and site.active(d) else {'status':'CACHE_ONLY'}
    extra_context=extra.for_dossier(d)

    return {"address":d["address"],"availability":d["availability"],"receipt":receipt,"fields":{f:context.get(f,{"status":"NOT_CHECKED"}) for f in site.FIELDS},"display":site.report_rows(context)+extra.report_rows(extra_context),"additional_context":extra_context,"additional_receipt":extra_receipt,"limitation":"Address-point mapping and neighbourhood terrain only, not a survey, title, road level or planning certificate."}

def handle(req):
    if "id" not in req:return None
    method=req.get("method");rid=req["id"];params=req.get("params") or {}
    def ok(x):return {"jsonrpc":"2.0","id":rid,"result":x}
    if method=="initialize":
        offered=params.get("protocolVersion")
        return ok({"protocolVersion":offered if offered in ("2024-11-05","2025-03-26","2025-06-18","2025-11-25") else "2025-11-25","capabilities":{"tools":{}},"serverInfo":{"name":"nsw-property-site-context","version":"1.0.0"}})
    if method=="ping":return ok({})
    if method=="tools/list":
        from property_mcp_tools import TOOLS
        return ok({"tools":TOOLS})
    if method=="tools/call":
        try:
            from property_mcp_tools import invoke
            with contextlib.redirect_stdout(sys.stderr):
                value=invoke(params.get("name"),params.get("arguments",{}))
            return ok({"content":[{"type":"text","text":json.dumps(value,ensure_ascii=False)}],"isError":False})
        except Exception as e:return ok({"content":[{"type":"text","text":str(e)[:500]}],"isError":True})
    return {"jsonrpc":"2.0","id":rid,"error":{"code":-32601,"message":"Method not found"}}

if __name__=="__main__":
    for line in sys.stdin:
        try:
            result=handle(json.loads(line))
            if result is not None:print(json.dumps(result,ensure_ascii=False),flush=True)
        except (ValueError,TypeError):continue
