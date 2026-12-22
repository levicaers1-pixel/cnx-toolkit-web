"""De device function van bestaande toestellen in new Central wijzigen. Eerst een plan (leest enkel), dan uitvoeren.

  GET  /network-monitoring/v1/device-inventory                       toestellen met hun huidige device function
  GET  /network-config/v1alpha1/config-assignments?scope-id=..       profielen per scope en device function
  POST /network-config/v1alpha1/persona-assignment/{device-function} {"device-function", "device-id": [serial]}, 50 per keer

Volgens developer.arubanetworks.com/new-central-config (december 2026). In de UI van Central is de knop na het
onboarden uitgeschakeld; volgens HPE kan het daarna via deze API. De referentie zegt niet wat er met de bestaande
config gebeurt. Profielen en lokale overrides horen in Central bij een device function: het plan toont daarom wat enkel
voor de oude functie is ingesteld. Te bevestigen in een lab.
"""
import time

from . import alias_api as cx
from . import configapi, monitor
from .apafwerking import _melding
from .glponboard import FUNCTIES, _functie
from .monitor import ApiFout, Invoer
from .taal import _

MON = "/network-monitoring/v1"
CFG = "/network-config/v1alpha1"
SOORT = {"SWITCH": "SWITCH", "GATEWAY": "GATEWAY", "ACCESS_POINT": "AP"}
MAX_TOESTELLEN = 200
PER_KEER = 50                    # maxItems van device-id
NAKIJKEN = 5                     # zo vaak de inventaris teruglezen: Central werkt ze met vertraging bij
PAUZE = 5
slaap = time.sleep               # vervangbaar in de tests
# Lokale profielen die het toestel het eerst mist: hostname, beheer, VLAN's, IP's en poorten
LOKAAL = {"system-info", "mgmt-interfaces", "vlan-interfaces", "local-management", "aliases", "layer2-vlan", "sw-port-profiles",
          "interface-profiles"}


def _code(tekst):
    f = _functie(tekst)
    return f if f in FUNCTIES else ""


def _inventaris():
    """Een rij per scope: de leden van een stack delen hun scope en krijgen samen dezelfde functie."""
    per_scope = {}
    for d in monitor.alles_next(MON + "/device-inventory", {"limit": 1000})["items"]:
        if not isinstance(d, dict) or not d.get("serialNumber") or str(d.get("deviceType") or "").upper() not in SOORT:
            continue
        serial, ruw = str(d["serialNumber"]), str(d.get("deviceFunction") or "")
        x = per_scope.setdefault(str(d.get("scopeId") or "") or "serial:" + serial, {
            "serial": serial, "leden": [], "naam": str(d.get("deviceName") or serial), "soort": SOORT[str(d["deviceType"]).upper()],
            "model": str(d.get("model") or ""), "site": str(d.get("siteName") or ""), "groep": str(d.get("deviceGroupName") or ""),
            "scope": str(d.get("scopeId") or ""), "functie": _code(ruw), "functie_ruw": "" if ruw == "-" else ruw,
            "status": str(d.get("status") or "")})
        x["leden"].append(serial)
    return sorted(per_scope.values(), key=lambda x: x["naam"].lower())


def toestellen():
    return {"items": _inventaris()}


def _toewijzingen(scope_id, cache):
    """{(profieltype, instantie, device function)} op precies deze scope."""
    if scope_id not in cache:
        lst = (configapi._haal_of_leeg(f"{CFG}/config-assignments", {"scope-id": scope_id}) or {}).get("config-assignment") or []
        cache[scope_id] = {(str(x.get("profile-type") or ""), str(x.get("profile-instance") or ""), str(x.get("device-function") or "ALL"))
                           for x in lst if isinstance(x, dict) and x.get("scope-id") in (None, "", scope_id)}
    return cache[scope_id]


def _gevolgen(d, nieuw, per_type, toe_cache, obj_cache):
    """Wat er voor dit toestel enkel op de oude functie staat: (toewijzingen, lokale objecten, niet gelezen)."""
    site = per_type.get("Site", {}).get(d["site"])
    keten = [("Toestel", {"id": d["scope"], "naam": d["naam"]}), ("Device group", per_type.get("Device group", {}).get(d["groep"])), ("Site", site),
             ("Site collection", per_type.get("Site collection", {}).get((site or {}).get("collectie") or "")),
             ("Global", next(iter(per_type.get("Global", {}).values()), None))]
    alle, fouten = [], []
    for soort, s in keten:
        if s and s.get("id"):
            try:
                alle += [(typ, inst, df, soort) for typ, inst, df in _toewijzingen(s["id"], toe_cache)]
            except ApiFout as e:
                fouten.append(f"config-assignments {soort}: {e.status} {e.melding}"[:200])
    ook = {(typ, inst) for typ, inst, df, _s in alle if df in (nieuw, "ALL")}
    weg = sorted({(typ, inst, soort) for typ, inst, df, soort in alle if df == d["functie"] and (typ, inst) not in ook})
    lokaal = []
    for naam, pad, lijst, sleutel, _enkel in configapi.PROFIELEN:
        if pad in LOKAAL and d["scope"]:
            o = configapi._objecten(pad, lijst, sleutel, d["scope"], d["functie"], obj_cache, naam)
            if "__fout__" in o:
                fouten.append(f"{naam}: {o['__fout__']}"[:200])
            else:
                lokaal += [{"profiel": naam, "object": k} for k in o]
    return [{"type": a, "instantie": b, "scope": c} for a, b, c in weg], lokaal, fouten


def plan(items, voortgang=lambda *a: None):
    """items: [{serial, functie}] met de nieuwe device function per toestel. Leest enkel."""
    gevraagd = {}
    for x in items if isinstance(items, list) else []:
        if isinstance(x, dict) and x.get("serial"):
            gevraagd[monitor.serial(x["serial"])] = str(x.get("functie") or "")
    if not gevraagd:
        raise Invoer(_("Kies eerst een of meer toestellen."))
    if len(gevraagd) > MAX_TOESTELLEN:
        raise Invoer(_("Kies hoogstens {n} toestellen per plan.", n=MAX_TOESTELLEN))
    voortgang(0, len(gevraagd) + 1, _("toestellen en scopes lezen"))
    inv = {x["serial"]: x for x in _inventaris()}
    per_type = {}
    for s in configapi.scopes():
        per_type.setdefault(s["type"], {})[s["naam"]] = s
    acties, geweigerd, gelijk, toe_cache, obj_cache = [], [], 0, {}, {}
    for i, (serial, nieuw) in enumerate(gevraagd.items(), 1):
        d = inv.get(serial)
        if d is None:
            geweigerd.append(_("{serial} staat niet in de inventaris van Central", serial=serial))
            continue
        voortgang(i, len(gevraagd) + 1, d["naam"])
        if FUNCTIES.get(nieuw) != d["soort"]:
            geweigerd.append(_("{naam}: device function {f} past niet bij soort {s}", naam=d["naam"], f=nieuw or "-", s=d["soort"]))
        elif d["functie_ruw"].upper().startswith(("AOSS", "AOS-S")):
            geweigerd.append(_("{naam}: AOS-S-switches ({f}) worden niet ondersteund", naam=d["naam"], f=d["functie_ruw"]))
        elif d["functie"] == nieuw:
            gelijk += 1
        else:
            weg, lokaal, fouten = _gevolgen(d, nieuw, per_type, toe_cache, obj_cache) if d["functie"] else ([], [], [])
            acties.append(dict(d, nieuw=nieuw, weg=weg, lokaal=lokaal, fouten=fouten))
    voortgang(1, 1, _("klaar"))
    return {"acties": acties, "geweigerd": geweigerd, "gelijk": gelijk}


def uitvoeren(acties, voortgang=lambda *a: None):
    """Wijst de nieuwe functie toe, hoogstens 50 serienummers per aanvraag, en leest daarna de inventaris terug."""
    totaal, gedaan = len(acties) + 1, 0
    uit = [dict(a, resultaat="") for a in acties]
    per = {}
    for a in uit:
        per.setdefault(a["nieuw"], []).append(a)
    for f, lijst in per.items():
        delen, vol = [[]], 0
        for a in lijst:                                       # de leden van een stack blijven samen
            if vol and vol + len(a["leden"]) > PER_KEER:
                delen.append([])
                vol = 0
            delen[-1].append(a)
            vol += len(a["leden"])
        for deel in delen:
            voortgang(gedaan, totaal, _("device function {f} toewijzen", f=f))
            try:
                r = cx.api("POST", f"{CFG}/persona-assignment/{f}", None, {"device-function": f, "device-id": [s for a in deel for s in a["leden"]]})
                t = "ok" if r.status_code < 300 else _("fout {code}: {melding}", code=r.status_code, melding=_melding(r))
            except Exception as e:  # noqa: BLE001  (geen antwoord: het teruglezen toont wat Central deed)
                t = _("geen antwoord van Central ({fout})", fout=type(e).__name__)
            for a in deel:
                a["resultaat"] = t
            gedaan += len(deel)
    for poging in range(NAKIJKEN):
        voortgang(gedaan, totaal, _("nakijken in Central"))
        try:
            nu = {x["serial"]: x for x in _inventaris()}
        except Exception:  # noqa: BLE001  (de wijziging is al verstuurd: het resultaat mag niet verloren gaan)
            nu = None
        if nu is not None:
            for a in uit:
                a["nu"] = (nu.get(a["serial"]) or {}).get("functie") or ""
            if all(a["nu"] == a["nieuw"] for a in uit if a["resultaat"] == "ok"):
                break
        if poging < NAKIJKEN - 1:
            slaap(PAUZE)
    for a in uit:
        if "nu" not in a:
            a["nu"] = ""
            if a["resultaat"] == "ok":
                a["resultaat"] = _("Central meldde ok, terugzien lukte niet")
        elif a["resultaat"] == "ok" and a["nu"] != a["nieuw"]:
            a["resultaat"] = _("Central meldde ok, maar toont nog {nu}", nu=a["nu"] or "-")
    voortgang(totaal, totaal, _("klaar"))
    return uit
