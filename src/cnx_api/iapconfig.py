"""Wireless-configuratie vertalen: de running-config van een AOS-8 Instant AP (virtual controller) of van een AOS-8
controller (Mobility Controller / managed device) lezen en tonen wat er in new Central (AOS 10) als profiel moet komen:
Named VLANs, WLAN's, rollen, RADIUS-servers, captive portals, MPSK en RF. Plus de geheimen die je opnieuw moet
invullen, en wat niet vertaald wordt.

Een controller verdeelt een SSID over objecten die naar elkaar verwijzen: ap-group -> wlan virtual-ap ->
wlan ssid-profile + aaa profile -> aaa server-group -> aaa authentication-server. lees_controller volgt die keten en
geeft dezelfde gegevens als lees, zodat vertaal voor beide hetzelfde voorstel maakt.

Leest enkel tekst; bewaart niets. Versleutelde waarden (passphrases, keys) komen nooit in het resultaat.
"""
import datetime
import html
import re

from .taal import _, huidig

MAX_TEKST = 2_000_000
GEHEIM = ("wpa-passphrase", "key", "mpsk-local-passphrase", "virtual-controller-key", "hash-mgmt-user", "mgmt-user",
          "radsec-shared-secret", "shared-key", "password", "passphrase")

# opmode van een IAP -> (beveiliging zoals new Central ze noemt, soort sleutel)
OPMODE = {
    "opensystem": ("Open", ""),
    "enhanced-open": ("Enhanced Open (OWE)", ""),
    "wpa2-psk-aes": ("WPA2-Personal (AES)", "psk"),
    "wpa2-psk-tkip": ("WPA2-Personal (TKIP)", "psk"),
    "wpa-psk-tkip": ("WPA-Personal (TKIP)", "psk"),
    "wpa3-sae-aes": ("WPA3-Personal (SAE)", "psk"),
    "mpsk-local": ("MPSK Local", "mpsk"),
    "mpsk-aes": ("MPSK (RADIUS)", "radius"),
    "wpa2-aes": ("WPA2-Enterprise (AES)", "radius"),
    "wpa3-aes-ccm-128": ("WPA3-Enterprise (CCM 128)", "radius"),
    "wpa3-cnsa": ("WPA3-Enterprise (CNSA, 192-bit)", "radius"),
    "wpa2-ccm": ("WPA2-Enterprise (CCM)", "radius"),
}
# top-level blokken die de vertaler (bewust) niet overneemt, met de reden
NIET = {
    "wired-port-profile": "bekabelde poorten van de AP: in new Central een AP Uplink- of poortprofiel, met de hand",
    "enet0-port-profile": "bekabelde poorten van de AP",
    "enet1-port-profile": "bekabelde poorten van de AP",
    "uplink": "uplink-instellingen van een Instant AP: geen tegenhanger in AOS 10",
    "airgroup": "AirGroup: in new Central apart instellen",
    "airgroupservice": "AirGroup: in new Central apart instellen",
    "clarity": "Clarity: in new Central apart",
    "cluster-security": "beveiliging van het IAP-cluster: geen tegenhanger in AOS 10",
    "ids": "WIDS/WIPS: in new Central apart",
    "hotspot": "Passpoint/Hotspot 2.0 (o.a. Cloud Auth van Classic Central)",
    "web-server": "webinterface van de virtual controller: verdwijnt met AOS 10",
    "syslog-level": "logniveaus van de virtual controller",
    "ip": "DHCP-pool van de virtual controller",
    "wlan captive-portal": "interne captive portal van de virtual controller",
    "allow-new-aps": "toelaten van nieuwe APs in het IAP-cluster",
    "terminal-access": "CLI-toegang op de APs",
    "hash-mgmt-password": "beheerwachtwoord van de virtual controller",
    "hash-mgmt-user": "beheerwachtwoord van de virtual controller",
    "virtual-controller-key": "sleutel van het IAP-cluster",
    "extended-ssid": "meer dan 6 SSID's per radio: in AOS 10 standaard",
    "report-rssi-to-central": "rapportering naar Classic Central",
    "blacklist-time": "blacklist-duur",
    "auth-failure-blacklist-time": "blacklist-duur na mislukte aanmelding",
    "auth-survivability": "auth survivability van de virtual controller",
    "rf-band": "band van de virtual controller",
    "clock": "zomertijd: in new Central volgt de tijdzone uit het adres van de site",
}
# hetzelfde voor een controller (sleutel: de eerste woorden van het blok, zie _rest_mc)
NIET_MC = {
    "interface": "interfaces van de controller: geen tegenhanger, in AOS 10 hangen de APs rechtstreeks aan de switch",
    "interface vlan": "VLAN-interfaces van de controller: geen tegenhanger zonder gateway",
    "ip": "IP-instellingen van de controller",
    "controller-ip": "IP-instellingen van de controller",
    "masterip": "verbinding met de conductor: verdwijnt met AOS 10",
    "netdestination": "aliassen in de ACL-regels: in new Central opnieuw als alias, met de hand",
    "netservice": "services in de ACL-regels: in new Central opnieuw, met de hand",
    "mgmt-user": "beheeraccounts van de controller",
    "lc-cluster": "controllercluster: verdwijnt; in AOS 10 enkel bij gateways",
    "ap system-profile": "AP-systeemprofiel (o.a. LMS-IP): verdwijnt met AOS 10",
    "ap regulatory-domain-profile": "toegelaten kanalen: in new Central in het RF-profiel",
    "ap provisioning-profile": "provisioning van de APs: verdwijnt met AOS 10",
    "ap mesh-radio-profile": "mesh: in new Central apart instellen",
    "ap wired-port-profile": "bekabelde poorten van de AP: in new Central een AP Uplink- of poortprofiel, met de hand",
    "ap wired-ap-profile": "bekabelde poorten van de AP: in new Central een AP Uplink- of poortprofiel, met de hand",
    "ap enet-link-profile": "bekabelde poorten van de AP",
    "ids": "WIDS/WIPS: in new Central apart",
    "airgroup": "AirGroup: in new Central apart instellen",
    "airgroupservice": "AirGroup: in new Central apart instellen",
    "aaa authentication captive-portal": "interne captive portal van de controller: in new Central opnieuw opzetten",
    "aaa authentication-server tacacs": "beheer-authenticatie van de controller",
    "aaa authentication-server ldap": "LDAP-server: in new Central enkel via ClearPass of een andere RADIUS-server",
    "aaa authentication mgmt": "beheer-authenticatie van de controller",
    "aaa user-derivation-rules": "rollen of VLAN's op basis van eigenschappen van de client: in new Central via ClearPass of een rol",
    "aaa derivation-rules": "rollen of VLAN's op basis van eigenschappen van de client: in new Central via ClearPass of een rol",
    "wlan ht-ssid-profile": "802.11n-instellingen: in AOS 10 standaard",
    "wlan he-ssid-profile": "802.11ax-instellingen: in AOS 10 standaard",
    "wlan edca-parameters-profile": "WMM-instellingen: in AOS 10 standaard",
    "wlan hotspot": "Passpoint/Hotspot 2.0: in new Central apart",
    "wlan traffic-management-profile": "verkeersbeheer van de controller",
    "wlan bcn-rpt-req-profile": "802.11k-onderdeel: in het WLAN-profiel van new Central",
    "wlan rrm-ie-profile": "802.11k-onderdeel: in het WLAN-profiel van new Central",
    "wlan handover-trigger-profile": "802.11k-onderdeel: in het WLAN-profiel van new Central",
    "wlan tsm-req-profile": "802.11k-onderdeel: in het WLAN-profiel van new Central",
    "wlan anqp-venue-name-profile": "Passpoint/Hotspot 2.0: in new Central apart",
}
# rollen die AOS 8 zelf meebrengt: niet melden dat ze ontbreken
INGEBOUWD = {"authenticated", "guest", "logon", "stateful-dot1x", "default-via-role", "default-vpn-role", "guest-logon",
             "ap-role", "voice", "sys-ap-role", "sys-switch-role"}
# blokken van een controller die lees_controller zelf verwerkt of die geen melding waard zijn
MC_VERWERKT = {"aaa authentication dot1x", "aaa authentication mac", "aaa server-group", "aaa profile", "aaa rfc-3576-server",
               "aaa bandwidth-contract", "wlan virtual-ap", "wlan ssid-profile", "wlan dot11k-profile", "wlan dot11r-profile",
               "ip access-list", "ap-group", "user-role", "aaa authentication-server radius", "rf dot11a-radio-profile",
               "rf dot11g-radio-profile", "rf arm-profile", "rf dot11-6GHz-radio-profile", "hostname", "country", "ntp", "clock",
               "version", "vlan", "vlan-name", "end", "encrypt", "aaa authentication captive-portal"}
FORWARD_TUNNEL = ("tunnel", "decrypt-tunnel", "split-tunnel")
SOORTEN = ("vc", "controller")


class Fout(ValueError):
    pass


def _woorden(regel):
    """Splitst een regel in woorden, met "tekst tussen aanhalingstekens" als een woord."""
    return [a if a is not None and a != "" else b for a, b in re.findall(r'"([^"]*)"|(\S+)', regel)]


def _blokken(tekst):
    """[(kopregel, [kinderen])]: een regel zonder inspringing begint een blok; ingesprongen regels horen erbij.
    De koppen en uitvoer van een troubleshooting-sessie van Central vallen weg."""
    regels = tekst.replace("\r", "").split("\n")
    start = next((i + 1 for i, r in enumerate(regels) if r.strip().upper().startswith("COMMAND=SHOW RUNNING-CONFIG")), 0)
    blokken = []
    for r in regels[start:]:
        kaal = r.strip()
        if not kaal or kaal == "!" or kaal.startswith("Building Configuration") or _prompt(kaal):
            continue                                   # scheidingstekens en de prompt van een controller
        if kaal.startswith(("#", "===", "Output Time", "Command ", "COMMAND=")):
            if kaal.startswith("=== Troubleshooting session completed"):
                break
            continue
        if r[:1] in (" ", "\t"):
            if blokken:
                blokken[-1][1].append(kaal)
        else:
            blokken.append((kaal, []))
    return blokken


def _prompt(kaal):
    """De prompt van een controller: (naam) #..., (naam) [node] #... of (naam) >... (zonder regex: geen ReDoS)."""
    if not kaal.startswith("(") or ")" not in kaal:
        return False
    rest = kaal[kaal.index(")") + 1:].lstrip()
    if rest.startswith("[") and "]" in rest:
        rest = rest[rest.index("]") + 1:].lstrip()
    return rest[:1] in ("#", ">")


def _geheim(regel):
    w = regel.split()
    return bool(w) and w[0] in GEHEIM


def _int(x):
    try:
        return int(x)
    except (TypeError, ValueError):
        return None


def lees(tekst):
    """De onderdelen van de configuratie als gewone gegevens (zonder geheimen)."""
    tekst = str(tekst or "")
    if len(tekst) > MAX_TEKST:
        raise Fout(_("te veel tekst"))
    c = {"naam": "", "versie": "", "land": "", "ntp": [], "tijdzone": "", "aps": [], "vlan_namen": {}, "vlans": {},
         "rollen": {}, "ssids": {}, "mpsk": {}, "servers": {}, "portals": {}, "arm": [], "radio": {}, "rest": []}
    for kop, kinderen in _blokken(tekst):
        w = _woorden(kop)
        if not w:
            continue
        if w[0] == "version" and len(w) > 1:
            c["versie"] = w[1]
        elif w[0] == "name" and len(w) > 1:
            c["naam"] = " ".join(w[1:])
        elif w[0] == "virtual-controller-country" and len(w) > 1:
            c["land"] = w[1]
        elif w[0] == "ntp-server" and len(w) > 1:
            c["ntp"].append(w[1])
        elif w[:2] == ["clock", "timezone"] and len(w) > 2:
            c["tijdzone"] = " ".join(w[2:])
        elif w[0] == "allowed-ap" and len(w) > 1:
            c["aps"].append(w[1].lower())
        elif w[0] == "vlan-name" and len(w) > 1:
            c["vlan_namen"].setdefault(w[1], None)
        elif w[0] == "vlan" and len(w) > 2 and _int(w[2]) is not None:
            c["vlans"][w[1]] = _int(w[2])
        elif w[:2] == ["wlan", "access-rule"] and len(w) > 2:
            r = {"naam": w[2], "vlan": None, "regels": [], "down": None, "up": None}
            for k in kinderen:
                kw = _woorden(k)
                if kw[0] == "vlan" and len(kw) > 1:
                    r["vlan"] = kw[1]
                elif kw[0] == "rule":
                    r["regels"].append(" ".join(kw[1:]))
                elif kw[:2] == ["bandwidth-limit", "peruser"] and len(kw) > 3:
                    r["down" if kw[2] == "downstream" else "up"] = _int(kw[3])
            c["rollen"][w[2]] = r
        elif w[:2] == ["wlan", "ssid-profile"] and len(w) > 2:
            s = {"profiel": w[2], "aan": True, "essid": w[2], "type": "", "opmode": "", "vlan": "", "servers": [], "banden": [],
                 "zes": False, "verborgen": False, "portal": "", "mpsk": "", "set_vlan": [], "psk": False, "extra": []}
            for k in kinderen:
                kw = _woorden(k)
                if not kw:
                    continue
                if kw[0] in ("enable", "disable"):
                    s["aan"] = kw[0] == "enable"
                elif kw[0] == "essid" and len(kw) > 1:
                    s["essid"] = " ".join(kw[1:])
                elif kw[0] == "type" and len(kw) > 1:
                    s["type"] = kw[1]
                elif kw[0] == "opmode" and len(kw) > 1:
                    s["opmode"] = kw[1]
                elif kw[0] == "vlan" and len(kw) > 1:
                    s["vlan"] = kw[1]
                elif kw[0] == "auth-server" and len(kw) > 1:
                    s["servers"].append(kw[1])
                elif kw[0] == "rf-band" and len(kw) > 1:
                    s["banden"].append(kw[1])
                elif kw[0] == "rf-band-6ghz":
                    s["zes"] = True
                elif kw[0] == "hide-ssid":
                    s["verborgen"] = True
                elif kw[0] == "captive-portal" and len(kw) > 1:
                    s["portal"] = "" if kw[1] == "disable" else " ".join(kw[1:])
                elif kw[0] == "mpsk-local" and len(kw) > 1:
                    s["mpsk"] = kw[1]
                elif kw[0] == "set-vlan":
                    s["set_vlan"].append(" ".join(kw[1:]))
                elif kw[0] == "wpa-passphrase":
                    s["psk"] = True
                elif kw[0] in ("index", "utf8"):
                    continue
                elif not _geheim(k):
                    s["extra"].append(k)
            c["ssids"][w[2]] = s
        elif w[:2] == ["wlan", "mpsk-local"] and len(w) > 2:
            c["mpsk"][w[2]] = [{"naam": kw[1], "rol": kw[3] if len(kw) > 3 else ""}
                               for kw in (_woorden(k) for k in kinderen) if kw[0] == "mpsk-local-passphrase" and len(kw) > 1]
        elif w[:2] == ["wlan", "auth-server"] and len(w) > 2:
            a = {"naam": w[2], "adres": "", "poort": "", "acct": "", "nas_id": "", "coa": False, "coa_poort": "", "radsec": False,
                 "sleutel": False, "timeout": ""}
            for k in kinderen:
                kw = _woorden(k)
                if kw[0] == "ip" and len(kw) > 1:
                    a["adres"] = kw[1]
                elif kw[0] == "port" and len(kw) > 1:
                    a["poort"] = kw[1]
                elif kw[0] == "acctport" and len(kw) > 1:
                    a["acct"] = kw[1]
                elif kw[0] == "nas-id" and len(kw) > 1:
                    a["nas_id"] = kw[1]
                elif kw[0] == "rfc3576":
                    a["coa"] = True
                elif kw[0] == "cppm-rfc3576-port" and len(kw) > 1:
                    a["coa_poort"] = kw[1]
                elif kw[0] == "radsec":
                    a["radsec"] = True
                elif kw[0] == "key":
                    a["sleutel"] = True
                elif kw[0] == "timeout" and len(kw) > 1:
                    a["timeout"] = kw[1]
            c["servers"][w[2]] = a
        elif w[:2] == ["wlan", "external-captive-portal"]:
            naam = w[2] if len(w) > 2 else "default"
            p = {"naam": naam, "server": "", "poort": "", "url": "", "https": False, "redirect": ""}
            for k in kinderen:
                kw = _woorden(k)
                if kw[0] == "server" and len(kw) > 1:
                    p["server"] = kw[1]
                elif kw[0] == "port" and len(kw) > 1:
                    p["poort"] = kw[1]
                elif kw[0] == "url" and len(kw) > 1:
                    p["url"] = kw[1]
                elif kw[0] == "https":
                    p["https"] = True
                elif kw[0] == "redirect-url" and len(kw) > 1:
                    p["redirect"] = kw[1]
            c["portals"][naam] = p
        elif w[0] == "arm":
            c["arm"] = [k for k in kinderen if not _geheim(k)]
        elif w[0] == "rf" and len(w) > 1:
            c["radio"][w[1]] = [k for k in kinderen if not _geheim(k)]
        else:
            c["rest"].append(" ".join(w[:2]) if w[0] == "wlan" else w[0])
    for n in list(c["vlan_namen"]):
        c["vlan_namen"][n] = c["vlans"].get(n)
    return c


def herken(tekst):
    """'vc', 'controller' of '' naargelang de blokken die in de configuratie staan."""
    vc = mc = 0
    for kop, _k in _blokken(str(tekst or "")[:MAX_TEKST]):
        w = _woorden(kop)
        if w[:2] in (["wlan", "access-rule"], ["wlan", "auth-server"]) or (w and w[0] in ("virtual-controller-key", "virtual-controller-country", "allowed-ap")):
            vc += 1
        elif w[:2] in (["wlan", "virtual-ap"], ["aaa", "profile"], ["aaa", "server-group"], ["aaa", "authentication-server"]) or (w and w[0] in ("ap-group", "user-role")):
            mc += 1
    return "vc" if vc > mc else "controller" if mc else ""


def _rest_mc(w):
    for n in (3, 2, 1):
        k = " ".join(w[:n])
        if len(w) >= n and (k in NIET_MC or k in MC_VERWERKT):
            return k
    return " ".join(w[:2]) if w[0] in ("aaa", "ap", "wlan", "rf", "ip", "ids") and len(w) > 1 else w[0]


def _url(url):
    """Een captive-portal-URL in de stukken die vertaal verwacht."""
    m = re.match(r"^(https?)://([^/:]+)(?::(\d+))?(/.*)?$", url or "")
    if not m:
        return {"server": "", "poort": "", "url": url or "", "https": False}
    return {"server": m.group(2), "poort": m.group(3) or "", "url": m.group(4) or "/", "https": m.group(1) == "https"}


def lees_controller(tekst):
    """De configuratie van een AOS-8 controller, in dezelfde vorm als lees (zonder geheimen).
    Elke virtual-ap wordt een SSID; enkel de virtual-aps die in een ap-group staan, zijn actief."""
    tekst = str(tekst or "")
    if len(tekst) > MAX_TEKST:
        raise Fout(_("te veel tekst"))
    c = {"naam": "", "versie": "", "land": "", "ntp": [], "tijdzone": "", "aps": [], "vlan_namen": {}, "vlans": {}, "pools": {},
         "rollen": {}, "ssids": {}, "mpsk": {}, "servers": {}, "portals": {}, "arm": [], "radio": {}, "rest": [], "apgroepen": {},
         "interne_portals": [], "afleiding": []}
    ssidp, aaap, groepen, acls, coa, portals_mc, vaps = {}, {}, {}, {}, set(), {}, {}
    for kop, kinderen in _blokken(tekst):
        w = _woorden(kop)
        if not w:
            continue
        kw_lijst = [kw for kw in (_woorden(k) for k in kinderen) if kw]
        if w[0] == "version" and len(w) > 1:
            c["versie"] = w[1]
        elif w[0] == "hostname" and len(w) > 1:
            c["naam"] = " ".join(w[1:])
        elif w[0] == "country" and len(w) > 1:
            c["land"] = w[1]
        elif w[:2] == ["ntp", "server"] and len(w) > 2:
            c["ntp"].append(w[2])
        elif w[:2] == ["clock", "timezone"] and len(w) > 2:
            c["tijdzone"] = " ".join(w[2:])
        elif w[0] == "vlan-name" and len(w) > 1:
            c["vlan_namen"].setdefault(w[1], None)
        elif w[0] == "vlan" and len(w) > 2:
            if _int(w[2]) is not None:
                c["vlans"][w[1]] = _int(w[2])
            else:
                c["pools"][w[1]] = w[2]                # VLAN-pool: vlan NAAM 20,21 of 20-23
        elif w[:3] == ["ip", "access-list", "session"] and len(w) > 3:
            acls[w[3]] = [" ".join(kw) for kw in kw_lijst]
        elif w[0] == "user-role" and len(w) > 1:
            r = {"naam": w[1], "vlan": None, "regels": [], "acls": [], "down": None, "up": None, "portal": ""}
            for kw in kw_lijst:
                if kw[0] == "access-list" and len(kw) > 2:
                    r["acls"].append(kw[2])
                elif kw[0] == "vlan" and len(kw) > 1:
                    r["vlan"] = kw[1]
                elif kw[0] == "captive-portal" and len(kw) > 1:
                    r["portal"] = kw[1]
            c["rollen"][w[1]] = r
        elif w[:3] == ["aaa", "authentication-server", "radius"] and len(w) > 3:
            a = {"naam": w[3], "adres": "", "poort": "", "acct": "", "nas_id": "", "coa": False, "coa_poort": "", "radsec": False,
                 "sleutel": False, "timeout": ""}
            for kw in kw_lijst:
                if kw[0] == "host" and len(kw) > 1:
                    a["adres"] = kw[1]
                elif kw[0] == "auth-port" and len(kw) > 1:
                    a["poort"] = kw[1]
                elif kw[0] == "acct-port" and len(kw) > 1:
                    a["acct"] = kw[1]
                elif kw[0] == "nas-identifier" and len(kw) > 1:
                    a["nas_id"] = kw[1]
                elif kw[0] == "enable-radsec":
                    a["radsec"] = True
                elif kw[0] == "key":
                    a["sleutel"] = True
                elif kw[0] == "timeout" and len(kw) > 1:
                    a["timeout"] = kw[1]
            c["servers"][w[3]] = a
        elif w[:2] == ["aaa", "rfc-3576-server"] and len(w) > 2:
            coa.add(w[2])
        elif w[:2] == ["aaa", "server-group"] and len(w) > 2:
            groepen[w[2]] = {"servers": [kw[1] for kw in kw_lijst if kw[0] == "auth-server" and len(kw) > 1],
                             "set": [" ".join(kw[1:]) for kw in kw_lijst if kw[0] == "set"]}
        elif w[:2] == ["aaa", "profile"] and len(w) > 2:
            p = {}
            for kw in kw_lijst:
                if len(kw) > 1 and kw[0] in ("authentication-dot1x", "dot1x-default-role", "dot1x-server-group", "initial-role",
                                             "authentication-mac", "mac-default-role", "mac-server-group", "user-derivation-rules"):
                    p[kw[0]] = kw[1]
            aaap[w[2]] = p
        elif w[:3] == ["aaa", "authentication", "captive-portal"] and len(w) > 3:
            p = {"login": "", "redirect": ""}
            for kw in kw_lijst:
                if kw[0] == "login-page" and len(kw) > 1:
                    p["login"] = kw[1]
                elif kw[0] == "welcome-page" and len(kw) > 1:
                    p["redirect"] = kw[1]
            portals_mc[w[3]] = p
        elif w[:2] == ["wlan", "ssid-profile"] and len(w) > 2:
            s = {"essid": w[2], "opmode": "opensystem", "verborgen": False, "psk": False, "aan": True, "extra": []}
            for kw, k in zip(kw_lijst, [k for k in kinderen if k.strip()]):
                if kw[0] == "essid" and len(kw) > 1:
                    s["essid"] = " ".join(kw[1:])
                elif kw[0] == "opmode" and len(kw) > 1:
                    s["opmode"] = kw[1]
                elif kw[0] == "hide-ssid":
                    s["verborgen"] = True
                elif kw[0] == "wpa-passphrase":
                    s["psk"] = True
                elif kw[:2] == ["no", "ssid-enable"]:
                    s["aan"] = False
                elif not _geheim(k):
                    s["extra"].append(k)
            ssidp[w[2]] = s
        elif w[:2] == ["wlan", "virtual-ap"] and len(w) > 2:
            v = {"aan": True, "band": "", "extra": []}
            for kw, k in zip(kw_lijst, [k for k in kinderen if k.strip()]):
                if kw[0] in ("aaa-profile", "ssid-profile", "vlan", "forward-mode") and len(kw) > 1:
                    v[kw[0]] = kw[1]
                elif kw[:2] == ["no", "vap-enable"]:
                    v["aan"] = False
                elif kw[0] == "allowed-band" and len(kw) > 1:
                    v["band"] = kw[1]
                elif kw[0] in ("broadcast-filter", "dot11k-profile", "dot11r-profile", "band-steering"):
                    v["extra"].append(k)
            vaps[w[2]] = v
        elif w[0] == "ap-group" and len(w) > 1:
            c["apgroepen"][w[1]] = {"vaps": [kw[1] for kw in kw_lijst if kw[0] == "virtual-ap" and len(kw) > 1],
                                    "radio": [" ".join(kw) for kw in kw_lijst if kw[0] in ("dot11a-radio-profile", "dot11g-radio-profile", "dot11-6GHz-radio-profile", "arm-profile")]}
        elif w[0] == "rf" and len(w) > 1 and w[1] in ("dot11a-radio-profile", "dot11g-radio-profile", "dot11-6GHz-radio-profile", "arm-profile"):
            c["radio"][" ".join(w[1:3])] = [k for k in kinderen if k.strip() and not _geheim(k)]
        else:
            k = _rest_mc(w)
            if k not in MC_VERWERKT:
                c["rest"].append(k)
    for n in list(c["vlan_namen"]):
        c["vlan_namen"][n] = c["vlans"].get(n)
    for a in c["servers"].values():
        a["coa"] = a["adres"] in coa
    for r in c["rollen"].values():                     # de regels van de rol: de ACL's met hun regels
        if r["acls"] and set(r["acls"]) <= {"allowall", "v6-allowall"}:
            r["regels"] = ["any any match any any any permit"]
        else:
            r["regels"] = [f"{x}: " + "; ".join(acls[x]) if acls.get(x) else x for x in r["acls"]]
    for naam, p in portals_mc.items():                 # extern = de login-page is een volledige URL
        if p["login"].startswith("http"):
            c["portals"][naam] = dict(_url(p["login"]), naam=naam, redirect=p["redirect"])
    in_groep = {v for g in c["apgroepen"].values() for v in g["vaps"]}
    for naam, v in vaps.items():
        sp = ssidp.get(v.get("ssid-profile", ""), {"essid": v.get("ssid-profile", naam), "opmode": "", "verborgen": False, "psk": False, "aan": True, "extra": []})
        ap = aaap.get(v.get("aaa-profile", ""), {})
        servers = []
        for g in (ap.get("dot1x-server-group"), ap.get("mac-server-group")):
            for x in groepen.get(g, {}).get("servers", []) if g else []:
                if x not in servers and x != "Internal":
                    servers.append(x)
        rollen = [(ap[k], w) for k, w in (("initial-role", _("initieel")), ("dot1x-default-role", "802.1X"), ("mac-default-role", "MAC")) if ap.get(k)]
        portal = next((c["rollen"][rn]["portal"] for rn, _w in rollen if rn in c["rollen"] and c["rollen"][rn]["portal"]), "")
        if portal and portal not in c["portals"]:
            c["interne_portals"].append((portal, sp["essid"]))
        set_vlan = [s for g in (ap.get("dot1x-server-group"), ap.get("mac-server-group")) if g for s in groepen.get(g, {}).get("set", [])]
        if ap.get("user-derivation-rules"):
            set_vlan.append("user-derivation-rules " + ap["user-derivation-rules"])
        c["ssids"][naam] = {"profiel": naam, "aan": v["aan"] and sp["aan"] and naam in in_groep, "in_groep": naam in in_groep,
                            "essid": sp["essid"], "type": "guest" if portal else "", "opmode": sp["opmode"], "vlan": v.get("vlan", ""),
                            "servers": servers, "banden": [{"a": "5.0", "g": "2.4"}.get(v["band"], "all")] if v["band"] else [],
                            "zes": False, "verborgen": sp["verborgen"], "portal": f"external profile {portal}" if portal in c["portals"] else "",
                            "mpsk": "", "set_vlan": set_vlan, "psk": sp["psk"], "extra": sp["extra"] + v["extra"],
                            "rollen": rollen, "forward": v.get("forward-mode", "tunnel"),
                            "groep": ap.get("dot1x-server-group") or ap.get("mac-server-group") or ""}
    return c


def _vlan(waarde, namen):
    """(naam, id) van een VLAN zoals het in een SSID of rol staat: een naam of een nummer."""
    if waarde in ("", None):
        return "", None
    if str(waarde).isdigit():
        nr = int(waarde)
        return next((n for n, i in namen.items() if i == nr), ""), nr
    return str(waarde), namen.get(str(waarde))


def _vlan_tekst(waarde, namen):
    naam, nr = _vlan(waarde, namen)
    if naam and nr is not None:
        return f"{naam} ({nr})"
    return naam or (str(nr) if nr is not None else "")


def _alles_toe(regels):
    return regels == ["any any match any any any permit"]


def vertaal(tekst, tijd=None, soort="vc"):
    """Het voorstel voor new Central, als lijsten voor de schermen en het rapport.
    soort: 'vc' (Instant AP, virtual controller) of 'controller' (AOS-8 controller)."""
    soort = soort if soort in SOORTEN else "vc"
    mc = soort == "controller"
    gezien = herken(tekst)
    if gezien and gezien != soort:
        raise Fout(_("Dit lijkt de configuratie van een controller (AOS 8). Kies bovenaan Controller.") if gezien == "controller"
                   else _("Dit lijkt de configuratie van een Instant AP (virtual controller). Kies bovenaan Virtual controller."))
    c = lees_controller(tekst) if mc else lees(tekst)
    if not c["ssids"] and not c["rollen"] and not c["servers"]:
        raise Fout(_("Geen configuratie van een controller gevonden. Plak de uitvoer van show running-config van de controller.") if mc
                   else _("Geen configuratie van een Instant AP gevonden. Plak de uitvoer van show running-config van de virtual controller."))
    namen = {n: i for n, i in c["vlan_namen"].items() if i is not None}
    aan = [s for s in c["ssids"].values() if s["aan"]]
    uit = [s for s in c["ssids"].values() if not s["aan"]]
    let_op, geheimen = [], []

    def let(ernst, tekst):
        let_op.append({"ernst": ernst, "tekst": tekst})

    # rollen in gebruik: bij een IAP de access-rule met de naam van het SSID-profiel, bij een controller de rollen van het
    # aaa profile; en de rollen van MPSK-wachtwoorden
    gebruikt_rollen = {}
    for s in aan:
        if "rollen" in s:
            for rn, hoe in s["rollen"]:
                if rn in c["rollen"]:
                    gebruikt_rollen.setdefault(rn, _("SSID {essid} ({hoe})", essid=s["essid"], hoe=hoe))
                elif rn not in INGEBOUWD:
                    let("warn", _("SSID {essid} gebruikt rol {rol}, maar die rol staat niet in de configuratie.", essid=s["essid"], rol=rn))
        elif s["profiel"] in c["rollen"]:
            gebruikt_rollen[s["profiel"]] = _("SSID {essid}", essid=s["essid"])
    mpsk = []
    for s in aan:
        for m in c["mpsk"].get(s["mpsk"], []) if s["mpsk"] else []:
            rol = c["rollen"].get(m["rol"])
            mpsk.append({"ssid": s["essid"], "wachtwoord": m["naam"], "rol": m["rol"],
                         "vlan": _vlan_tekst(rol["vlan"], namen) if rol and rol["vlan"] else _("{vlan} (van de SSID)", vlan=_vlan_tekst(s["vlan"], namen))})
            if m["rol"]:
                gebruikt_rollen.setdefault(m["rol"], _("MPSK {naam} op {essid}", naam=m["naam"], essid=s["essid"]))
            if m["rol"] and m["rol"] not in c["rollen"]:
                let("warn", _("MPSK-wachtwoord {naam} verwijst naar rol {rol}, maar die rol staat niet in de configuratie.", naam=m["naam"], rol=m["rol"]))
            geheimen.append({"soort": _("MPSK-wachtwoord"), "naam": m["naam"], "waar": _("SSID {essid}, rol {rol}", essid=s["essid"], rol=m["rol"] or "-")})

    # VLAN's: met naam, en zonder naam maar wel gebruikt
    vlans = [{"naam": n, "id": i, "gebruikt": ""} for n, i in sorted(namen.items(), key=lambda x: x[1])]
    zonder = {}
    for s in aan:
        naam, nr = _vlan(s["vlan"], namen)
        if nr is not None and not naam:
            zonder.setdefault(nr, []).append(_("SSID {essid}", essid=s["essid"]))
        elif naam and nr is None and naam not in c.get("pools", {}) and not re.fullmatch(r"\d+([,-]\d+)+", naam):
            let("bad", _("SSID {essid} gebruikt VLAN {naam}, maar daar staat geen nummer bij.", essid=s["essid"], naam=naam))
    for rnaam, waar in gebruikt_rollen.items():
        r = c["rollen"].get(rnaam)
        if r and r["vlan"]:
            naam, nr = _vlan(r["vlan"], namen)
            if nr is not None and not naam:
                zonder.setdefault(nr, []).append(_("rol {rol}", rol=rnaam))
    for v in vlans:
        door = sorted({_("SSID {essid}", essid=s["essid"]) for s in aan if _vlan(s["vlan"], namen)[1] == v["id"]})
        door += sorted({_("rol {rol}", rol=rn) for rn in gebruikt_rollen if c["rollen"].get(rn) and _vlan(c["rollen"][rn]["vlan"], namen)[1] == v["id"]})
        v["gebruikt"] = ", ".join(door)
    for nr, waar in sorted(zonder.items()):
        vlans.append({"naam": "", "id": nr, "gebruikt": ", ".join(waar)})
        let("warn", _("VLAN {nr} wordt gebruikt ({waar}), maar heeft geen naam. Geef het een naam als Named VLAN in new Central, en kijk na dat het op de switchpoorten van de APs staat.",
                      nr=nr, waar=", ".join(waar)))

    # WLAN's
    wlans = []
    for s in sorted(aan, key=lambda x: x["essid"].lower()):
        beveiliging, sleutel = OPMODE.get(s["opmode"], (s["opmode"] or "?", ""))
        if s["opmode"] and s["opmode"] not in OPMODE:
            let("warn", _("SSID {essid}: beveiliging {opmode} kent de toolkit niet; kijk ze na.", essid=s["essid"], opmode=s["opmode"]))
        banden = ", ".join(_band(b) for b in s["banden"]) or "2,4 + 5 GHz"
        if s["zes"]:
            banden += " + 6 GHz"
        rol = c["rollen"].get(s["profiel"])
        extra = []
        if rol and (rol["down"] or rol["up"]):
            extra.append(_("bandbreedte per gebruiker {down}/{up} kbps", down=rol["down"] or "-", up=rol["up"] or "-"))
        for e in s["extra"]:
            if e.split()[0] in ("dtim-period", "broadcast-filter", "a-basic-rates", "g-basic-rates", "dot11k", "dot11v", "dot11r",
                                "max-clients-threshold", "high-efficiency-disable", "rrm-quiet-ie"):
                extra.append(e)
        wlans.append({"profiel": s["profiel"], "essid": s["essid"], "beveiliging": beveiliging, "vlan": _vlan_tekst(s["vlan"], namen),
                      "banden": banden, "verborgen": _("ja") if s["verborgen"] else "", "portal": s["portal"].replace("external profile ", ""),
                      "servers": ", ".join(x for x in s["servers"] if x != "InternalServer"), "mpsk": s["mpsk"],
                      "rol": ", ".join(f"{rn} ({hoe})" for rn, hoe in s["rollen"]) if "rollen" in s else (s["profiel"] if rol else ""),
                      "extra": "; ".join(extra)})
        if mc and s.get("forward") in FORWARD_TUNNEL:
            let("bad", _("SSID {essid} wordt nu getunneld naar de controller (forward-mode {mode}). Zonder gateway in AOS 10 wordt het bridged: het VLAN moet dan op de switchpoort van elke AP staan, of voorzie gateways.",
                         essid=s["essid"], mode=s["forward"]))
        if s["vlan"] in c.get("pools", {}) or re.fullmatch(r"\d+([,-]\d+)+", str(s["vlan"])):
            let("warn", _("SSID {essid} gebruikt een VLAN-pool ({vlan}). Kies in new Central één VLAN of een VLAN-pool per WLAN.", essid=s["essid"],
                          vlan=c.get("pools", {}).get(s["vlan"], s["vlan"])))
        if sleutel == "psk":
            geheimen.append({"soort": _("PSK (wachtwoord)"), "naam": s["essid"], "waar": _("SSID {essid}", essid=s["essid"])})
        if s["set_vlan"] and mc:
            let("warn", _("SSID {essid} kiest een rol of VLAN op basis van eigenschappen van de client ({regel}). Zet dat in new Central via ClearPass (rol of VLAN in het antwoord) of in de rollen van het WLAN-profiel.",
                          essid=s["essid"], regel="; ".join(s["set_vlan"])))
        elif s["set_vlan"]:
            let("warn", _("SSID {essid} zet een VLAN op basis van een eigenschap van de client ({regel}). Kijk na of new Central dat in het WLAN-profiel kan; anders via ClearPass of een rol.",
                          essid=s["essid"], regel="; ".join(s["set_vlan"])))
        if s["type"] == "guest" and s["portal"]:
            let("info", _("SSID {essid} is een gastennetwerk met captive portal {portal}: zet het portal in new Central opnieuw op en kijk de redirect na met een testtoestel.",
                          essid=s["essid"], portal=s["portal"].replace("external profile ", "")))

    # rollen
    rollen = []
    for naam, r in sorted(c["rollen"].items(), key=lambda x: x[0].lower()):
        if naam not in gebruikt_rollen:
            continue
        regels = _("alles toegelaten") if _alles_toe(r["regels"]) else "; ".join(r["regels"])
        if not _alles_toe(r["regels"]):
            let("info", _("Rol {rol} heeft eigen toegangsregels: vertaal ze met de hand naar policies in new Central.", rol=naam))
        rollen.append({"naam": naam, "vlan": _vlan_tekst(r["vlan"], namen), "regels": regels,
                       "bandbreedte": f"{r['down'] or '-'}/{r['up'] or '-'} kbps" if (r["down"] or r["up"]) else "", "gebruikt": gebruikt_rollen[naam]})

    # RADIUS-servers in gebruik
    gebruikt_srv = {}
    for s in aan:
        for x in s["servers"]:
            if x != "InternalServer":
                gebruikt_srv.setdefault(x, []).append(s["essid"])
    servers = []
    for naam, a in sorted(c["servers"].items(), key=lambda x: x[0].lower()):
        if naam not in gebruikt_srv:
            continue
        servers.append({"naam": naam, "adres": a["adres"], "poorten": f"{a['poort'] or '1812'}/{a['acct'] or '1813'}",
                        "coa": (_("ja, poort {poort}", poort=a["coa_poort"]) if a["coa_poort"] else _("ja")) if a["coa"] else "",
                        "nas_id": a["nas_id"], "radsec": _("ja") if a["radsec"] else "", "ssids": ", ".join(gebruikt_srv[naam])})
        if a["sleutel"]:
            geheimen.append({"soort": _("RADIUS-sleutel"), "naam": naam, "waar": a["adres"]})
        if a["adres"] and not re.fullmatch(r"[\d.]+", a["adres"]):
            let("info", _("RADIUS-server {naam} staat als naam ({adres}): de APs moeten die naam via DNS kunnen opzoeken.", naam=naam, adres=a["adres"]))
    for x in sorted(set(gebruikt_srv) - set(c["servers"])):
        let("bad", _("SSID {ssids} gebruikt RADIUS-server {naam}, maar die staat niet in de configuratie.", ssids=", ".join(gebruikt_srv[x]), naam=x))
    if servers:
        nas = sorted({s["nas_id"] for s in servers if s["nas_id"]})
        ap_vlan = next(({"naam": n, "id": i} for n, i in namen.items() if n.lower() in ("ap", "aps", "ap-mgmt", "ap_mgmt", "mgmt-ap")), None)
        vlan_t = f" (VLAN {ap_vlan['naam']} {ap_vlan['id']})" if ap_vlan else ""
        if mc:
            let("bad", _("RADIUS komt nu van de controller. Met AOS 10 zonder gateway stuurt elke AP zelf: zet het AP-beheersubnet{vlan} als Network Device in ClearPass, met hetzelfde shared secret en CoA, voor de eerste AP migreert.",
                         vlan=vlan_t))
        else:
            let("bad", _("RADIUS komt nu van de virtual controller. Met AOS 10 stuurt elke AP zelf: zet het AP-beheersubnet{vlan} als Network Device in ClearPass, met hetzelfde shared secret en CoA, voor de eerste AP migreert.",
                         vlan=vlan_t))
        if nas:
            let("warn", _("De servers gebruiken NAS-ID {nas}. Gebruiken ClearPass-regels die NAS-ID, zet hem dan ook in new Central, of pas de regels aan.", nas=", ".join(nas)))
    niet_gebruikt_srv = sorted(set(c["servers"]) - set(gebruikt_srv))

    # captive portals in gebruik
    portals = []
    for s in aan:
        p_naam = s["portal"].replace("external profile ", "") if s["portal"].startswith("external") else ""
        p = c["portals"].get(p_naam)
        if p:
            portals.append({"naam": p["naam"], "url": f"{'https' if p['https'] else 'http'}://{p['server']}{':' + p['poort'] if p['poort'] not in ('', '80', '443') else ''}{p['url']}",
                            "redirect": p["redirect"], "ssid": s["essid"]})

    # RF
    rf = [{"onderdeel": "ARM", "instellingen": "; ".join(c["arm"])}] if c["arm"] else []
    rf_naam = {"dot11g-radio-profile": "2,4 GHz", "dot11a-radio-profile": "5 GHz", "dot11-6GHz-radio-profile": "6 GHz", "arm-profile": "ARM"}
    rf += [{"onderdeel": rf_naam.get(k.split(" ")[0], k.split(" ")[0]) + (f" ({k.split(' ', 1)[1]})" if " " in k else ""), "instellingen": "; ".join(v)}
           for k, v in c["radio"].items()]

    # AP-groepen (controller): elke groep is een kandidaat voor een site of een groep in new Central
    essid_van = {n: x["essid"] for n, x in c["ssids"].items()}
    apgroepen = [{"naam": n, "ssids": ", ".join(essid_van.get(v, v) for v in g["vaps"]), "radio": "; ".join(g["radio"])}
                 for n, g in sorted(c.get("apgroepen", {}).items(), key=lambda x: x[0].lower())]
    if len(apgroepen) > 1:
        let("info", _("De controller heeft {n} AP-groepen. Elke groep met andere SSID's of radio-instellingen wordt in new Central een eigen site of groep met eigen profielen.",
                      n=len(apgroepen)))

    # niet vertaald
    rest = sorted(set(c["rest"]))
    redenen = NIET_MC if mc else NIET
    niet = [{"wat": r, "reden": _(redenen[r]) if r in redenen else _("geen tegenhanger in de vertaler; kijk na of het nodig is")} for r in rest]
    niet += [{"wat": _("SSID {essid} (uitgeschakeld)", essid=s["essid"]),
              "reden": _("virtual-ap {vap} staat in geen enkele AP-groep", vap=s["profiel"]) if mc and not s.get("in_groep") else _("staat uit in AOS 8")} for s in uit]
    for portal, essid in c.get("interne_portals", []):
        niet.append({"wat": _("captive portal {naam}", naam=portal), "reden": _(NIET_MC["aaa authentication captive-portal"])})
        let("warn", _("SSID {essid} gebruikt de interne captive portal {naam} van de controller. Die verdwijnt: zet in new Central een captive portal op (bv. ClearPass Guest of Cloud Guest).",
                      essid=essid, naam=portal))
    niet += [{"wat": _("RADIUS-server {naam}", naam=n), "reden": _("geen actieve SSID gebruikt hem")} for n in niet_gebruikt_srv]
    gebruikt_portals = {p["naam"] for p in portals}
    niet += [{"wat": _("captive portal {naam}", naam=n), "reden": _("geen actieve SSID gebruikt hem")} for n in sorted(set(c["portals"]) - gebruikt_portals)]
    niet += [{"wat": _("rol {rol}", rol=n), "reden": _("geen actieve SSID of MPSK gebruikt hem")} for n in sorted(set(c["rollen"]) - set(gebruikt_rollen))]
    if any(r.startswith("hotspot") for r in rest) or any("#guest#" in n for n in niet_gebruikt_srv):
        let("info", _("Cloud Guest en Cloud Auth van Classic Central (servers met #guest#, het Passpoint-profiel) staan in de configuratie maar worden niet gebruikt: niet overnemen."))

    algemeen = {"naam": c["naam"], "versie": c["versie"], "land": c["land"], "ntp": ", ".join(c["ntp"]), "tijdzone": c["tijdzone"],
                "aps": len(c["aps"]), "ap_macs": c["aps"], "soort": soort, "apgroepen": len(apgroepen)}
    cnx = _cnx_plan(c, aan, namen, mc, servers, portals,
                    next(({"naam": n, "id": i} for n, i in namen.items() if n.lower() in ("ap", "aps", "ap-mgmt", "ap_mgmt", "mgmt-ap")), None))
    volgorde = {"bad": 0, "warn": 1, "info": 2}
    let_op.sort(key=lambda x: volgorde[x["ernst"]])
    return {"algemeen": algemeen, "wlans": wlans, "vlans": vlans, "rollen": rollen, "servers": servers, "portals": portals,
            "mpsk": mpsk, "rf": rf, "apgroepen": apgroepen, "geheimen": geheimen, "cnx": cnx, "let_op": let_op, "niet": niet, "taal": huidig(),
            "tijd": tijd or datetime.datetime.now().isoformat(timespec="seconds"),
            "samen": {"ssids": len(wlans), "ssids_uit": len(uit), "vlans": len(vlans), "rollen": len(rollen), "servers": len(servers),
                      "geheimen": len(geheimen), "let_op": len(let_op)}}


# beveiliging zoals ze in het WLAN-profiel van new Central heet, met het advies van de VSG
CNX_BEVEILIGING = {
    "opensystem": ("Open", "Overweeg Enhanced Open (OWE) met transition mode voor gasten (VSG)."),
    "enhanced-open": ("Enhanced Open", ""),
    "wpa2-psk-aes": ("WPA2-Personal", ""),
    "wpa2-psk-tkip": ("WPA2-Personal", "TKIP is verouderd: gebruik AES."),
    "wpa-psk-tkip": ("WPA2-Personal", "WPA/TKIP is verouderd: gebruik WPA2 (AES) of WPA3."),
    "wpa3-sae-aes": ("WPA3-Personal", ""),
    "mpsk-local": ("MPSK Local", "MPSK werkt niet samen met SAE (WPA3-Personal)."),
    "mpsk-aes": ("MPSK AES", "De wachtwoorden komen van de RADIUS-server (ClearPass)."),
    "wpa2-aes": ("WPA2-Enterprise", "De VSG raadt WPA3-Enterprise (CCM 128) aan: compatibel met WPA2-clients."),
    "wpa2-ccm": ("WPA2-Enterprise", "De VSG raadt WPA3-Enterprise (CCM 128) aan: compatibel met WPA2-clients."),
    "wpa3-aes-ccm-128": ("WPA3-Enterprise (CCM 128)", ""),
    "wpa3-cnsa": ("WPA3-Enterprise (CNSA)", ""),
}


def _groepnaam(s, mc):
    """Naam voor de Authentication Server Group van een SSID: die van de controller, anders RADIUS-<servers>."""
    servers = [x for x in s["servers"] if x != "InternalServer"]
    if not servers:
        return ""
    if mc and s.get("groep"):
        return s["groep"]
    return "RADIUS-" + "-".join(servers)


def _cnx_plan(c, aan, namen, mc, servers, portals, ap_vlan):
    """Stappenplan om de vertaalde configuratie in new Central (CNX) op te zetten: eerst wat alle SSID's delen, daarna
    per SSID de rollen, het WLAN-profiel, de toewijzing en een test. Volgorde en profielnamen volgens de VSG."""
    CAP = "Campus Access Point"
    stap = lambda titel, pad="", velden=(), tips=(): {"titel": titel, "pad": pad, "velden": [[k, v] for k, v in velden if v not in ("", None)], "tips": [t for t in tips if t]}  # noqa: E731
    srv = {x["naam"]: x for x in servers}
    groepen = {}
    for s in aan:
        g = _groepnaam(s, mc)
        if g:
            groepen.setdefault(g, [x for x in s["servers"] if x != "InternalServer"])
    vlan_ids = {}
    for s in aan:
        naam, nr = _vlan(s["vlan"], namen)
        if nr is not None:
            vlan_ids[nr] = naam
        for rn, _h in s.get("rollen", []) or ([(s["profiel"], "")] if s["profiel"] in c["rollen"] else []):
            r = c["rollen"].get(rn)
            if r and r["vlan"]:
                n2, i2 = _vlan(r["vlan"], namen)
                if i2 is not None:
                    vlan_ids[i2] = n2

    # voorbereiding: een keer, voor alle SSID's samen
    voor = []
    if servers:
        voor.append(stap(_("ClearPass: de APs als Network Device"), "ClearPass > Configuration > Network > Devices",
                         [(_("Subnet"), _("het AP-beheersubnet") + (f" (VLAN {ap_vlan['naam']} {ap_vlan['id']})" if ap_vlan else "")),
                          (_("Shared secret"), _("hetzelfde als nu (zie Geheimen)")), (_("CoA"), _("aan, poort 3799"))],
                         [_("Met AOS 10 stuurt elke AP zelf RADIUS, niet meer de controller. Doe dit voor de eerste AP migreert.")]))
    if vlan_ids:
        voor.append(stap(_("Named VLANs"), "Library > VLANs & Networks > Named VLANs",
                         [(n or _("(geef een naam)"), str(i)) for i, n in sorted(vlan_ids.items())] +
                         [(_("Device Function"), CAP), (_("Scope"), _("Global, of de site als de nummers per site verschillen"))],
                         [_("Elk VLAN moet ook als VLAN-profiel op de switches staan en toegelaten zijn op de switchpoorten van de APs."),
                          _("Een VLAN zonder naam krijgt hier een naam: WLAN's en rollen verwijzen in new Central naar de naam.")]))
        voor.append(stap(_("AP Uplink"), "Library > Interfaces > AP Uplink",
                         [(_("Modus"), "trunk"), (_("Native VLAN"), _("het AP-beheer-VLAN") + (f" ({ap_vlan['id']})" if ap_vlan else "")),
                          (_("Toegelaten VLAN's"), ", ".join(str(i) for i in sorted(vlan_ids))), (_("Device Function"), CAP), (_("Scope"), "Global")],
                         [_("Moet overeenkomen met de rol ARUBA-AP (Device Identity) op de access switches.")]))
    for naam, x in sorted(srv.items()):
        voor.append(stap(_("Authentication Server {naam}", naam=naam), "Library > Security > Authentication Server",
                         [(_("Naam"), naam), (_("Type"), "RADIUS with CoA"), (_("Adres"), x["adres"]), (_("Poorten (auth/acct)"), x["poorten"]),
                          (_("Shared secret"), _("opnieuw invullen (zie Geheimen)")), (_("NAS-ID"), x["nas_id"]), ("RadSec", x["radsec"]),
                          (_("Device Function"), CAP), (_("Scope"), "Global")],
                         [_("De naam {adres} moet via DNS op te zoeken zijn vanaf de APs.", adres=x["adres"]) if x["adres"] and not re.fullmatch(r"[\d.]+", x["adres"]) else ""]))
    for g, leden in sorted(groepen.items()):
        voor.append(stap(_("Authentication Server Group {naam}", naam=g), "Library > Security > Authentication Server Group",
                         [(_("Naam"), g), (_("Servers (in volgorde)"), ", ".join(leden)), (_("Device Function"), CAP), (_("Scope"), "Global")]))

    # per SSID
    groep_van = {}
    for gnaam, gr in c.get("apgroepen", {}).items():
        for v in gr["vaps"]:
            groep_van.setdefault(v, []).append(gnaam)
    alle_groepen = set(c.get("apgroepen", {}))
    ssids = []
    for s in sorted(aan, key=lambda x: x["essid"].lower()):
        st = []
        beveiliging, tip_bev = CNX_BEVEILIGING.get(s["opmode"], (OPMODE.get(s["opmode"], (s["opmode"] or "?", ""))[0], ""))
        vlan = _vlan_tekst(s["vlan"], namen)
        groep = _groepnaam(s, mc)
        # rollen: de standaardrol en de rollen die RADIUS of MPSK teruggeeft
        rol_namen = [rn for rn, _h in s.get("rollen", [])] if "rollen" in s else ([s["profiel"]] if s["profiel"] in c["rollen"] else [])
        rol_namen += [m["rol"] for m in c["mpsk"].get(s["mpsk"], [])] if s["mpsk"] else []
        rol_namen = list(dict.fromkeys(r for r in rol_namen if r))
        standaard = next((rn for rn, h in s.get("rollen", []) if h in ("802.1X", "MAC")), None) if "rollen" in s else (s["profiel"] if s["profiel"] in c["rollen"] else None)
        if not standaard:
            standaard = s["essid"].upper().replace(" ", "-") + "-DEFAULT"
        for rn in rol_namen:
            r = c["rollen"].get(rn)
            if not r:
                st.append(stap(_("Rol {rol}", rol=rn), "Library > Roles", [(_("Naam"), rn)],
                               [_("Ingebouwde rol van AOS 8: maak een eigen rol met deze naam, of laat ClearPass een andere rol teruggeven.")]))
                continue
            alles = _alles_toe(r["regels"])
            st.append(stap(_("Rol {rol}", rol=rn), "Library > Roles",
                           [(_("Naam"), rn), ("VLAN", _vlan_tekst(r["vlan"], namen)), (_("Device Function"), CAP), (_("Scope"), _("zoals het WLAN"))],
                           [_("Policy: alles toelaten.") if alles else _("Policy met deze regels, boven Deny All en sys_allow_all: {regels}", regels="; ".join(r["regels"])),
                            _("Een rol zonder policy die ernaar verwijst, wordt niet gepusht: kijk na in Library > Roles > References.")]))
        if not any(rn == standaard for rn in rol_namen):
            st.append(stap(_("Rol {rol}", rol=standaard), "Library > Roles", [(_("Naam"), standaard), (_("Device Function"), CAP)],
                           [_("Eigen standaardrol voor dit WLAN (VSG): anders krijgt de rol de naam van het WLAN en alles toegelaten.")]))
        if s["mpsk"]:
            ww = c["mpsk"].get(s["mpsk"], [])
            st.append(stap(_("MPSK-wachtwoorden"), _("in het WLAN-profiel, onder MPSK"),
                           [(m["naam"], _("rol {rol}", rol=m["rol"] or "-")) for m in ww],
                           [_("De wachtwoorden zelf staan bij Geheimen: zoek ze op en vul ze opnieuw in.")]))
        p_naam = s["portal"].replace("external profile ", "") if s["portal"].startswith("external") else ""
        p = next((x for x in portals if x["naam"] == p_naam and x["ssid"] == s["essid"]), None)
        if p:
            st.append(stap(_("Captive portal {naam}", naam=p["naam"]), _("in het WLAN-profiel: captive portal, extern (pad in de UI nakijken)"),
                           [(_("URL"), p["url"]), (_("Redirect"), p["redirect"])],
                           [_("Captive portals breken soms door versleutelde DNS of VPN op de client (VSG): test met een echt toestel.")]))
        tunnel = mc and s.get("forward") in FORWARD_TUNNEL
        extra = [e for e in s["extra"] if e.split()[0] in ("dtim-period", "broadcast-filter", "a-basic-rates", "g-basic-rates", "dot11k", "dot11v", "dot11r")]
        st.append(stap(_("WLAN {essid}", essid=s["essid"]), "Library > Wireless > WLAN",
                       [(_("Profielnaam"), s["essid"]), ("ESSID", s["essid"]), (_("Beveiliging"), beveiliging),
                        (_("Wachtwoord"), _("opnieuw invullen (zie Geheimen)") if s["psk"] else ""),
                        ("VLAN", (_("Named VLAN {vlan}", vlan=vlan) if vlan else "")),
                        (_("Authentication Server Group"), groep), (_("Standaardrol"), standaard),
                        (_("Forwarding"), _("Bridged") if not tunnel else _("Bridged, of Tunnel met gateways")),
                        (_("Banden"), ", ".join(_band(b) for b in s["banden"]) or "2,4 + 5 GHz"), (_("Verborgen SSID"), _("ja") if s["verborgen"] else ""),
                        (_("Extra uit AOS 8"), "; ".join(extra)), (_("Device Function"), CAP)],
                       [_(tip_bev) if tip_bev else "",
                        _("Roaming Balanced (VSG): basic rates 12/24, broadcast filtering ARP, 802.11k en OKC aan, 802.11r uit."),
                        _("Gebruik nooit een tweede WLAN-profiel met dezelfde ESSID: dat geeft een dubbele SSID op dezelfde AP. Wijk af met een override.")]))
        groepen_ssid = sorted(groep_van.get(s["profiel"], []))
        tips_scope = []
        if mc and groepen_ssid and set(groepen_ssid) != alle_groepen:
            scope = _("Device Group(s) voor AP-groep {groepen}", groepen=", ".join(groepen_ssid))
            tips_scope.append(_("Niet elke AP-groep zendt dit SSID uit: maak per AP-groep een Device Group (of site) en wijs het WLAN alleen daar toe."))
        else:
            scope = _("de site (of Global als elke site het SSID krijgt)")
        if tunnel:
            tips_scope.append(_("Kies je Tunnel met gateways: WLAN en rollen op de Device Group van het gateway-cluster, eigen rollen alleen op de gateways (VSG)."))
        st.append(stap(_("Toewijzen"), _("het WLAN-profiel en de rollen: Assign"),
                       [(_("Scope"), scope), (_("Device Function"), CAP)], tips_scope + [_("Kijk in de Audit Trail dat de push lukt.")]))
        st.append(stap(_("Testen"), "",
                       [(_("Verbinden"), s["essid"]), (_("Verwacht VLAN"), vlan or "-"), (_("Verwachte rol"), standaard)],
                       [_("Kijk in ClearPass Access Tracker dat de aanvraag van de AP komt en de juiste rol of VLAN teruggeeft.") if groep else "",
                        _("Test ook de redirect van het portal.") if p else ""]))
        ssids.append({"essid": s["essid"], "profiel": s["profiel"], "stappen": st})
    return {"voor": voor, "ssids": ssids}


def stappenplan_html(r):
    """Het stappenplan als HTML-pagina om af te drukken of af te vinken."""
    e = lambda x: html.escape(str(x if x is not None else ""))  # noqa: E731
    a, p = r["algemeen"], r["cnx"]

    def blok(st, nr):
        velden = "".join(f"<tr><th>{e(k)}</th><td>{e(v)}</td></tr>" for k, v in st["velden"])
        tips = "".join(f"<li>{e(t)}</li>" for t in st["tips"])
        return (f"<div class='s'><h3><input type='checkbox'> {nr}. {e(st['titel'])}</h3>" + (f"<p class='m'>{e(st['pad'])}</p>" if st["pad"] else "")
                + (f"<table>{velden}</table>" if velden else "") + (f"<ul>{tips}</ul>" if tips else "") + "</div>")
    titel = _("Stappenplan voor new Central") + (f" · {a['naam']}" if a["naam"] else "")
    delen = [f"<h1>{e(titel)}</h1><p class='m'>" + e(_("Profielen volgens de VSG. Eerst de voorbereiding (een keer), daarna per SSID. Kijk paden en velden na in je versie van new Central.")) + "</p>"]
    if p["voor"]:
        delen.append(f"<h2>{e(_('Voorbereiding (een keer)'))}</h2>" + "".join(blok(st, i + 1) for i, st in enumerate(p["voor"])))
    for x in p["ssids"]:
        delen.append(f"<h2>{e(_('SSID {essid}', essid=x['essid']))}</h2>" + "".join(blok(st, i + 1) for i, st in enumerate(x["stappen"])))
    css = ("body{font:13px/1.5 'Segoe UI',system-ui,sans-serif;color:#122033;margin:32px auto;max-width:900px;padding:0 16px}"
           "h1{font-size:22px;margin:0}h2{font-size:17px;margin:28px 0 8px;border-bottom:2px solid #e2e7ee;padding-bottom:4px}"
           "h3{font-size:14px;margin:0 0 4px}.m{color:#5f6c7f;margin:0 0 6px}.s{border:1px solid #e2e7ee;border-radius:10px;padding:10px 14px;margin:8px 0;break-inside:avoid}"
           "table{border-collapse:collapse;margin:4px 0}th,td{text-align:left;padding:2px 12px 2px 0;vertical-align:top}th{color:#5f6c7f;font-weight:500}"
           "ul{margin:6px 0 0;padding-left:18px;color:#5f6c7f}@media print{body{margin:0}}")
    return (f"<!DOCTYPE html><html lang='{huidig()}'><head><meta charset='utf-8'><title>{e(titel)}</title><style>{css}</style></head>"
            f"<body>{''.join(delen)}</body></html>")


def _band(b):
    return {"all": "2,4 + 5 GHz", "5.0": "5 GHz", "2.4": "2,4 GHz"}.get(b, b)


def rapport_html(r):
    """Het voorstel als HTML-pagina om af te drukken of door te geven (bouwplan voor new Central)."""
    e = lambda x: html.escape(str(x if x is not None else ""))  # noqa: E731

    def kop(*namen):
        return [_(n) for n in namen]

    def tabel(koppen, rijen):
        if not rijen:
            return f"<p class='m'>{e(_('Niets.'))}</p>"
        return ("<table><thead><tr>" + "".join(f"<th>{e(k)}</th>" for k in koppen) + "</tr></thead><tbody>"
                + "".join("<tr>" + "".join(f"<td>{e(c)}</td>" for c in rij) + "</tr>" for rij in rijen) + "</tbody></table>")

    a, s = r["algemeen"], r["samen"]
    titel = _("Wireless-configuratie voor new Central") + (f" · {a['naam']}" if a["naam"] else "")
    kleur = {"bad": "#c4312b", "warn": "#a35d06", "info": "#2457d6"}
    if a.get("soort") == "controller":
        bron = _("Vertaald op {tijd} uit de running-config van de controller (AOS {versie}, {n} AP-groepen, land {land}).",
                 tijd=r["tijd"][:16].replace("T", " "), versie=a["versie"] or "?", n=a.get("apgroepen", 0), land=a["land"] or "?")
    else:
        bron = _("Vertaald op {tijd} uit de running-config van de virtual controller (AOS {versie}, {aps} APs, land {land}).",
                 tijd=r["tijd"][:16].replace("T", " "), versie=a["versie"] or "?", aps=a["aps"], land=a["land"] or "?")
    delen = [f"<h1>{e(titel)}</h1><p class='m'>" + e(bron) + "</p>",
             "<div class='t'>" + "".join(f"<div><b>{e(v)}</b><span>{e(k)}</span></div>" for k, v in
                                         zip(kop("SSID's", "Named VLANs", "Rollen", "RADIUS-servers", "Geheimen", "Aandachtspunten"),
                                             [s["ssids"], s["vlans"], s["rollen"], s["servers"], s["geheimen"], s["let_op"]])) + "</div>"]
    if r["let_op"]:
        delen.append(f"<h2>{e(_('Aandachtspunten'))}</h2><ul>" + "".join(
            f"<li style='border-left:3px solid {kleur[x['ernst']]};padding-left:8px;margin:4px 0;list-style:none'>{e(x['tekst'])}</li>" for x in r["let_op"]) + "</ul>")
    delen += [f"<h2>{e(_('WLAN-profielen'))}</h2>",
              tabel(kop("SSID", "Profiel", "Beveiliging", "VLAN", "Banden", "Verborgen", "Captive portal", "RADIUS", "MPSK", "Extra"),
                    [[w["essid"], w["profiel"], w["beveiliging"], w["vlan"], w["banden"], w["verborgen"], w["portal"], w["servers"], w["mpsk"], w["extra"]] for w in r["wlans"]]),
              f"<h2>{e(_('Named VLANs'))}</h2>", tabel(kop("Naam", "VLAN", "Gebruikt door"), [[v["naam"] or _("(geen naam)"), v["id"], v["gebruikt"]] for v in r["vlans"]]),
              f"<h2>{e(_('Rollen'))}</h2>", tabel(kop("Rol", "VLAN", "Regels", "Bandbreedte", "Gebruikt door"),
                                                  [[x["naam"], x["vlan"], x["regels"], x["bandbreedte"], x["gebruikt"]] for x in r["rollen"]]),
              f"<h2>{e(_('MPSK-wachtwoorden'))}</h2>", tabel(kop("SSID", "Wachtwoord", "Rol", "VLAN"), [[m["ssid"], m["wachtwoord"], m["rol"], m["vlan"]] for m in r["mpsk"]]),
              f"<h2>{e(_('RADIUS-servers'))}</h2>", tabel(kop("Naam", "Adres", "Poorten", "CoA", "NAS-ID", "RadSec", "SSID's"),
                                                          [[x["naam"], x["adres"], x["poorten"], x["coa"], x["nas_id"], x["radsec"], x["ssids"]] for x in r["servers"]]),
              f"<h2>{e(_('Captive portals'))}</h2>", tabel(kop("Naam", "URL", "Redirect", "SSID"), [[p["naam"], p["url"], p["redirect"], p["ssid"]] for p in r["portals"]]),
              *([f"<h2>{e(_('AP-groepen'))}</h2>", tabel(kop("AP-groep", "SSID's", "Radio"), [[g["naam"], g["ssids"], g["radio"]] for g in r["apgroepen"]])]
                if r.get("apgroepen") else []),
              f"<h2>{e(_('Radio (RF)'))}</h2>", tabel(kop("Onderdeel", "Instellingen"), [[x["onderdeel"], x["instellingen"]] for x in r["rf"]]),
              f"<h2>{e(_('Geheimen om opnieuw in te vullen'))}</h2><p class='m'>" + e(_("Deze waarden staan versleuteld in de configuratie en komen niet mee. Zoek ze op en vul ze in new Central in.")) + "</p>",
              tabel(kop("Soort", "Naam", "Waar"), [[g["soort"], g["naam"], g["waar"]] for g in r["geheimen"]]),
              f"<h2>{e(_('Niet vertaald'))}</h2>", tabel(kop("Wat", "Reden"), [[n["wat"], n["reden"]] for n in r["niet"]])]
    css = ("body{font:13px/1.5 'Segoe UI',system-ui,sans-serif;color:#122033;margin:32px auto;max-width:1180px;padding:0 16px}"
           "h1{font-size:22px;margin:0}h2{font-size:16px;margin:28px 0 8px}.m{color:#5f6c7f}ul{padding:0}"
           "table{border-collapse:collapse;width:100%;margin:6px 0 14px}th,td{border-bottom:1px solid #e2e7ee;padding:5px 8px;text-align:left;vertical-align:top}"
           "th{font-size:11px;text-transform:uppercase;color:#5f6c7f;background:#f8fafc}"
           ".t{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:10px;margin:16px 0}"
           ".t div{border:1px solid #e2e7ee;border-radius:10px;padding:10px 12px}.t b{display:block;font-size:22px}.t span{color:#5f6c7f;font-size:12px}"
           "@media print{body{margin:0}h2{break-after:avoid}tr{break-inside:avoid}}")
    return (f"<!DOCTYPE html><html lang='{huidig()}'><head><meta charset='utf-8'><title>{e(titel)}</title><style>{css}</style></head>"
            f"<body>{''.join(delen)}</body></html>")
