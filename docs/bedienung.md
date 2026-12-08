# Bedienungsanleitung

Diese Anleitung folgt dem Weg vom Modell bis zum fertigen Druck. Jede Funktion steht dort, wo du sie im Ablauf brauchst. Suchst du eine bestimmte Funktion, geht es mit **[Wo finde ich …?](wo-finde-ich.md)** schneller.

**Der Ablauf in Kürze:**
1. [Modelle laden](#1-modelle-laden)
2. [Auf der Platte anordnen](#2-auf-der-platte-anordnen)
3. [Ein Teil bearbeiten](#3-ein-teil-bearbeiten-objektfenster)
4. [Qualität und Filament wählen](#4-qualität-filament-und-profile-wählen)
5. [Slicen](#5-slicen)
6. [Vorschau prüfen](#6-vorschau-prüfen)
7. [Drucken](#7-drucken)
8. [Aufträge und Warteschlange](#8-aufträge)
9. [Drucker überwachen](#9-gerät-drucker-überwachen-und-steuern)
10. [Einstellungen und Profile](#10-einstellungen)
11. [Projekte speichern und exportieren](#11-projekte-speichern-und-exportieren)
12. [Drucker verwalten](#12-drucker-verwalten)

---

## Bildschirmaufbau

| Bereich | Inhalt |
|---|---|
| **Oben links** | Logo. In der Android-App: Tipp darauf ändert die Server-Adresse. |
| **Oben rechts** | Druckerstatus, z. B. „Drucker: Druckt 45 %“. Tipp darauf: Drucker wechseln oder hinzufügen. |
| **Mitte** | 3D-Ansicht (Vorbereiten, Vorschau) oder Listen |
| **Darunter** | Bedienfeld des Reiters. Bereiche mit ▸ lassen sich aufklappen. |
| **Unten** | Reiter **Vorbereiten · Vorschau · Aufträge · Gerät · Einstellungen**. Ein Abzeichen an „Aufträge“ zeigt, dass etwas auf dich wartet. |

> **Einfach / Experte** gilt nur im Reiter *Einstellungen*. Alle anderen Reiter zeigen immer alle Funktionen.

---

## 1. Modelle laden

<img src="bilder/vorbereiten.jpg" width="260" align="right" alt="Vorbereiten">

*Vorbereiten →* **＋** (Werkzeugleiste rechts) öffnet das Menü **Hinzufügen**:

| Eintrag | Funktion |
|---|---|
| **📂 Datei laden** | STL, 3MF oder OBJ, auch mehrere auf einmal |
| **🗄 Vom NAS** (Beta) | Modelle direkt vom Netzwerkspeicher laden, auch von unterwegs über HA. Einmalig in Home Assistant unter *Einstellungen › System › Speicher › Netzwerkspeicher hinzufügen* das NAS (SMB oder NFS) mit der Verwendung **„Teilen“** einbinden. Orca liest dort nur (STL, 3MF, OBJ), es ändert und löscht nichts. Tipp: auf dem NAS einen eigenen Benutzer mit reinen Leserechten verwenden |
| **⬚ Form oder Text** | Würfel, Zylinder, Kugel, Kegel, Rohr, Torus, Scheibe mit Maßen in mm, oder **Text** (mehrzeilig, Schrifthöhe, Dicke, sechs Schriften) |
| **📁 Projekte & Export** | gespeicherte Projekte öffnen, siehe [Kapitel 11](#11-projekte-speichern-und-exportieren) |

- **Aus anderen Apps** (Dateien, Browser, Printables, Thingiverse …): **Teilen → Orca Mobile**. Nur in der Android-App.
- **3MF-Projekte** von OrcaSlicer, ElegooSlicer oder Bambu Studio kommen mit allen Teilen, Namen, Farben und Bemalung.

---

## 2. Auf der Platte anordnen

### 3D-Ansicht bedienen
| Geste | Wirkung |
|---|---|
| Ein Finger auf ein Teil | auswählen und verschieben |
| Ein Finger auf freie Fläche | Ansicht drehen |
| Zwei Finger | zoomen und verschieben |
| Tippen auf freie Fläche | Auswahl aufheben |

### Werkzeugleiste rechts
| Knopf | Funktion |
|---|---|
| **＋** | Hinzufügen (siehe oben) |
| **▦** | **Anordnen**: verteilt die Teile platzsparend, auch um 90° gedreht. Was nicht passt, kommt auf die nächste Platte. |
| **⬒ / ◈** | Draufsicht / 3D-Ansicht |
| **🧪** | [Kalibrierung](kalibrierung.md) |

### Mehrere Platten
Oben links über der 3D-Ansicht stehen kleine Kacheln: „Platte 1 · 7 Teile“. Tippen wechselt die Platte, **＋** legt eine neue an, **🗑** entfernt eine leere Platte (nur sichtbar, wenn die aktive Platte leer ist und es mehrere gibt). Ein Teil verschiebst du im Objektfenster unter *Objekt-Einstellungen → Auf Platte* auf eine andere Platte.

### Auto-Ausrichten
*Vorbereiten →* **🧭 Auto-Ausrichten** (unter den Profilen) dreht alle Teile der Platte **nur um die Hochachse**, bis sie wenig Grundfläche brauchen, und ordnet sie dann an. Ob ein Teil steht oder liegt, bleibt gleich. Die Oberflächen sehen also aus wie gewählt.

### Grau markierte Fläche
Manche Drucker haben eine Sperrfläche (Centauri Carbon: vorne rechts). Dort darf kein Teil liegen. **▦ Anordnen** beachtet sie automatisch.

### Druckreihenfolge „Objekt für Objekt“
Steht in den Prozess-Einstellungen *Sonstiges → Druckreihenfolge* auf „Nach Objekt“, zeigt die 3D-Ansicht Abstandsbereiche um jedes Teil (rot = Kollision) und die Höhe der X-Achse. Details: [Einstellungen](einstellungen.md#druckreihenfolge-objekt-für-objekt).

---

## 3. Ein Teil bearbeiten (Objektfenster)

Ein Teil antippen öffnet das **Objektfenster**. Oben steht immer:

- **X / Y** (Position in mm), **Skalierung %**, **Drehen X/Y/Z** in Grad
- Größe und Warnungen („außerhalb der Platte“, „Kollision“)
- **Filament**: mit welchem Slot das Teil gedruckt wird (ab zwei Filamenten interessant)
- Knöpfe: **⟳ 90°** · **Auf Fläche legen** · **🧭 Beste Lage** · **Duplizieren** · **🎨 Malen** · **Löschen**

> **🧭 Beste Lage** sucht die Lage mit wenig Überhang und viel Auflage. Achtung: Das kann ein stehendes Teil hinlegen.

Darunter liegen **zuklappbare Bereiche** (▸ antippen):

| Bereich | Was drin ist |
|---|---|
| **Größe & Spiegeln** | Maße X/Y/Z in mm, 🔒 gleichmäßig (proportional) oder jede Achse einzeln, **⇋ Spiegeln** X/Y/Z, **↺ 100 %** |
| **Werkzeuge** | **⧉ In Teile trennen** (getrennte Stücke werden einzelne Teile) · **🔧 Netz prüfen & reparieren** · **📉 Vereinfachen** (leicht/mittel/stark) · **Boolesch** mit einem zweiten Teil: ∪ Vereinigen, − Abziehen, ∩ Schnittmenge; Lage des zweiten Teils oben/wie platziert/unten, Haken „behalten“ |
| **Schichthöhe & Höhenbereiche** | **Variable Schichthöhe** (fein / ausgewogen / schnell) und **＋ Höhenbereich**: ab einer Höhe andere Schichthöhe, Füllung oder Wände |
| **Modifier** | **＋ Modifier**: unsichtbarer Quader, Zylinder oder Kugel mit eigenen Einstellungen, z. B. dichtere Füllung an einer Schraubstelle. Erscheint orange. |
| **Objekt-Einstellungen (nur für dieses Teil)** | Wände, Füllung %, obere Schichten, Füllmuster, Stützen, Rand. Leer = wie im Profil. Außerdem **Auf Platte**. |
| **Schneiden** | Höhe in mm eingeben → **✂ Schneiden**. Mit „Oberteil umdrehen“ liegt die Schnittfläche unten. Nur für geschlossene Modelle. |

**Text einprägen:** Text über *＋ → Form oder Text* anlegen, auf das Teil schieben, dann *Werkzeuge → Boolesch → − Abziehen* (eingeprägt) oder *∪ Vereinigen* (aufgesetzt). Oder den Text in einer zweiten Farbe drucken.

### Bemalen (Mehrfarbig, Stützen, Naht)
**🎨 Malen** im Objektfenster öffnet die Malleiste. Oben wählst du die Ebene **🎨 Farbe**, **🛟 Stützen** oder **🧵 Naht**, darunter Pinsel 🖌, Füllen 🪣, Radierer ⌫, Pinselgröße und **▦ feiner**. **✔ Fertig** speichert, **✕** verwirft. Mit Stift (Tablet) erscheint zusätzlich „✏️ Druck“. Alles Weitere: [Canvas & Mehrfarbdruck](canvas-mehrfarbig.md).

---

## 4. Qualität, Filament und Profile wählen

Alles im unteren Bedienfeld von *Vorbereiten*, von oben nach unten:

### Schnellwahl
| Knopf | Basis | Anpassungen |
|---|---|---|
| **Profil** | dein gewähltes Prozessprofil | keine |
| **Max. Qualität** | „0.12mm Fine“ des Herstellers | 3 Wände Innen/Außen/Innen, Naht hinten, Außenwand langsam, 15 % Gyroid |
| **Max. Speed** | „0.28mm Extra Draft“ | 2 Wände, 10 % Gitter |
| **Stabil** | „0.20mm Strength“ | 5 Wände, 40 % Gyroid |

Darunter: **Stützen** (wie Profil / Aus / Baum überall / Baum nur auf Platte), **Rand (Brim)** (wie Profil / Aus / Automatisch / Außen 5 mm / Mausohren) und **Glätten**. Darunter steht, was gerade gilt.

> **Wichtig:** Ist nicht „Profil“ gewählt, wirken Änderungen am Prozessprofil nicht. Das Feld „Prozess“ ist dann grau, und *Einstellungen → Prozess* zeigt einen Hinweis.

### 💡 Tipps
**💡 Tipps: Welche Einstellung für welches Ergebnis?** (unter der Schnellwahl, auch als 💡 in *Einstellungen*) öffnet 13 Kacheln: Schönere Oberfläche, Stabiler, Schneller, Weniger Material, Haftet nicht, Fäden, Überhänge, Stützen gehen schwer ab, Löcher in der Oberseite, Maße passen nicht, Naht sichtbar, Mehrfarbig: weniger Abfall, Vase. Jede Kachel nennt die Stellschrauben mit Richtung und Richtwert.
- **Prozess ›** / **Filament ›** öffnet genau diese Einstellungen (gefiltert). **Alle Einstellungen** hebt den Filter auf.
- **Test ›** öffnet den passenden Kalibriertest.

### Filamente
- **Slot 1** ist dein Hauptfilament: Farbfeld und Filamentprofil.
- **＋ Filament** legt bis zu 4 Slots an (Canvas). **✕** entfernt einen Slot.
- **⇩ Vom Drucker** (ab Beta 0.8.4-beta.7, nur Klipper/Moonraker): übernimmt, was im Drucker steckt (Snapmaker U1, Happy Hare, AFC oder Spoolman). Filament 1 = Kopf/Kanal 1 usw. Orca wählt das passende Filamentprofil (sonst Generic des Typs) und übernimmt die Farbe. Danach kannst du alles wie gewohnt ändern.
- **Spülmenge (Farbwechsel)** erscheint ab zwei Filamenten.

### Drucker, Prozess, Druckplatte
- **Drucker**: Druckerprofil, z. B. „Elegoo Centauri Carbon 0.4 nozzle“.
- **Prozess**: dein Prozessprofil (grau, wenn eine Schnellwahl aktiv ist).
- **Druckplatte**: Plattentyp, z. B. „Texturierte PEI-Platte“. Danach richtet sich die Betttemperatur.
- **⚙ Prozess / ⚙ Filament** springen direkt in die Einstellungen.
- Eine Zeile „Ungespeicherte Änderungen: …“ zeigt, dass geänderte Einstellungen beim Slicen schon gelten.

---

## 5. Slicen

- **Name am Drucker**: so heißt die Datei später am Drucker, je Platte. Leer lassen ergibt einen Namen wie `Halter_PLA_1h23m` (bei mehreren Platten mit `P2`, `P3` …). Umlaute werden umgeschrieben (ü → ue).
- **Platte slicen**: slict die aktive Platte, nur Teile, die ganz auf der Platte liegen. Danach geht es automatisch in die Vorschau.
- **Alle Platten** (erst ab zwei Platten): slict alle nacheinander und bietet an, alle in die Warteschlange zu legen.
- **Warnungen** (z. B. „schwebende Bereiche – Stützen einschalten“) erscheinen auf Deutsch unter dem Knopf. Fehler mit Lösung: [Fehlerbehebung](fehlerbehebung.md).

---

## 6. Vorschau prüfen

<img src="bilder/vorschau-schichten.jpg" width="240" align="right" alt="Vorschau">

- **Slice wählen**: Liste oben. Alle Slices bleiben gespeichert. **✏️** benennt um, **🗑** löscht. Darunter steht der Dateiname am Drucker.
- **Kennzahlen**: Druckzeit, Filament (g), Länge, Schichten, Höhe, Dateigröße, Verbrauch je Filament, Kosten (aus „Filamentkosten“ im Filamentprofil).
- **Schieberegler links**: oberste Schicht. **Unterste Schicht**: Untergrenze.
- **Bewegung**: geht die oberste Schicht Linie für Linie durch. Ein weißer Punkt zeigt die Düse, darunter stehen Linientyp, Geschwindigkeit, Breite, Volumenstrom, Lüfter und Temperatur.
- **Farbe nach**: Linientyp, Filament, Höhe, Geschwindigkeit, Volumenstrom, Linienbreite, Schichthöhe, Lüfter, Temperatur, Schichtzeit. Bei Zahlenwerten zeigt eine Skala blau (wenig) bis rot (viel).
- **▸ Legende**: einzelne Linientypen ein- und ausblenden.
- **⬒ / ◈**: Draufsicht / 3D.

---

## 7. Drucken

Unten in der *Vorschau*:

| Knopf | Funktion |
|---|---|
| **▶ Drucken** | Kamera-Prüfung → hochladen → starten |
| **Nur hochladen** | Datei auf den Drucker, ohne Start |
| **＋ Warteschlange** | für später einreihen |
| **G-Code laden** | Datei aufs Handy, z. B. für USB-Stick oder „nur slicen“-Drucker |
| ☐ **Bett nivellieren**, ☐ **Zeitraffer** | was der Drucker beim Start macht |

<img src="bilder/platte-pruefen.jpg" width="240" align="right" alt="Platte prüfen">

### „Ist die Druckplatte leer?“
Vor **jedem** Start öffnet sich dieses Fenster mit dem aktuellen Kamerabild (**↻ Neues Bild** holt ein frisches). Hast du ein Bild der leeren Platte gespeichert, steht darunter, ob das aktuelle Bild ähnlich aussieht. Das ist nur ein Hinweis. **Weiter** wird erst aktiv, wenn du den Haken setzt: **„Ich habe geprüft: Die Platte ist leer und sauber.“**

Ohne diesen Haken startet nie ein Druck, auch nicht aus der Warteschlange. Der Server prüft das zusätzlich. Mehr: [Warteschlange & Sicherheit](warteschlange.md).

---

## 8. Aufträge

<img src="bilder/warteschlange.jpg" width="240" align="right" alt="Aufträge">

| Bereich | Funktion |
|---|---|
| **Warteschlange** | Aufträge mit Status (wartet / druckt / fertig / abgebrochen). ▲▼ Reihenfolge, ✕ entfernen, ↻ aktualisieren. **▶ Platte prüfen & nächsten Druck starten** startet den nächsten (mit Kamera-Prüfung). Ein gelber Hinweis „🧹 Platte abräumen“ erscheint, wenn ein Druck fertig ist. |
| **Verbrauch** | Filament (kg), Kosten, Anzahl Drucke, je Filament. ▸ **Verlauf** mit „Verlauf und Verbrauch leeren“. |
| **Geslicte Dateien** | alle Slices. Antippen öffnet die Vorschau, ✏️ umbenennen, 🗑 löschen. „Alle Slices löschen“ lässt die Warteschlange in Ruhe. |
| **Kamera-Prüfung** | **📷 Aktuelles Bild als „leere Platte“ speichern** – Vergleichsbild für die Prüfung vor dem Start |
| **Speicher** | Belegung; **🧹 Alte Aufträge aufräumen**, „Alles außer Warteschlange löschen“ |

---

## 9. Gerät: Drucker überwachen und steuern

<img src="bilder/geraet.jpg" width="240" align="right" alt="Gerät">

- **Kopf**: Druckername, Verbindungsstatus. **⇄ Drucker wechseln**, **✎ Verbindung** (Adresse, Zugangsdaten), **＋ Drucker**.
- **📷 Kamera an**: Livebild (wenn der Drucker eine Kamera hat).
- **Status**: Zustand, Datei, Fortschritt, Schicht, Restzeit, Temperaturen Düse/Bett/Bauraum.
- **⏸ Pause · ▶ Weiter · ■ Stopp · 💡 Licht** (Licht nur, wenn der Drucker es kann).
- **▸ Steuerung (experimentell)**: Geschwindigkeit (Leise / Normal / Sport / Ludicrous), Zieltemperaturen, Lüfter (je nach Drucker). **Übernehmen** schickt die Werte.
- **Dateien auf dem Drucker**: ▶ drucken (mit Kamera-Prüfung), 🗑 löschen, ↻ neu laden.

---

## 10. Einstellungen

<img src="bilder/einstellungen.jpg" width="240" align="right" alt="Einstellungen">

Alle Orca-Einstellungen. Ausführlich: [Einstellungen & Profile](einstellungen.md).

- Oben: **Prozess / Filament / Drucker**, darunter das **Profil** und **⇅ PC/Cloud**.
- **🔍 Suche** über alle Seiten (findet auch ausgeblendete Optionen), **💡** Tipps, **Modus**: Einfach / Erweitert / Experte / Entwickler.
- **Seiten-Reiter** und aufklappbare **Gruppen**. **ⓘ** zeigt den Orca-Hilfetext.
- **•** = ungespeicherte Änderung (gilt schon beim Slicen), **orange** = weicht vom Elternprofil ab, **↺** = zurücksetzen.
- Unten: **Verwerfen**, **Speichern** (aus einem Systemprofil wird ein eigenes Profil), **Löschen** (nur eigene Profile).

### ⇅ PC/Cloud: eigene Profile übernehmen
- **📦 Datei übernehmen**: `.orca_printer`, `.orca_filament`, ZIP, JSON oder ein Orca-Projekt (3MF). In OrcaSlicer am PC: *Datei › Exportieren › Preset-Bundle exportieren*. Danach **Jetzt auswählen** stellt alles ein.
- **Zurück zum PC**: „alle eigenen Profile als ZIP“, in Orca über *Datei › Importieren › Konfigurationen importieren*.
- **☁️ Orca Cloud (Beta, inoffiziell)**: mit E-Mail und Passwort anmelden, oder mit Google/Apple/GitHub: Der Browser zeigt danach „localhost – nicht erreichbar“, das ist richtig. Adresse kopieren und einfügen → **Anmeldung abschließen**. Dann **☁ → Handy** (holen) oder **Handy → ☁** (hochladen). In der Cloud wird nie etwas gelöscht oder ein neuerer Stand überschrieben.

---

## 11. Projekte speichern und exportieren

*Vorbereiten → ＋ → 📁 Projekte & Export*:
- **💾 Speichern**: alle Platten mit Teilen, Bemalung, Objekt-Einstellungen, Modifiern, Filamenten und Profilen. Liegt auf dem Server, also auf jedem Gerät verfügbar. **Öffnen** / 🗑 in der Liste.
- **⬇ 3MF für OrcaSlicer am PC**: aktuelle Platte als Orca-Projekt mit allen Profilen.
- **⬇ STL**: die Teile der aktuellen Platte, wie sie liegen.

---

## 12. Drucker verwalten

Tipp auf den **Druckerstatus oben rechts** (oder *Gerät → ⇄ Drucker wechseln*) öffnet die Druckerliste:
- **Wählen** wechselt den Drucker. Jeder Drucker hat eigene Profile, Filamente und Warteschlange.
- **✎** ändert die Verbindung, **🗑** entfernt den Drucker (Drucker aus der HA-Konfiguration nur dort).
- **＋ Drucker hinzufügen** startet den Assistenten: Hersteller → Modell/Düse → Verbindung (🔍 Im Netzwerk suchen, Verbindung testen).

Mehr: [Installation → Drucker einrichten](installation.md#3-drucker-einrichten).
