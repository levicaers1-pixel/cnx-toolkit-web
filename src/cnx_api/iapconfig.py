"""Wireless-configuratie vertalen: de running-config van een AOS-8 Instant AP (virtual controller) lezen en tonen wat
er in new Central (AOS 10) als profiel moet komen: Named VLANs, WLAN's, rollen, RADIUS-servers, captive portals,
MPSK en RF. Plus de geheimen die je opnieuw moet invullen, en wat niet vertaald wordt.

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
        if not kaal:
            continue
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


def vertaal(tekst, tijd=None):
    """Het voorstel voor new Central, als lijsten voor de schermen en het rapport."""
    c = lees(tekst)
    if not c["ssids"] and not c["rollen"] and not c["servers"]:
        raise Fout(_("Geen configuratie van een Instant AP gevonden. Plak de uitvoer van show running-config van de virtual controller."))
    namen = {n: i for n, i in c["vlan_namen"].items() if i is not None}
    aan = [s for s in c["ssids"].values() if s["aan"]]
    uit = [s for s in c["ssids"].values() if not s["aan"]]
    let_op, geheimen = [], []

    def let(ernst, tekst):
        let_op.append({"ernst": ernst, "tekst": tekst})

    # rollen in gebruik: de access-rule met de naam van het SSID-profiel, en de rollen van MPSK-wachtwoorden
    gebruikt_rollen = {s["profiel"]: _("SSID {essid}", essid=s["essid"]) for s in aan if s["profiel"] in c["rollen"]}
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
        elif naam and nr is None:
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
                      "rol": s["profiel"] if rol else "", "extra": "; ".join(extra)})
        if sleutel == "psk":
            geheimen.append({"soort": _("PSK (wachtwoord)"), "naam": s["essid"], "waar": _("SSID {essid}", essid=s["essid"])})
        if s["set_vlan"]:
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
        let("bad", _("RADIUS komt nu van de virtual controller. Met AOS 10 stuurt elke AP zelf: zet het AP-beheersubnet{vlan} als Network Device in ClearPass, met hetzelfde shared secret en CoA, voor de eerste AP migreert.",
                     vlan=f" (VLAN {ap_vlan['naam']} {ap_vlan['id']})" if ap_vlan else ""))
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
    rf += [{"onderdeel": {"dot11g-radio-profile": "2,4 GHz", "dot11a-radio-profile": "5 GHz"}.get(k, k), "instellingen": "; ".join(v)}
           for k, v in c["radio"].items()]

    # niet vertaald
    rest = sorted(set(c["rest"]))
    niet = [{"wat": r, "reden": _(NIET[r]) if r in NIET else _("geen tegenhanger in de vertaler; kijk na of het nodig is")} for r in rest]
    niet += [{"wat": _("SSID {essid} (uitgeschakeld)", essid=s["essid"]), "reden": _("staat uit in AOS 8")} for s in uit]
    niet += [{"wat": _("RADIUS-server {naam}", naam=n), "reden": _("geen actieve SSID gebruikt hem")} for n in niet_gebruikt_srv]
    gebruikt_portals = {p["naam"] for p in portals}
    niet += [{"wat": _("captive portal {naam}", naam=n), "reden": _("geen actieve SSID gebruikt hem")} for n in sorted(set(c["portals"]) - gebruikt_portals)]
    niet += [{"wat": _("rol {rol}", rol=n), "reden": _("geen actieve SSID of MPSK gebruikt hem")} for n in sorted(set(c["rollen"]) - set(gebruikt_rollen))]
    if any(r.startswith("hotspot") for r in rest) or any("#guest#" in n for n in niet_gebruikt_srv):
        let("info", _("Cloud Guest en Cloud Auth van Classic Central (servers met #guest#, het Passpoint-profiel) staan in de configuratie maar worden niet gebruikt: niet overnemen."))

    algemeen = {"naam": c["naam"], "versie": c["versie"], "land": c["land"], "ntp": ", ".join(c["ntp"]), "tijdzone": c["tijdzone"],
                "aps": len(c["aps"]), "ap_macs": c["aps"]}
    volgorde = {"bad": 0, "warn": 1, "info": 2}
    let_op.sort(key=lambda x: volgorde[x["ernst"]])
    return {"algemeen": algemeen, "wlans": wlans, "vlans": vlans, "rollen": rollen, "servers": servers, "portals": portals,
            "mpsk": mpsk, "rf": rf, "geheimen": geheimen, "let_op": let_op, "niet": niet, "taal": huidig(),
            "tijd": tijd or datetime.datetime.now().isoformat(timespec="seconds"),
            "samen": {"ssids": len(wlans), "ssids_uit": len(uit), "vlans": len(vlans), "rollen": len(rollen), "servers": len(servers),
                      "geheimen": len(geheimen), "let_op": len(let_op)}}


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
    delen = [f"<h1>{e(titel)}</h1><p class='m'>" + e(_("Vertaald op {tijd} uit de running-config van de virtual controller (AOS {versie}, {aps} APs, land {land}).",
                                                       tijd=r["tijd"][:16].replace("T", " "), versie=a["versie"] or "?", aps=a["aps"], land=a["land"] or "?")) + "</p>",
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
