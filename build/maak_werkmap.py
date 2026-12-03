"""Maakt docs/sjablonen/CNX-bulk-aliassen.xlsx: een werkmap om het bulk-importbestand (beheer-IP en hostname per
switch) voor new Central zonder de toolkit te maken. Vereist openpyxl:  python build/maak_werkmap.py"""
import os

from openpyxl import Workbook
from openpyxl.comments import Comment
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.workbook.properties import CalcProperties
from openpyxl.worksheet.datavalidation import DataValidation

UIT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "docs", "sjablonen", "CNX-bulk-aliassen.xlsx")
N = 500                      # aantal switches
LAATST = N + 1               # laatste rij met een switch
REGELS = 2 * N + 6           # regels in het tabblad Bestand

F = "Arial"
kop = Font(name=F, bold=True, color="FFFFFF")
kopvul = PatternFill("solid", fgColor="2457D6")
invul = PatternFill("solid", fgColor="FFF8C5")
formvul = PatternFill("solid", fgColor="EEF2F7")
gewoon = Font(name=F)
blauw = Font(name=F, color="0000FF")
vet = Font(name=F, bold=True)
dun = Side(style="thin", color="D0D7E2")
rand = Border(left=dun, right=dun, top=dun, bottom=dun)

wb = Workbook()

# ---------------------------------------------------------------- Uitleg
u = wb.active
u.title = "Uitleg"
tekst = [
    ("CNX: aliassen en hostnames voor new Central", "titel"),
    ("Maakt het bestand voor Configuration > Library > Named Objects > Aliases > Bulk upload: per switch het beheer-IP (alias sys_vlan_ipv4_<VLAN>) en de hostname (System-info-profiel).", ""),
    ("", ""),
    ("Zo werk je", "kop"),
    ("1. Vul in het tabblad Switches de gele kolommen A tot I in, een switch per rij (tot 500). Rij 2 is een voorbeeld: overschrijf of wis het.", ""),
    ("2. Kijk kolom L (Controle) na: elke rij moet 'ok' tonen. Rood = eerst oplossen.", ""),
    ("3. Ga naar het tabblad Bestand. Kopieer kolom A van rij 1 tot het aantal regels dat in D5 staat.", ""),
    ("4. Plak in Kladblok (of VS Code) en bewaar als .csv met codering UTF-8.", ""),
    ("5. Laad het bestand op in Central: Configuration > Library > Named Objects > Aliases > Bulk upload. Kijk daarna een switch na.", ""),
    ("", ""),
    ("Belangrijk", "kop"),
    ("Bewaar het bestand niet met 'Opslaan als CSV' in Excel: een Belgische Excel zet puntkomma's, en regels met komma's krijgen aanhalingstekens.", ""),
    ("Namen van site collection, site, device group en System-info-profiel exact zoals in Central (hoofdletters inbegrepen).", ""),
    ("IP altijd met prefix (10.21.123.240/22), of DHCP. Hostname: begint met een letter, enkel letters, cijfers, punt, liggend streepje en streepje, hoogstens 32 tekens.", ""),
    ("De switches moeten al in new Central staan met site, device group en device function. VSF-stacks ondersteunt de bulk-upload niet.", ""),
    ("Laat je het IP leeg, dan komt de switch enkel in de sectie hostnames; laat je de hostname leeg, enkel in de sectie IP's.", ""),
    ("", ""),
    ("Kleuren", "kop"),
    ("Geel = invullen. Grijs = formule, niet aanpassen.", ""),
]
for i, (t, soort) in enumerate(tekst, 1):
    c = u.cell(row=i, column=1, value=t)
    c.font = Font(name=F, bold=True, size=14) if soort == "titel" else (vet if soort == "kop" else gewoon)
    c.alignment = Alignment(wrap_text=True, vertical="top")
u.column_dimensions["A"].width = 110

# ---------------------------------------------------------------- Switches
s = wb.create_sheet("Switches")
koppen = ["Serienummer", "Hostname", "IP/prefix", "VLAN", "Site collection", "Site", "Device group", "Device function",
          "System-info-profiel", "IP-regel (formule)", "Hostname-regel (formule)", "Controle (formule)", "nr IP", "nr hostname"]
breedte = [16, 20, 19, 8, 17, 17, 20, 19, 24, 70, 70, 34, 7, 7]
for k, (t, b) in enumerate(zip(koppen, breedte), 1):
    c = s.cell(row=1, column=k, value=t)
    c.font, c.fill, c.border = kop, kopvul, rand
    c.alignment = Alignment(wrap_text=True, vertical="center")
    s.column_dimensions[c.column_letter].width = b
s.row_dimensions[1].height = 32
s.freeze_panes = "B2"
s["A1"].comment = Comment("Serienummer van de switch, zoals in Central (Devices > Inventory).", "CNX")
s["C1"].comment = Comment("Beheer-IP met prefix, bv. 10.21.123.240/22, of DHCP.", "CNX")
s["D1"].comment = Comment("Beheer-VLAN: de alias heet sys_vlan_ipv4_<VLAN>.", "CNX")
s["I1"].comment = Comment("Het System-info-profiel van de switch; na een import uit Classic meestal sys-system-info-profile.", "CNX")

# voorbeeldrij (waarden uit een echt bestand van de gebruiker)
voorbeeld = ["VN66M0Z03S", "ESBAWH03R10A01", "10.21.123.240/22", 120, "Spain", "ES-Barcelona", "HES_Staging_CNX",
             "Access Switch", "sys-system-info-profile"]
functies = '"Access Switch","Aggregation Switch","Core Switch","Mobility Gateway"'

for r in range(2, LAATST + 1):
    for k in range(1, 10):
        c = s.cell(row=r, column=k)
        c.fill, c.border, c.font = invul, rand, (blauw if r == 2 else gewoon)
        if r == 2:
            c.value = voorbeeld[k - 1]
    s.cell(row=r, column=3).number_format = "@"
    s.cell(row=r, column=10, value=(
        f'=IF(OR($A{r}="",$C{r}=""),"","sys_vlan_ipv4_"&$D{r}&",ALIAS_IPV4_ADDRESS_TYPE,"&$H{r}&",Device,"'
        f'&$E{r}&","&$F{r}&","&$G{r}&","&$A{r}&",Yes,"&$C{r})'))
    s.cell(row=r, column=11, value=(
        f'=IF(OR($A{r}="",$B{r}=""),"","hostname,"&$I{r}&","&$H{r}&",Device,"'
        f'&$E{r}&","&$F{r}&","&$G{r}&","&$A{r}&",Yes,"&$B{r})'))
    rng = lambda col: f"${col}$2:${col}${LAATST}"  # noqa: E731
    controles = [
        f'IF(COUNTIF({rng("A")},$A{r})>1,"dubbel serienummer; ","")',
        f'IF(AND($B{r}="",$C{r}=""),"geen hostname en geen IP; ","")',
        f'IF(AND($C{r}<>"",$C{r}<>"DHCP",ISERROR(FIND("/",$C{r}))),"IP zonder prefix; ","")',
        f'IF(AND($C{r}<>"",$C{r}<>"DHCP",COUNTIF({rng("C")},$C{r})>1),"dubbel IP; ","")',
        f'IF(AND($C{r}<>"",$D{r}=""),"VLAN ontbreekt; ","")',
        f'IF(AND($B{r}<>"",COUNTIF({rng("B")},$B{r})>1),"dubbele hostname; ","")',
        f'IF(LEN($B{r})>32,"hostname langer dan 32 tekens; ","")',
        f'IF(AND($B{r}<>"",ISNUMBER(-LEFT($B{r},1))),"hostname begint met een cijfer; ","")',
        f'IF(ISNUMBER(FIND(" ",$B{r})),"spatie in hostname; ","")',
        f'IF(AND($B{r}<>"",$I{r}=""),"System-info-profiel ontbreekt; ","")',
        f'IF(OR($E{r}="",$F{r}="",$G{r}=""),"site collection, site of device group ontbreekt; ","")',
        f'IF(ISNA(MATCH($H{r},{{{functies}}},0)),"onbekende device function; ","")',
        f'IF(SUMPRODUCT(--ISNUMBER(FIND(",",$A{r}:$I{r})))>0,"komma in een veld; ","")',
    ]
    s.cell(row=r, column=12, value=f'=IF($A{r}="","",IF(' + "&".join(controles) + f'="","ok",' + "&".join(controles) + "))")
    s.cell(row=r, column=13, value=f'=IF($J{r}="","",COUNTIF($J$2:$J{r},"?*"))')
    s.cell(row=r, column=14, value=f'=IF($K{r}="","",COUNTIF($K$2:$K{r},"?*"))')
    for k in range(10, 15):
        c = s.cell(row=r, column=k)
        c.fill, c.border, c.font = formvul, rand, Font(name=F, size=9 if k in (10, 11) else 10)

dv = DataValidation(type="list", formula1=f'"{functies.replace(chr(34), "")}"', allow_blank=True)
dv.error, dv.errorTitle = "Kies een device function uit de lijst.", "Device function"
s.add_data_validation(dv)
dv.add(f"H2:H{LAATST}")
rood = PatternFill("solid", fgColor="F8D7DA")
groen = PatternFill("solid", fgColor="D4EDDA")
s.conditional_formatting.add(f"L2:L{LAATST}", FormulaRule(formula=[f'AND($L2<>"",$L2<>"ok")'], fill=rood, font=Font(name=F, color="9C0006")))
s.conditional_formatting.add(f"L2:L{LAATST}", FormulaRule(formula=['$L2="ok"'], fill=groen))
s.column_dimensions["M"].hidden = True
s.column_dimensions["N"].hidden = True

# ---------------------------------------------------------------- Bestand
b = wb.create_sheet("Bestand")
b.column_dimensions["A"].width = 120
b.column_dimensions["B"].width = 3
b.column_dimensions["C"].width = 34
b.column_dimensions["D"].width = 110
info = [
    (1, "Kopieer kolom A", "van rij 1 tot het aantal regels in D5, en plak in Kladblok."),
    (2, "Switches met een IP-regel", f'=COUNTIF(Switches!$J$2:$J${LAATST},"?*")'),
    (3, "Switches met een hostname-regel", f'=COUNTIF(Switches!$K$2:$K${LAATST},"?*")'),
    (4, "Regels in sectie IP (hulp)", "=IF(D2>0,D2+3,0)"),
    (5, "Aantal regels te kopiëren", "=D4+IF(D3>0,D3+2,0)"),
    (6, "Kop sectie IP", "#ALIAS_IPV4_ADDRESS_TYPE"),
    (7, "Kolomkop sectie IP", "Alias Name,Alias Type,Device Function,Scope Level,Site Collection Name,Site Name,Device Group Name,Device,Modified,ipv4-address"),
    (8, "Kop sectie hostname", "#System-info"),
    (9, "Kolomkop sectie hostname", "Pre-defined Alias Name,Instance Name,Device Function,Scope Level,Site Collection Name,Site Name,Device Group Name,Device,Modified,hostname"),
    (10, "Rijen met fouten in Switches", f'=COUNTIFS(Switches!$L$2:$L${LAATST},"?*",Switches!$L$2:$L${LAATST},"<>ok")'),
    (11, "Klaar om te kopiëren?", '=IF(D10>0,"NEE: los eerst de fouten op (tabblad Switches, kolom L)",IF(D5=0,"Nog geen switches ingevuld","Ja"))'),
]
for r, label, w in info:
    b.cell(row=r, column=3, value=label).font = vet
    c = b.cell(row=r, column=4, value=w)
    c.font = gewoon
for r in range(6, 10):
    b.cell(row=r, column=4).fill = invul
    b.cell(row=r, column=4).comment = Comment("Vaste kop van Central. Enkel aanpassen als Central een andere kop verwacht.", "CNX") if r == 6 else None
b.conditional_formatting.add("D11", FormulaRule(formula=['LEFT($D$11,3)="NEE"'], fill=rood, font=Font(name=F, bold=True, color="9C0006")))
b.conditional_formatting.add("D11", FormulaRule(formula=['$D$11="Ja"'], fill=groen, font=Font(name=F, bold=True)))
for r in range(1, REGELS + 1):
    f = (f'=IF(ROW()<=$D$4,IF(ROW()=1,$D$6,IF(ROW()=2,$D$7,IF(ROW()<=2+$D$2,'
         f'INDEX(Switches!$J$2:$J${LAATST},MATCH(ROW()-2,Switches!$M$2:$M${LAATST},0)),""))),'
         f'IF($D$3=0,"",IF(ROW()-$D$4=1,$D$8,IF(ROW()-$D$4=2,$D$9,IF(ROW()-$D$4<=2+$D$3,'
         f'INDEX(Switches!$K$2:$K${LAATST},MATCH(ROW()-$D$4-2,Switches!$N$2:$N${LAATST},0)),"")))))')
    c = b.cell(row=r, column=1, value=f)
    c.font = Font(name="Consolas", size=9)
    c.fill = formvul
b.freeze_panes = "B1"

wb.calculation = CalcProperties(fullCalcOnLoad=True)
wb.active = 1
wb.save(UIT)
print("ok", UIT)
