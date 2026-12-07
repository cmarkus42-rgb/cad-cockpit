// Sprache der Oberfläche: Deutsch ist die Quelle, Englisch kommt aus dem Wörterbuch unten.
//   ?sprache=en|de in der Adresse, sonst die gemerkte Wahl, sonst die Sprache des Browsers.
//   T('{0} Treffer', n)  – zusammengesetzte Texte; {0}, {1} … werden eingesetzt.
// Feste Texte (Seite, Knöpfe, Tooltips) übersetzt ein Beobachter beim Einfügen: der deutsche Text ist der Schlüssel.
// Befehle, Ordner und Dateiformate bleiben deutsch.

const EN = {
  // Kopf
  'Projekt': 'Project', 'Filamente': 'Filaments', 'Filament-Bibliothek, Set des Projekts': 'Filament library, the project’s set',
  'Verknüpfen': 'Link', 'Farbschema': 'Colour scheme', 'Nacht': 'Night', 'Dämmerung (wie das Coop Deck)': 'Dusk (like the Coop Deck)', 'Tag': 'Day',
  'Sprache': 'Language',
  // links
  'Version': 'Version', 'neueste folgen': 'follow newest', 'Vergleich': 'Compare', 'aus': 'off', 'Vergleichsart': 'Kind of comparison',
  'nebeneinander': 'side by side', 'überlagert': 'overlaid', 'Teile': 'Parts', 'Druckteile': 'Printed parts', 'Attrappen': 'Dummies', 'alle': 'all',
  'Umschalt-Klick: alle dazwischen · Alt-Klick: nur dieses Teil': 'Shift-click: all in between · Alt-click: only this part',
  'Klick: zeigen.  Alt-Klick: als Vergleich (B)': 'Click: show.  Alt-click: as comparison (B)', 'gerade': 'just now',
  // Bühne
  'Werkzeuge – auch Rechtsklick auf die Bühne': 'Tools – also right-click on the stage', 'Werkzeug': 'Tool',
  'Drehen': 'Rotate', 'Punkt': 'Point', 'Linie': 'Line', 'Maß': 'Measure', 'Alles leeren': 'Clear all', 'Markierungen leeren': 'Clear marks',
  'Schnittebene': 'Section plane', 'Schnittachse': 'Section axis', 'Kein Schnitt': 'No section',
  'Schnitt quer zu X': 'Section across X', 'Schnitt quer zu Y': 'Section across Y', 'Schnitt quer zu Z': 'Section across Z',
  'Lage der Schnittebene': 'Position of the section plane', 'Andere Seite wegschneiden': 'Cut away the other side', 'Schnitt umkehren': 'Flip section',
  'Darstellung': 'Display', 'Ton': 'Clay', 'Farbe': 'Colour', 'Zebra': 'Zebra', 'Kanten': 'Edges',
  'Farbe und Oberfläche je Teil – Farbfeld in der Teileliste anklicken': 'Colour and finish per part – click the colour field in the parts list',
  'Zebra, Formprüfung  (Z)': 'Zebra, shape check  (Z)', 'Projektion': 'Projection', 'Perspektive': 'Perspective', 'Persp.': 'Persp.',
  'Parallelprojektion': 'Parallel projection', 'Parallel': 'Parallel', 'Ansicht': 'View',
  'Steuerkreuz ein- oder ausklappen': 'Fold or unfold the view pad', 'frei': 'free',
  'Schräg': 'Oblique', 'Oben': 'Top', 'Schräg h.': 'Obl. back', 'Schräg von hinten': 'Oblique from behind', 'Links': 'Left', 'Vorne': 'Front',
  'Rechts': 'Right', 'Unten': 'Bottom', 'Hinten': 'Back', 'Einpassen, Blickrichtung bleibt  (F)': 'Fit, keeps the view direction  (F)', 'Einpassen': 'Fit',
  'Ansehen': 'Look', 'Schließen': 'Close', 'neue Ansicht': 'new view',
  'B × T × H  mm': 'W × D × H  mm', 'Zeiger  x y z': 'Pointer  x y z',
  'kein Treffer am Modell': 'no hit on the model', '…zweiter Punkt': '…second point',
  // rechts
  'Rückkanal': 'Feedback', 'Senden': 'Send', 'Session': 'Session', 'Druck': 'Print', 'Messen': 'Measure', 'Blatt': 'Sheet', 'Verlauf': 'History',
  'Markierungen': 'Marks', 'Rechtsklick auf die Bühne öffnet den Werkzeugkreis. Oder direkt': 'Right-click on the stage opens the tool wheel. Or directly',
  'Punkt,': 'point,', 'Linie,': 'line,', 'Maß;': 'measure;', 'zurück zum Drehen.': 'back to rotate.',
  'Notiz': 'Note', 'Was soll anders werden?': 'What should change?', 'Ansicht senden': 'Send view',
  'Schickt Bild, Blickwinkel, Punkte, Linien und Notiz in den Projektordner. Die Session liest es beim nächsten Schritt.':
    'Sends image, view, points, lines and note to the project folder. The session reads it at the next step.',
  'Legt Bild, Bezug, Marken und Notiz in die Rückmeldung des Decks; dort abschicken. Sie geht an die vordere Session.':
    'Puts image, reference, marks and note into the Deck’s feedback; send it there. It goes to the front session.',
  'in die Rückmeldung gelegt': 'put into the feedback', 'Reiter im Deck nach vorn holen, dann erneut senden': 'Bring the tab to the front in the Deck, then send again',
  'Senden fehlgeschlagen': 'Sending failed', 'Marken (mm):': 'Marks (mm):',
  'Punkt ({0}){1}': 'Point ({0}){1}', ' auf {0}': ' on {0}', 'Maß {0} mm von ({1}) nach ({2})': 'Measure {0} mm from ({1}) to ({2})',
  'Linie, {0} Punkte, von ({1}) bis ({2})': 'Line, {0} points, from ({1}) to ({2})',
  'Kanten bei sehr großen Netzen aus ({0})': 'Edges off for very large meshes ({0})',
  'Kein PROJEKT.md': 'No PROJEKT.md', 'Kein Messblatt. Wenn die Session Maße braucht, erscheint hier eine Skizze mit Feldern.':
    'No measuring sheet. When the session needs dimensions, a sketch with fields appears here.',
  'Klick: groß': 'Click: enlarge', 'bisher angenommen {0}': 'assumed so far {0}', 'Anmerkung (optional)': 'Remark (optional)',
  'Eintragen': 'Submit', 'Erneut eintragen': 'Submit again', 'Noch kein Wert eingetragen': 'No value entered yet',
  '{0} Maße an die Session': '{0} dimensions to the session', 'Eintragen fehlgeschlagen': 'Submitting failed',
  'Messschieber': 'Caliper', 'Taste am Messschieber drücken': 'Press the button on the caliper',
  'Messschieber: {0} mm in {1}': 'Caliper: {0} mm into {1}', 'Messschieber: {0} mm, kein offenes Feld': 'Caliper: {0} mm, no open field',
  'Bluetooth-Messschieber: Taste am Gerät drücken. Der Wert geht ins gewählte Feld, dann weiter zum nächsten.': 'Bluetooth caliper: press the button on the device. The value goes into the selected field, then on to the next.',
  'Noch nichts gesendet.': 'Nothing sent yet.', 'Klick: zu diesem Blick zurück': 'Click: back to this view',
  'Die Session braucht Maße': 'The session needs dimensions', 'Die Session hat eine Ansicht geschickt': 'The session has sent a view',
  '{0} neu gebaut {1}': '{0} rebuilt {1}', '{0} neu gebaut': '{0} rebuilt', 'Server getrennt, verbinde neu …': 'Server disconnected, reconnecting …',
  // Druck
  'Kein Teil sichtbar.': 'No part visible.', 'Teil': 'Part', 'Zeit': 'Time', 'Zeit ~': 'Time ~', 'Filament': 'Filament', 'Filament ~': 'Filament ~',
  'nicht in der Summe: Attrappe oder Silikon, wird nicht gedruckt': 'not in the total: dummy or silicone, not printed',
  'geschnitten: {0}{1}': 'sliced: {0}{1}', ' · Slicer meldet Warnungen': ' · slicer reports warnings', 'Schneiden fehlgeschlagen: {0}': 'Slicing failed: {0}',
  'Faustregel (Volumen {0} cm³) – wird geschnitten …': 'Rule of thumb (volume {0} cm³) – being sliced …',
  'Jedes Teil einzeln geschnitten: Generic PLA kühl, 0,20 Standard, 15 % Füllung, ohne Stützen, Lage wie im STL. Auf einer Platte zusammen ist es etwas kürzer (ein Anlauf statt mehrerer).':
    'Each part sliced on its own: Generic PLA cool, 0.20 standard, 15 % infill, no supports, orientation as in the STL. Together on one plate it is a little shorter (one start instead of several).',
  '~ = Faustregel aus Volumen und Oberfläche. Der Server schneidet die Teile im Hintergrund, die echten Werte ersetzen sie von selbst.':
    '~ = rule of thumb from volume and surface. The server slices the parts in the background; the real values replace it by themselves.',
  // Verknüpfen
  'Verknüpft mit „{0}“ – erneut klicken übernimmt den jetzigen Stand': 'Linked to “{0}” – click again to take over the current state',
  'Diesen Stand mit „{0}“ verknüpfen': 'Link this state to “{0}”', 'Mit der vorderen Session verknüpfen': 'Link to the front session',
  'mit Session verknüpft': 'linked to session', 'Verknüpfen ging nicht': 'Linking failed', ' · alle Teile': ' · all parts', 'nichts sichtbar': 'nothing visible',
  // Farbe und Filament
  'liegt im Bestand': 'in stock', 'im deutschen Handel': 'sold in Germany', 'Versand aus einem EU-Shop': 'shipped from an EU shop', 'nur aus Übersee': 'overseas only',
  'da': 'here', 'Übersee': 'overseas', 'Farben nicht im Projekt gespeichert': 'Colours not saved in the project', 'Filamente nicht gespeichert: {0}': 'Filaments not saved: {0}',
  'Farbe geschätzt': 'colour estimated', 'Farbe aus SpoolmanDB (Community)': 'colour from SpoolmanDB (community)', 'Farbe laut Quelle': 'colour as per source',
  'Suchen ({0})': 'Search ({0})', 'Alle Filamente: suchen, filtern, Bestand pflegen, eigene anlegen': 'All filaments: search, filter, keep stock, add your own',
  'Bibliothek': 'Library', '{0} Treffer': '{0} hits', 'alle {0} in der Bibliothek': 'all {0} in the library', 'Set {0}': 'Set {0}',
  'Schon benutzt': 'Already used', 'freie Farbe': 'free colour', 'Im Bestand': 'In stock', 'Gemerkt': 'Saved', 'Frei': 'Free', 'Freie Farbe': 'Free colour',
  'Oberfläche': 'Finish', 'setzen': 'set', 'Passend · {0} · in DE erhältlich': 'Matching · {0} · available in Germany',
  'Farbabstand CIEDE2000: unter 2 kaum zu sehen, über 5 deutlich': 'Colour difference CIEDE2000: below 2 hardly visible, above 5 obvious',
  'mehr in der Bibliothek': 'more in the library', 'Ton (keine Farbe)': 'Clay (no colour)', 'auf alle sichtbaren': 'to all visible',
  'Schließen (Esc)': 'Close (Esc)', 'Suchen: Hersteller, Name, Farbe (auch deutsch) …': 'Search: maker, name, colour …',
  'nach Farbe': 'by colour', 'Wunschfarbe': 'Target colour', 'Verfügbarkeit': 'Availability', 'überall': 'anywhere', 'in DE erhältlich': 'available in Germany',
  'DE und EU-Versand': 'Germany and EU shipping', 'Alle': 'All', 'Set': 'Set', 'Bestand': 'Stock', 'Eigene': 'Own', 'Hersteller': 'Maker', 'Material': 'Material',
  'Ziel lösen': 'Release target', 'Eigenes anlegen': 'Add your own', 'alle Hersteller': 'all makers', 'alle Materialien': 'all materials', 'alle Oberflächen': 'all finishes',
  'Klick setzt die Farbe von': 'Click sets the colour of', '{0} von {1}': '{0} of {1}', ' · nach Farbabstand': ' · by colour difference',
  'Im Filament-Set von {0}': 'In the filament set of {0}', 'Liegt da': 'In stock', 'Merken': 'Save', 'weitere {0} zeigen': 'show {0} more',
  'Bibliothek: SpoolmanDB (MIT), Stand {0}, {1} Filamente von {2} Herstellern; Farbcodes aus der Community, nicht geprüft; ~ = geschätzt. ':
    'Library: SpoolmanDB (MIT), as of {0}, {1} filaments from {2} makers; colour codes from the community, not verified; ~ = estimated. ',
  'Verfügbarkeit je Hersteller, nicht je Farbe (Stand {0}): DE = deutscher Handel, EU = Versand aus EU-Shop; für 3DJake geprüft, sonst eingeschätzt. ':
    'Availability per maker, not per colour (as of {0}): DE = sold in Germany, EU = shipped from an EU shop; checked for 3DJake, otherwise estimated. ',
  'Set und Farben je Teil: projekte/{0}/cockpit/filamente.json; Bestand, Gemerktes, Eigenes: werkzeuge/cockpit/filamente.json.':
    'Set and colours per part: projekte/{0}/cockpit/filamente.json; stock, saved, own: werkzeuge/cockpit/filamente.json.',
  'Düse': 'Nozzle', 'Bett': 'Bed', 'Dichte': 'Density', 'Quelle': 'Source', 'Handel': 'Shops', 'unbekannt': 'unknown', ' (eingeschätzt)': ' (estimated)',
  'bei 3DJake suchen': 'search at 3DJake', 'bei Amazon.de suchen': 'search at Amazon.de', 'bearbeiten': 'edit', 'löschen': 'delete',
  'wirklich löschen?': 'really delete?', 'als eigenes ändern': 'change as your own', 'Filament ändern': 'Change filament', 'Eigenes Filament': 'Own filament',
  'Name': 'Name', 'zweite': 'second', 'geschätzt': 'estimated', 'Quelle (Link oder Text)': 'Source (link or text)', 'im Bestand': 'in stock', 'merken': 'save',
  'Speichern': 'Save', 'Abbrechen': 'Cancel',
  'glänzend': 'glossy', 'matt': 'matte', 'Seide': 'silk', 'Carbon (CF)': 'carbon (CF)', 'transparent': 'transparent',
};

function wahl() {
  try {
    const u = new URLSearchParams(location.search).get('sprache');
    if (u === 'de' || u === 'en') return u;
    const g = JSON.parse(localStorage.getItem('sprache'));
    if (g === 'de' || g === 'en') return g;
  } catch {}
  return (navigator.language || 'de').toLowerCase().startsWith('de') ? 'de' : 'en';
}

export const SPRACHE = wahl();
export const LOKAL = SPRACHE === 'de' ? 'de-DE' : 'en-GB';
document.documentElement.lang = SPRACHE;

export function T(s, ...werte) {
  const t = SPRACHE === 'en' ? (EN[s] ?? s) : s;
  return werte.length ? t.replace(/\{(\d)\}/g, (_, i) => werte[i] ?? '') : t;
}

// Dezimalzeichen in Eingabefeldern: deutsch mit Komma
export const komma = v => (SPRACHE === 'de' ? String(v).replace('.', ',') : String(v));

const ATTRIBUTE = ['title', 'placeholder', 'aria-label', 'data-name'];
const NICHT = '#p-blatt, .wozu, #marken, textarea, #projekt, #versionen .name, #teile .name';   // Inhalte des Projekts, keine Oberfläche

function textknoten(k) {
  if (k.parentElement?.closest(NICHT)) return;
  const roh = k.nodeValue, kern = roh.trim();
  if (!kern) return;
  const neu = EN[kern];
  if (neu !== undefined && neu !== kern) k.nodeValue = roh.replace(kern, neu);
}

function element(el) {
  for (const a of ATTRIBUTE) {
    const v = el.getAttribute?.(a);
    if (v && EN[v] !== undefined && EN[v] !== v) el.setAttribute(a, EN[v]);
  }
}

function baum(wurzel) {
  if (wurzel.nodeType === Node.TEXT_NODE) return textknoten(wurzel);
  if (wurzel.nodeType !== Node.ELEMENT_NODE) return;
  element(wurzel);
  wurzel.querySelectorAll?.('*').forEach(element);
  const w = document.createTreeWalker(wurzel, NodeFilter.SHOW_TEXT);
  for (let k = w.nextNode(); k; k = w.nextNode()) textknoten(k);
}

function schalter() {
  const ende = document.querySelector('.nc-topbar__end');
  if (!ende || document.getElementById('sprache')) return;
  const seg = document.createElement('div');
  seg.className = 'nc-seg klein'; seg.id = 'sprache'; seg.setAttribute('role', 'group'); seg.setAttribute('aria-label', 'Sprache');
  for (const s of ['de', 'en']) {
    const b = document.createElement('button');
    b.type = 'button'; b.textContent = s.toUpperCase(); b.dataset.v = s; b.title = s === 'de' ? 'Deutsch' : 'English';
    b.classList.toggle('an', s === SPRACHE); b.setAttribute('aria-pressed', s === SPRACHE);
    b.onclick = () => {
      if (s === SPRACHE) return;
      try { localStorage.setItem('sprache', JSON.stringify(s)); } catch {}
      const u = new URL(location.href); u.searchParams.delete('sprache'); location.replace(u);   // der Stand steht im #hash und bleibt
    };
    seg.appendChild(b);
  }
  ende.insertBefore(seg, document.getElementById('thema'));
}

schalter();
if (SPRACHE === 'en') {
  baum(document.body);
  new MutationObserver(liste => {
    for (const m of liste) {
      if (m.type === 'characterData') textknoten(m.target);
      else if (m.type === 'attributes') element(m.target);
      else m.addedNodes.forEach(baum);
    }
  }).observe(document.body, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ATTRIBUTE });
}
