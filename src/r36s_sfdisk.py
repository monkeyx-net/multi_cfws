"""Check the --plan layout of every R36S combination of 2-6 OSes, and every G350 one with andr36oid, with each default, with
sfdisk on sparse 128GB files beside this script. No root. Prints the bad ones and their number:
    python3 src/r36s_sfdisk.py"""
import itertools,subprocess,sys,os,re,json,tempfile
from concurrent.futures import ThreadPoolExecutor
S=os.path.dirname(os.path.abspath(sys.argv[0])); open(S+"/card128","ab").truncate(128*10**9); O=["amberelec","android","archr","darkos","knulli","rocknix"]
PAN="R36S-V21 2024-12-18 2550"
def go(a):
    o,d,dev=a
    r=subprocess.run([sys.executable,S+"/flash-dualboot.py","--plan","--device",dev,"--os",",".join(o),"--default",d,*(["--panel",PAN] if dev=="r36s" else []),S+"/card128"],capture_output=True,text=True)
    if r.returncode: return (o,d,r.stderr[-300:])
    t=r.stdout; sf=t.split("---- sfdisk script\n")[1].split("\n---- ")[0]; gpt="android" in o
    with tempfile.NamedTemporaryFile(dir=S) as f:
        f.truncate(128*10**9)
        q=subprocess.run(["sfdisk","-q",f.name],input=sf,text=True,capture_output=True)
        if q.returncode: return (o,d,q.stderr)
        parts=json.loads(subprocess.run(["sfdisk","-J",f.name],capture_output=True,text=True).stdout)["partitiontable"]["partitions"]
    got={int(p["node"][len(f.name):].lstrip("p")):p["size"] for p in parts}
    lst={int(m[1]) for m in re.finditer(r"^  p(\d+) ",t.split("Partitions on")[1].split("Numbers:")[0],re.M)}
    nums=dict((k,int(x)) for k,x in re.findall(r"(\w+)_N=(\d+)",t))
    if len(set(nums.values()))!=len(nums) or not set(nums.values())<=set(got) or not lst<=set(got): return (o,d,"numbers",lst,sorted(got),nums)
    if "archr" in o and (got[nums["ARC_ROOT"]]<12582912 or got[nums["ARC_BOOT"]]<524288 or nums["ARC_STOR"]!=nums["ARC_ROOT"]+1): return (o,d,"arc sizes")
    if gpt and 2 in got: return (o,d,"p2")
    if "archr" in o and ("sysboot mmc 1:%x any 0x100000 /extlinux"%nums["ARC_BOOT"]) not in t: return (o,d,"branch")
    tr=re.search(r"^Trust:.*from (\S+)",t,re.M); tr=tr[1] if tr else ""
    if gpt and ("load mmc 1:8 ${kernel_addr_r} Image" not in t or nums["AND_ROMS"]!=7 or ("knulli" in o and (nums["KNU_BOOT"],nums["KNU_SHARE"])!=(4,5)) or ("amberelec" in o and nums["AMB_ROMS"]!=3)): return (o,d,"android")
    want=next((n for k,n in ((("archr","ArchR"),("rocknix","ROCKNIX")) if dev=="g350" else (("rocknix","ROCKNIX"),("archr","ArchR"))) if k in o),"")
    if not tr.startswith(want) or bool(tr)!=bool(want): return (o,d,"trust "+tr)
jobs=[(list(o),d,"r36s") for n in range(2,7) for o in itertools.combinations(O,n) for d in o]
jobs+=[(list(o),d,"g350") for n in range(2,7) for o in itertools.combinations(O,n) if "android" in o for d in o]
with ThreadPoolExecutor(8) as p: res=[x for x in p.map(go,jobs) if x]
print(len(jobs),"R36S and G350 android plans; bad:",res[:4],len(res))
