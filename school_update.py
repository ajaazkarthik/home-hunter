"""One-time evidence import, using the project's existing school formula."""
import json,sqlite3,school_metrics as sm
from pathlib import Path
from contextlib import closing
evidence=[
 ('4312','Ringrose Public School',2026,5,449,437),
 ('8385','Greystanes High School',2026,9,550,558),
 ('4060','Cambridge Park Public School',2026,5,433,434),
 ('8516','Cambridge Park High School',2025,9,525,527),
 ('2887','Plumpton Public School',2026,5,440,459),
 ('8514','Plumpton High School',2025,9,545,553),
 ('4622','Claremont Meadows Public School',2026,5,477,467),
 ('8485','Hoxton Park High School',2025,9,537,540),
 ('4669','Jordan Springs Public School',2026,5,462,459),
 ('8580','Cranebrook High School',2026,9,535,533),
 ('8589','Thomas Reddall High School',2026,9,502,493),
 ('4327','Marayong South Public School',2026,5,458,472),
 ('4055','Oxley Park Public School',2026,5,464,459),
 ('4058','Leumeah Public School',2026,5,506,514),
 ('8399','Doonside High School',2025,9,535,532)]
def main():
 file=sm.DIR/'targeted_public_scores.json'
 data=json.loads(file.read_text())
 with closing(sqlite3.connect(sm.DB,timeout=20)) as db,db:
  for code,name,year,g,read,num in evidence:
   t='primary' if g==5 else 'secondary'
   s=json.loads(db.execute('select payload from monitor_school_profiles where code=?',(code,)).fetchone()[0])
   assert s['name']==name and t in s['stages']
   url='https://schoolrank.com.au/school/'+(name+' '+s['suburb']+' nsw').lower().replace(' ','-')
   record=dict(name=name,suburb=s['suburb'],year=year,grade=g,reading=read,numeracy=num,source=url,observed_on='2026-12-14')
   if record not in data:data.append(record)
   if sm.standard_score(s,t)['score']!=None:continue
   for domain,n in [('reading',read),('numeracy',num)]:
    avg=db.execute('select mean from monitor_school_benchmarks where year=? and grade=? and domain=?',(year,g,domain)).fetchone()[0]
    s['naplan'].append(dict(year=year,grade=g,domain=domain,score=n,nsw_mean=avg,difference=round(n-avg,1),benchmark_population='NSW all sectors, all students',source=url,secondary_source='Individual public profile, not independently verified',observed_on=record['observed_on']))
   s['academic_status']='REPORTED_SECONDARY_SOURCE'
   x=sm.standard_score(s,t);assert x['score'] and x['year']==year
   db.execute('update monitor_school_profiles set payload=? where code=?',(json.dumps(s),code))
   assert db.execute('update monitor_school_standard_scores set score=?,assessment_year=?,status=?,payload=? where school_code=? and stage=? and standard_id=? and score is null',(x['score'],year,x['status'],json.dumps(x),code,t,sm.STANDARD_ID)).rowcount==1
   print(code,name,x['score'],url)
 if data!=json.loads(file.read_text()):
  tmp=file.with_suffix('.json.new');tmp.write_text(json.dumps(data,indent=2));tmp.replace(file)
if __name__=='__main__':main()