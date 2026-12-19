"""zaqoz: asn trace.

Checks network identifiers, one per line: IPv4, IPv6, CIDR blocks and AS numbers.

>>> check("192.0.2.10")
('ok', 'IPv4, documentation range', '192.0.2.10')
>>> check("010.001.002.003")[:2]
('fix', 'leading zeros in dotted IPv4 are octal to some libraries')
>>> check("fe80::1%eth0")
('fix', 'zone identifiers such as %eth0 are part of link-local IPv6 text', 'fe80::1')
>>> check("10.1.2.3/8")[0]
'fix'
>>> check("AS1.10")
('fix', '4-byte ASN in asdot notation, asplain is 65546', 'AS65546')
>>> check("AS64512")[:2]
('ok', 'private-use ASN')
>>> check("999.1.1.1")[0]
'error'
>>> run([])
2
"""
import ipaddress
import json
import re
import sys

VERSION = "0.3.6"


def classify(ip):
    """Name the range an address belongs to."""
    if ip.is_loopback:
        return "loopback"
    if ip.is_link_local:
        return "link-local"
    if ip.is_multicast:
        return "multicast"
    if ip.is_private:
        return "private or reserved range"
    return "global"


def check_asn(tok):
    m = re.fullmatch(r"(?:AS)?(\d+)(?:\.(\d+))?", tok, re.I)
    if not m:
        return None
    if m.group(2) is not None:
        hi, lo = int(m.group(1)), int(m.group(2))
        if hi > 65535 or lo > 65535:
            return "error", "asdot parts must be at most 65535", tok
        n = hi * 65536 + lo
        return "fix", "4-byte ASN in asdot notation, asplain is %d" % n, "AS%d" % n
    n = int(m.group(1))
    if n > 4294967295:
        return "error", "ASN above 4294967295 does not fit in 32 bits", tok
    if n in (0, 65535, 4294967295) or n == 23456:
        return "warn", "reserved ASN (0, 23456, 65535 or 4294967295)", "AS%d" % n
    if 64512 <= n <= 65534 or 4200000000 <= n <= 4294967294:
        return "ok", "private-use ASN", "AS%d" % n
    if 64496 <= n <= 64511 or 65536 <= n <= 65551:
        return "ok", "documentation ASN", "AS%d" % n
    return "ok", "public ASN", "AS%d" % n


def check(line):
    """Return (status, note, fixed_text) for one identifier."""
    tok = line.strip()
    if re.fullmatch(r"(?:AS)?\d+(?:\.\d+)?", tok, re.I):
        return check_asn(tok)
    if re.fullmatch(r"\d+\.\d+\.\d+\.\d+(/\d+)?", tok) and re.search(r"(^|[./])0\d", tok):
        fixed = re.sub(r"(?<![\d])0+(?=\d)", "", tok)
        return "fix", "leading zeros in dotted IPv4 are octal to some libraries", fixed
    addr, slash, plen = tok.partition("/")
    zone = ""
    if "%" in addr:
        addr, _, zone = addr.partition("%")
    try:
        ip = ipaddress.ip_address(addr)
    except ValueError:
        return "error", "not an IPv4, IPv6, CIDR or AS number", tok
    fam = "IPv%d" % ip.version
    if slash:
        try:
            net = ipaddress.ip_network(tok.partition("%")[0], strict=False)
        except ValueError:
            return "error", "invalid prefix length", tok
        if net.network_address != ip:
            return "fix", "CIDR block has host bits set, network is %s" % net, str(net)
        return "ok", "%s block, %s" % (fam, classify(net.network_address)), str(net)
    if zone:
        return "fix", "zone identifiers such as %%%s are part of link-local IPv6 text" % zone, str(ip)
    if ip.version == 6 and str(ip) != tok.lower():
        return "fix", "IPv6 addresses have several valid textual forms; compressed form is %s" % ip, str(ip)
    label = "documentation range" if ip in ipaddress.ip_network("192.0.2.0/24") or ip in ipaddress.ip_network("2001:db8::/32") else classify(ip)
    return "ok", "%s, %s" % (fam, label), str(ip)


def run(argv):
    """Check the inputs named in argv and return an exit code."""
    quiet = fix = stdin = as_json = False
    files, i = [], 0
    while i < len(argv):
        a = argv[i]
        if a == "--quiet":
            quiet = True
        elif a == "--fix":
            fix = True
        elif a in ("--stdin", "-"):
            stdin = True
        elif a == "--report":
            if i + 1 < len(argv) and argv[i + 1] == "json":
                as_json = True
                i += 1
        elif a.startswith("--"):
            print("zaqoz: unknown flag " + a, file=sys.stderr)
            return 2
        else:
            files.append(a)
        i += 1
    if not files and not stdin:
        print("usage: zaqoz FILE", file=sys.stderr)
        return 2
    try:
        fh = sys.stdin if stdin else open(files[0], encoding="utf-8")
        lines = fh.read().splitlines()
    except (OSError, UnicodeDecodeError):
        print("zaqoz: cannot read " + ("stdin" if stdin else files[0]), file=sys.stderr)
        return 2
    code, out = 0, []
    for n, line in enumerate([l for l in lines if l.strip() and not l.startswith("#")], 1):
        status, note, fixed = check(line)
        out.append(fixed)
        if status != "ok":
            code = 1
        if not quiet:
            print(json.dumps({"record": n, "status": status, "note": note}) if as_json
                  else "zaqoz: record %d: %s - %s" % (n, status, note))
    if fix:
        data = "".join(l + "\n" for l in out)
        if stdin:
            sys.stdout.write(data)
        else:
            with open(files[0] + ".fixed", "w", encoding="utf-8") as f:
                f.write(data)
    return code


if __name__ == "__main__":
    sys.exit(run(sys.argv[1:]))
