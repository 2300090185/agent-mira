"""Fixture-level statistics reported in the research paper.

Usage: python evaluation/analysis/paper_stats.py evaluation/results/<eval>_runs.csv
Wilson 95% CIs, exact McNemar on paired fixture outcomes, cluster bootstrap for the p95 latency ratio.
"""
import csv, math, random, statistics as st, sys
from collections import defaultdict
rows=list(csv.DictReader(open(sys.argv[1])))
def wilson(k,n,z=1.96):
    p=k/n; d=1+z*z/n; c=(p+z*z/(2*n))/d; h=z*math.sqrt(p*(1-p)/n+z*z/(4*n*n))/d; return (c-h)*100,(c+h)*100
def binom_two(b,c):
    n=b+c; k=min(b,c); p=sum(math.comb(n,i) for i in range(k+1))/2**n; return min(1,2*p)
# fixture-level: consistent across reps?
fx=defaultdict(lambda: defaultdict(set))
for r in rows: fx[r['fixture_id']][r['mode']].add((r['success'],r['functional_success']))
incons=[f for f,m in fx.items() if any(len(v)>1 for v in m.values())]
print('fixtures',len(fx),'inconsistent across reps',incons)
def outcome(mode,key):
    return {f:(list(m[mode])[0][0 if key=='success' else 1]=='True') for f,m in fx.items()}
for key in ('success','functional'):
    b=outcome('baseline_o2',key); c=outcome('candidate_o3',key)
    kb=sum(b.values()); kc=sum(c.values()); n=len(b)
    d10=sum(1 for f in b if not b[f] and c[f]); d01=sum(1 for f in b if b[f] and not c[f])
    print(key,'base',kb,n,'%.1f'%(100*kb/n),'CI %.1f-%.1f'%wilson(kb,n),'cand',kc,'%.1f'%(100*kc/n),'CI %.1f-%.1f'%wilson(kc,n),'discordant b-fail/c-pass',d10,'reverse',d01,'McNemar exact p=%.5f'%binom_two(d10,d01))
for split in ('dev','heldout'):
    for mode in ('baseline_o2','candidate_o3'):
        fs={r['fixture_id']:r['success']=='True' for r in rows if r['split']==split and r['mode']==mode}
        k=sum(fs.values());n=len(fs);print(split,mode,k,n,'CI %.1f-%.1f'%wilson(k,n))
# safety critical 50/50 wilson
print('50/50 CI %.1f-%.1f'%wilson(50,50), '0/50 CI %.1f-%.1f'%wilson(0,50))
# latency
lat=defaultdict(list); pair=defaultdict(dict)
for r in rows:
    lat[r['mode']].append(float(r['compute_ms'])); pair[(r['fixture_id'],r['rep'])][r['mode']]=float(r['compute_ms'])
def p95(x):
    x=sorted(x); k=0.95*(len(x)-1); f=math.floor(k); return x[f]+(x[min(f+1,len(x)-1)]-x[f])*(k-f)
for m,v in lat.items(): print(m,'median %.2f p95 %.2f mean %.2f sd %.2f'%(st.median(v),p95(v),st.mean(v),st.stdev(v)))
diffs=[p['candidate_o3']-p['baseline_o2'] for p in pair.values()]
print('paired diff median %.3f mean %.3f'%(st.median(diffs),st.mean(diffs)))
random.seed(66); keys=list(pair); B=5000; rat=[]; md=[]
fixtures=sorted({k[0] for k in keys}); byf=defaultdict(list)
for k in keys: byf[k[0]].append(pair[k])
for _ in range(B):
    s=[random.choice(fixtures) for _ in fixtures]; bb=[];cc=[]
    for f in s:
        for p in byf[f]: bb.append(p['baseline_o2']); cc.append(p['candidate_o3'])
    rat.append(p95(cc)/p95(bb)); md.append(st.median([c-b for b,c in zip(bb,cc)]))
rat.sort(); md.sort()
print('p95 ratio %.3f boot95 %.3f-%.3f'%(p95(lat['candidate_o3'])/p95(lat['baseline_o2']),rat[int(.025*B)],rat[int(.975*B)]))
print('median paired diff boot95 %.3f-%.3f ms'%(md[int(.025*B)],md[int(.975*B)]))
for m in ('baseline_o2','candidate_o3'):
    v=[r for r in rows if r['mode']==m]; print(m,'steps %.2f tools %.2f'%(st.mean(int(r['steps']) for r in v),st.mean(int(r['tool_calls']) for r in v)))
