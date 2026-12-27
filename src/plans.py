"""Save the --plan output of 266 OS combinations (all devices, each default), without
android, archr and knulli2. No root; writes only OUTDIR and a sparse card128 beside this script.
Run it before and after a change, with the same files in img/, then diff -r the two folders:
    python3 src/plans.py OUTDIR"""
import itertools,subprocess,sys,os
from concurrent.futures import ThreadPoolExecutor
out=sys.argv[1]; os.makedirs(out,exist_ok=True)
D={"g350":["amberelec","arkos","darkos","knulli","mustardos","rocknix"],"rgb30":["arkos","darkos","knulli","rocknix"],"cubexx":["baseos","knulli","mustardos","rocknix"],"r36s":["amberelec","darkos","knulli","rocknix"]}
mx={"g350":6,"rgb30":4,"cubexx":3,"r36s":4}
S=os.path.dirname(os.path.abspath(sys.argv[0])); card=S+"/card128"
open(card,"ab").truncate(128*10**9)
def go(a):
    d,o,df=a
    cmd=[sys.executable,S+"/flash-dualboot.py","--plan","--device",d,"--os",",".join(o),"--default",df]+(["--panel","R36S-V21 2024-12-18 2550"] if d=="r36s" else [])+[card]
    r=subprocess.run(cmd,capture_output=True,text=True)
    open(f"{out}/{d}_{'-'.join(o)}_{df}.txt","w").write(r.stdout+r.stderr); return r.returncode
jobs=[(d,o,df) for d in D for n in range(2,mx[d]+1) for o in itertools.combinations(D[d],n) for df in o]
with ThreadPoolExecutor(8) as p: rc=list(p.map(go,jobs))
print(len(jobs),"plans, failures",sum(map(bool,rc)))
