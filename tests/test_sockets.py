"""Valida a contagem por /proc com sockets UDP REAIS, criados por nos."""
import os, socket, sys, time
from pathlib import Path
os.environ["QT_QPA_PLATFORM"]="offscreen"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from PySide6.QtWidgets import QApplication
app=QApplication([])
from snowflakecontrol.proxy import udp_socket_count, local_address_count

pid = os.getpid()
fails=[]
def chk(name, got, exp):
    ok = got==exp
    if not ok: fails.append(name)
    print(f"  {'ok  ' if ok else 'FALHA'} {name}: esperado {exp}, obtido {got}")

base = udp_socket_count(pid)
print(f"== baseline do proprio processo de teste: {base} sockets UDP ==")

print("== contagem sem faixa de portas ==")
socks=[]
for n in (1,3,7):
    while len(socks) < n:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.bind(("127.0.0.1",0)); socks.append(s)
    chk(f"{n} sockets abertos", udp_socket_count(pid), base+n)

print("== contagem DENTRO de uma faixa de portas ==")
LO,HI = 41000, 41100
inrange=[]
for n in (1,2,5):
    while len(inrange) < n:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        bound=False
        for port in range(LO+len(inrange), HI):
            try: s.bind(("127.0.0.1",port)); bound=True; break
            except OSError: continue
        if not bound: break
        inrange.append(s)
    chk(f"{n} na faixa {LO}:{HI}", udp_socket_count(pid,(LO,HI)), n)

chk("fora da faixa nao conta", udp_socket_count(pid,(50000,50010)), 0)

print("== fechar libera a contagem ==")
for s in socks: s.close()
for s in inrange: s.close()
time.sleep(0.3)
chk("tudo fechado", udp_socket_count(pid,(LO,HI)), 0)

print("== ipv6 tambem conta ==")
try:
    s6 = socket.socket(socket.AF_INET6, socket.SOCK_DGRAM); s6.bind(("::1",0))
    chk("socket ipv6", udp_socket_count(pid), base+1); s6.close()
except OSError as e:
    print(f"  pulado (sem ipv6 local: {e})")

print("== divisor sockets->clientes ==")
addrs = local_address_count()
print(f"  enderecos locais = {addrs}")
for sockets_abertos, esperado in ((0,0), (addrs,1), (addrs*3,3), (addrs*2+1,2)):
    est = int(round(sockets_abertos/float(addrs)))
    chk(f"{sockets_abertos} sockets -> clientes", est, esperado)

print()
print("FALHAS:", fails if fails else "nenhuma")
sys.exit(1 if fails else 0)
