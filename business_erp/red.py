"""Selecciona una subred privada local sin consultar servicios de Internet."""
from ipaddress import ip_address,ip_network
import socket
import psutil

PORT=8502
LOCAL=("Prueba en esta PC","127.0.0.1","127.0.0.0/8")
PRIVATE=[ip_network(c) for c in ("10.0.0.0/8","172.16.0.0/12","192.168.0.0/16")]
def interfaces():
    try: info,addresses=psutil.net_if_stats(),psutil.net_if_addrs()
    except (OSError,psutil.Error): return [LOCAL]
    result=[]
    for name,items in addresses.items():
        if name not in info or not info[name].isup: continue
        for addr in items:
            if addr.family!=socket.AF_INET or not addr.netmask: continue
            try: net=ip_network(f"{addr.address}/{addr.netmask}",strict=False)
            except ValueError: continue
            if any(net.subnet_of(p) for p in PRIVATE):
                result.append((name,addr.address,str(net)))
    def order(row):
        name=row[0].lower()
        return (any(i in name for i in ("virtual","vpn","vethernet","vmware","docker","hyper-v","tunnel")),
                not any(i in name for i in ("wi-fi","wifi","wlan","inalámbr")),name)
    return sorted(result,key=order)+[LOCAL]

def url(shift):
    return f'http://{shift["host"]}:{PORT}/j/{shift["code"]}'

def allowed(link,peer,host):
    try:
        net=ip_network(link["network"])
        return (host==f'{link["host"]}:{PORT}' and ip_address(peer) in net
            and ip_address(link["host"]) in net
            and (net.is_loopback or any(net.subnet_of(p) for p in PRIVATE)))
    except (ValueError,TypeError): return False
