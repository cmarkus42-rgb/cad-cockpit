# Kabelhalter für die Tischkante

Beispielprojekt des CAD-Cockpits: ein kleines Teil mit zwei Versionen, Bauskripten, einem Messblatt und einer
geschnittenen Platte. Es zeigt den Ablauf aus `ARBEITSWEISE.md` an einem Stück; die Rückmeldungen sind erfunden.

Eine Klammer wird von vorn auf die Tischplatte geschoben und hält Kabel, die sonst hinter den Tisch rutschen.

## Vorgaben

- V1 Ohne Schrauben und ohne Kleben: die Klammer hält allein durch Klemmen an der Tischplatte.
- V2 Sie darf beim Ziehen am Kabel nicht abrutschen (Rückmeldung zu v1: „sitzt lose“).
- V3 Zwei Kabel: ein dickes und ein dünnes (Rückmeldung zu v1).
- V4 Druck ohne Stützen, liegend auf dem Profil.

## Fakten und Maße

| Was | Wert | Art | Quelle |
|---|---|---|---|
| Dicke der Tischplatte | 25 mm | Annahme | Messblatt `tisch`, Maß A, noch nicht eingetragen |
| Dickes Kabel | Ø 6 mm | Annahme | Messblatt `tisch`, Maß B |
| Dünnes Kabel | Ø 4 mm | Annahme | Messblatt `tisch`, Maß C |
| Wand | 3 mm | festgelegt | `skripte/kabelhalter_v2.py` |
| Vorspannung | 0,8 mm an der Spitze | geschätzt | `skripte/kabelhalter_v2.py`, am Druck prüfen |

## Entscheidungen

- v1: einfache Klammer mit einer Öse, um Form und Größe zu sehen.
- v2: Der untere Schenkel steigt zur Spitze an und klemmt (V2); zweite Öse (V3); Einlaufschrägen; Trichter am Spalt
  der Ösen. `pruefen.py` hatte an v1 hauchdünne Spitzen am Spalt gemeldet (0,02 mm), die der Trichter beseitigt.
- v2 liest Tischdicke und Kabeldurchmesser aus dem Messblatt: eintragen, neu bauen, fertig.

## Offen

- Messblatt `tisch` ausfüllen, v2 neu bauen und schneiden.
- Vorspannung und Rastung der Ösen am gedruckten Teil prüfen.

## Verlauf

- v1 gebaut, angesehen, geprüft: drei dünne Stellen am Spalt der Öse.
- v2 gebaut, geprüft (dicht, keine dünnen Stellen), geschnitten: `ausgabe/v2/platte.gcode.3mf`.
