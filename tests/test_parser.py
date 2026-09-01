"""Valida o contador de clientes com as linhas EXATAS que o snowflake produz.

Formatos confirmados no fonte:
  proxy/lib/snowflake.go:499  log.Printf("Data Channel %s-%d open\n", dc.Label(), dc.ID())
  proxy/lib/snowflake.go:521  log.Printf("Data Channel %s-%d close\n", dc.Label(), dc.ID())
  client/lib/webrtc.go:105    connection.id = "snowflake-" + hex.EncodeToString(buf[:])
  common/event/interface.go   "NAT type: %v" / "In the last %v, there were %v ..."
"""
import os, sys
from pathlib import Path
os.environ["QT_QPA_PLATFORM"]="offscreen"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from PySide6.QtWidgets import QApplication
app=QApplication([])
from snowflakecontrol.config import Config
from snowflakecontrol.proxy import ProxyMonitor

TS = "2026/09/01 04:12:33 "
def dc(hexid, cid, action): return f"{TS}Data Channel snowflake-{hexid}-{cid} {action}"

fails=[]
def case(name, lines, expect, reset=True):
    m = ProxyMonitor(Config())
    if reset: m._open_channels.clear()
    for ln in lines: m._consume(ln, live=True)
    got = m.clients
    ok = got == expect
    if not ok: fails.append(name)
    print(f"  {'ok  ' if ok else 'FALHA'} {name}: esperado {expect}, obtido {got}")
    return m

print("== contagem de clientes ==")
case("1 cliente abre", [dc("a3f2b1c4","0","open")], 1)
case("1 abre e fecha", [dc("a3f2b1c4","0","open"), dc("a3f2b1c4","0","close")], 0)

# o caso critico: 3 clientes distintos, TODOS com dc.ID()==0
case("3 clientes, mesmo dc.ID=0", [
    dc("aaaa1111","0","open"), dc("bbbb2222","0","open"), dc("cccc3333","0","open")], 3)

case("3 abrem, 1 fecha", [
    dc("aaaa1111","0","open"), dc("bbbb2222","0","open"), dc("cccc3333","0","open"),
    dc("bbbb2222","0","close")], 2)

# hex terminando em digitos (regex gulosa poderia errar o ultimo hifen)
case("hex so com digitos", [dc("12345678","0","open"), dc("12345678","0","close")], 0)
case("hex digitos, id 2 digitos", [dc("99999999","12","open")], 1)

case("open duplicado nao conta 2x", [
    dc("aaaa1111","0","open"), dc("aaaa1111","0","open")], 1)
case("close sem open nao fica negativo", [dc("dead0000","0","close")], 0)

print("== reinicio do proxy ==")
m = case("restart deveria zerar", [
    dc("aaaa1111","0","open"), dc("bbbb2222","0","open"),
    f"{TS}Proxy starting",
    dc("cccc3333","0","open")], 1)

print("== NAT ==")
m = ProxyMonitor(Config())
m._consume(f"{TS}NAT type: unrestricted", live=True)
print(f"  {'ok  ' if m.nat=='unrestricted' else 'FALHA'} NAT type simples: {m.nat}")
if m.nat!='unrestricted': fails.append("nat simples")
m._consume(f"{TS}NAT Type measurement: unrestricted -> restricted", live=True)
print(f"  {'ok  ' if m.nat=='restricted' else 'FALHA'} NAT measurement A->B: {m.nat}")
if m.nat!='restricted': fails.append("nat measurement")

print("== resumo periodico ==")
m = ProxyMonitor(Config())
m._consume(f"{TS}In the last 1h0m0s, there were 37 completed successful connections. "
           "Traffic Relayed ↓ 1048576 KB (291.27 KB/s), ↑ 524288 KB (145.64 KB/s).", live=True)
s = m.last_summary
exp = {"connections":37, "in_kb":1048576.0, "out_kb":524288.0}
for k,v in exp.items():
    ok = s.get(k)==v
    if not ok: fails.append(f"summary {k}")
    print(f"  {'ok  ' if ok else 'FALHA'} summary {k}: {s.get(k)}")

print("== unidade MB no resumo (conversao p/ KB) ==")
m = ProxyMonitor(Config())
m._consume(f"{TS}In the last 1h0m0s, there were 5 completed successful connections. "
           "Traffic Relayed ↓ 2 MB (0.57 KB/s), ↑ 1 GB (0.28 KB/s).", live=True)
ok = m.last_summary.get("in_kb")==2048.0 and m.last_summary.get("out_kb")==1048576.0
if not ok: fails.append("summary unidades")
print(f"  {'ok  ' if ok else 'FALHA'} MB/GB -> KB: in={m.last_summary.get('in_kb')} out={m.last_summary.get('out_kb')}")

print()
print("FALHAS:", fails if fails else "nenhuma")
sys.exit(1 if fails else 0)
