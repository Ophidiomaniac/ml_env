import argparse,json,time,os,statistics
from concurrent.futures import ThreadPoolExecutor,as_completed
import httpx
from ml.coaching import llm
parser=argparse.ArgumentParser(description="Benchmark the local coaching server")
parser.add_argument("--suite",default="/tmp/gambit-bench-suite.json")
parser.add_argument("--output",default="/tmp/gambit-bench-result.json")
parser.add_argument("--workers",type=int,default=8)
args=parser.parse_args()
if args.workers < 1:
 parser.error("--workers must be positive")
with open(args.suite) as source:
 suite=json.load(source)
url=os.environ.get("LLM_BASE_URL","http://llm-server:8000").rstrip("/")+"/v1/chat/completions"
def request(index):
 p=suite[index]; start=time.perf_counter()
 try:
  r=httpx.post(url,json=llm._payload(p["messages"],p["maximum"],p["budget"]),timeout=360)
  r.raise_for_status(); d=r.json(); t=d.get("timings",{}); c=d["choices"][0]
  body=c["message"].get("content") or ""
  return {"index":index,"kind":p["kind"],"wall":round(time.perf_counter()-start,2),"n":t.get("predicted_n",0),"tps":round(t.get("predicted_per_second",0),1),"prompt_ms":round(t.get("prompt_ms",0)),"finish":c.get("finish_reason"),"visible":len(body)}
 except Exception as e: return {"index":index,"kind":p["kind"],"wall":round(time.perf_counter()-start,2),"error":type(e).__name__}
def summarize(rows):
 out={}
 for kind in sorted(set(r["kind"] for r in rows)):
  rr=[r for r in rows if r["kind"]==kind]; times=[r["wall"] for r in rr]
  out[kind]={"count":len(rr),"avg":round(statistics.mean(times),2),"min":min(times),"max":max(times),"errors":sum("error" in r or r.get("finish")!="stop" or not r.get("visible") for r in rr)}
 return out
start=time.perf_counter()
single=[request(i) for i in [0,4,8,12,16]]
print("single",json.dumps(summarize(single)),flush=True)
start=time.perf_counter()
with ThreadPoolExecutor(max_workers=args.workers) as pool: batch=list(pool.map(request,range(20)))
wall=time.perf_counter()-start
result={"single":single,"batch":batch,"batch_wall":round(wall,2),"batch_tokens_per_sec":round(sum(r.get("n",0) for r in batch)/wall,1),"single_summary":summarize(single),"batch_summary":summarize(batch)}
print("RESULT",json.dumps({k:v for k,v in result.items() if k not in ("single","batch")}),flush=True)
with open(args.output,"w") as output:
 json.dump(result,output)
