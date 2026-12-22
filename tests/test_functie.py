"""Device function wijzigen, tegen de nagemaakte Central."""
import copy
import json

import nep_central
import pytest
from test_configapi import central, ophalen  # noqa: F401
from test_web import server, vraag  # noqa: F401

from cnx_api import functie, monitor


@pytest.fixture(autouse=True)
def eigen_toestellen(monkeypatch):
    for naam in ("SWITCHES", "GATEWAYS", "APS"):
        monkeypatch.setattr(nep_central, naam, copy.deepcopy(getattr(nep_central, naam)))
    monkeypatch.setattr(functie, "slaap", lambda s: None)


def posts(central):
    return [(pad, b) for m, pad, p, b in central if m == "POST"]


def test_toestellen_met_huidige_functie(central):
    t = {x["serial"]: x for x in functie.toestellen()["items"]}
    assert t["SG00TEST01"]["functie"] == "ACCESS_SWITCH" and t["SG00TEST02"]["functie"] == ""
    assert t["GW0TEST01"]["soort"] == "GATEWAY"


def test_plan_toont_wat_enkel_op_de_oude_functie_staat(central):
    p = functie.plan([{"serial": "SG00TEST01", "functie": "CORE_SWITCH"}])
    assert p["acties"] == []                       # een switch met een functie: Central weigert dat, dus manueel
    a = p["manueel"][0]
    weg = {(x["type"], x["scope"]) for x in a["weg"]}
    assert ("system-info", "Global") in weg and ("local-management", "Toestel") in weg
    assert not any(x["instantie"] == "ORG_Hostname" for x in a["weg"])      # geldt voor ALL
    assert any(x["profiel"] == "Aliassen" and x["object"] == "sys_vlan_ipv4_120" for x in a["lokaal"])
    assert posts(central) == []                                            # een plan wijzigt niets


def test_plan_weigert_verkeerde_soort_en_slaat_gelijke_over(central):
    p = functie.plan([{"serial": "SG00TEST01", "functie": "ACCESS_SWITCH"}, {"serial": "GW0TEST01", "functie": "CORE_SWITCH"},
                      {"serial": "ONBEKEND1", "functie": "CORE_SWITCH"}, {"serial": "SG00TEST03", "functie": "ALL"}])
    assert p["acties"] == [] and p["gelijk"] == 1 and len(p["geweigerd"]) == 3
    with pytest.raises(monitor.Invoer):
        functie.plan([])


def test_uitvoeren_wijst_toe_en_leest_terug(central):
    nep_central.SWITCHES[0]["deviceFunction"] = "-"
    p = functie.plan([{"serial": "SG00TEST01", "functie": "CORE_SWITCH"}, {"serial": "SG00TEST02", "functie": "AGG_SWITCH"}])
    res = functie.uitvoeren(p["acties"])
    assert [r["resultaat"] for r in res] == ["ok", "ok"]
    assert ("/network-config/v1alpha1/persona-assignment/CORE_SWITCH",
            {"device-function": "CORE_SWITCH", "device-id": ["SG00TEST01"]}) in posts(central)


def test_uitvoeren_hoogstens_50_per_keer(central, monkeypatch):
    monkeypatch.setattr(nep_central, "SWITCHES", [{"serialNumber": f"S{i:04}"} for i in range(60)])
    functie.uitvoeren([{"serial": f"S{i:04}", "leden": [f"S{i:04}"], "nieuw": "CORE_SWITCH"} for i in range(60)])
    assert [len(b["device-id"]) for _pad, b in posts(central)] == [50, 10]


def test_een_onbekend_toestel_houdt_de_andere_niet_tegen(central):
    acties = functie.plan([{"serial": "SG00TEST02", "functie": "CORE_SWITCH"}])["acties"]
    acties.append({"serial": "WEG1", "leden": ["WEG1"], "nieuw": "CORE_SWITCH"})
    res = functie.uitvoeren(acties)
    assert res[0]["resultaat"] == "ok" and "Device info not found" in res[1]["resultaat"]


def met_tweede_lid():
    """Een stacklid staat in de inventaris met dezelfde scope, maar zonder stack-ID."""
    lid = dict(nep_central.SWITCHES[2], serialNumber="SG00TEST04", deviceName="AAA-LID", deviceFunction="-")
    lid.pop("stackId")
    lid.pop("deployment")
    nep_central.SWITCHES.append(lid)


def test_stack_gaat_met_haar_stack_id(central):
    met_tweede_lid()
    nep_central.SWITCHES[2]["deviceFunction"] = "-"
    x = next(x for x in functie.toestellen()["items"] if x["stack"])
    assert x["stack_id"] == "STACK01" and sorted(x["leden"]) == ["SG00TEST03", "SG00TEST04"]
    p = functie.plan([{"serial": "SG00TEST04", "functie": "AGG_SWITCH"}])          # elk lid leidt naar de stack
    assert functie.uitvoeren(p["acties"])[0]["resultaat"] == "ok"
    assert [b for _pad, b in posts(central)] == [{
        "device-function": "AGG_SWITCH", "device-id-list-v2": [{"deployment-type": "DEPLOYMENT_TYPE_STACK", "device-id-v2": "STACK01"}]}]


def test_stack_met_een_functie_is_manueel(central):
    p = functie.plan([{"serial": "SG00TEST03", "functie": "AGG_SWITCH"}])
    assert p["acties"] == [] and [x["stack_id"] for x in p["manueel"]] == ["STACK01"]


def test_gateway_met_een_functie_mag_geprobeerd_worden(central):
    p = functie.plan([{"serial": "GW0TEST01", "functie": "BRANCH_GW"}])
    assert p["manueel"] == [] and functie.uitvoeren(p["acties"])[0]["resultaat"] == "ok"


def test_stack_zonder_stack_id_komt_niet_in_het_plan(central):
    nep_central.SWITCHES[2].pop("stackId")
    p = functie.plan([{"serial": "SG00TEST03", "functie": "AGG_SWITCH"}])
    assert p["acties"] == [] and "stack-ID" in p["geweigerd"][0]


def test_fout_van_central_en_functie_die_niet_wijzigt(central, monkeypatch):
    acties = functie.plan([{"serial": "SG00TEST02", "functie": "CORE_SWITCH"}])["acties"]
    echt = nep_central.api
    antw = {"r": nep_central.Antwoord(412, {"message": "Precondition failed"})}
    monkeypatch.setattr(functie.cx, "api", lambda m, *a, **k: antw["r"] if m == "POST" else echt(m, *a, **k))
    assert "412" in functie.uitvoeren(acties)[0]["resultaat"]
    antw["r"] = nep_central.Antwoord(200, {"message": "Success."})
    assert "toont nog" in functie.uitvoeren(acties)[0]["resultaat"]


def test_via_de_server_en_plan_maar_een_keer(server, central):  # noqa: F811
    info = ophalen(server, "functieplan", {"items": [{"serial": "SG00TEST02", "functie": "CORE_SWITCH"}]})
    assert info["status"] == "klaar", info
    pid = info["resultaat"]["id"]
    info = ophalen(server, "functieuitvoeren", {"plan": pid})
    assert info["status"] == "klaar" and info["resultaat"]["resultaten"][0]["resultaat"] == "ok"
    assert vraag(server + "/api/web/ov/ophaal", {"soort": "functieuitvoeren", "opties": {"plan": pid}})[0] == 400


def test_toestellenlijst_via_de_server(server, central):  # noqa: F811
    st, b = vraag(server + "/api/web/functie/toestellen")
    assert st == 200 and "SG00TEST01" in {x["serial"] for x in json.loads(b)["items"]}
