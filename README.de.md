<p align="center">
  <img src="images/dushu-logo.svg" alt="牍枢 Logo" width="120" height="120">
</p>

# Dushu (牍枢)

[简体中文](README.md) | [繁體中文](README.zh-TW.md) | [English](README.en.md) | [日本語](README.ja.md) | [한국어](README.ko.md) | [Español](README.es.md) | [Français](README.fr.md) | Deutsch | [Português](README.pt-BR.md) | [Русский](README.ru.md)

> **Belegtes Wissen. Begrenzte Zusammenarbeit.**

Dushu ist ein **persönlicher Wissensdatenbank-Agent** mit dem Fokus auf persönliche Datensouveränität und Unterstützung für die Zusammenarbeit mehrerer Personen.

Er vereint eine **private Wissensbasis, Fragen und Antworten mit Quellenangaben, Projektfortsetzung, pro Datensatz erzwungene Kollaborationsrechte, nachvollziehbare Aufgaben-Delegation und -Prüfung, Speicher-Governance** sowie konsistente Sicherung/Aktualisierung/Wiederherstellung in einer sofort einsatzbereiten Desktop-Anwendung für Windows, macOS und Linux. Persönliche Daten und Kollaborationsgrenzen bleiben stets unter der Kontrolle des Space-Eigentümers.

## Positionierung

Dushu ist ein Wissensdatenbank-Agent für Einzelpersonen, der zugleich die Zusammenarbeit mehrerer Personen unterstützt. Der persönliche Eigentümer verwaltet Wissensbasis, Projekte und Daten und kann langfristige Kollaborationsassistenten, temporäre Helfer und KI-Assistenten einladen, innerhalb ausdrücklich gewährter Grenzen gemeinsam Material zu suchen, Aufgaben zu übernehmen, Ergebnisse einzureichen und Prüfungen abzuschließen.

Die Materialien der Zielnutzer liegen oft verstreut in Notizen, Bürodokumenten und Gesprächen: Material ist nicht auffindbar, Projektkontext lässt sich nicht fortsetzen, Hilfe wird gewünscht, aber nicht alle Daten sollen geteilt werden, und bei delegierten Aufgaben ist unklar, wie weit sie sind und ob Ergebnisse übernommen wurden.

Dushu löst vier Probleme zugleich:

- **Auffindbares Material** — die lokale Wissensbasis bietet Fragen und Antworten mit Quellenangaben; Antworten führen zum Originaltext zurück, und bei unzureichender Evidenz wird ausdrücklich abgelehnt.
- **Fortsetzbarer Kontext** — eine neue Sitzung kann frühere Ziele, bestätigte Entscheidungen, offene Punkte und den jüngsten Fortschritt fortsetzen.
- **Autorisierbare Zusammenarbeit** — der Eigentümer erteilt Rechte pro Projekt oder pro Einzeldokument; Rechte werden sowohl auf dem Server als auch in Cognee ACL erzwungen und sind jederzeit widerrufbar.
- **Nachvollziehbare Aufgaben** — ein Satz wie „Lass Assistent XXX diesen Artikel prüfen“ erzeugt eine persistente Aufgabe, die bis zur Einreichung, Prüfung und Übernahme verfolgt wird.

„Persönlich“ bedeutet, dass Raum und Daten vom Eigentümer kontrolliert werden, nicht dass nur ein Anmeldekonto erlaubt ist. Cognee übernimmt Wissensmodellierung, Graph- und Vektorindizes, Abruf und Langzeitspeicher; Dushu liefert Desktop-Erlebnis, Identitätsprüfung, Datensatzautorisierung, Aufgabenstatus, Nachrichtenzustellung, Benachrichtigungen, Modell-Routing, Quellenprüfung und Audit.

## Zielnutzer

| Nutzer | Typisches Anliegen | Was Dushu bietet |
|---|---|---|
| Eigentümer des persönlichen Raums | Private Materialien, Projekte, Assistentenrechte und Ergebnisse zentral verwalten | Privater Raum, Projektfreigabe, Speicherzentrum, Aufgabenprüfung, Sicherung und Wiederherstellung |
| Langfristiger Kollaborationsassistent | In zugewiesenen Projekten Material suchen, Aufgaben übernehmen und Ergebnisse einreichen | Eigenes Konto, geteilte Projekte, Nachrichtenpostfach, Aufgabenbearbeitung und Einreichung |
| Temporärer Helfer | Nur einen zugewiesenen Artikel oder Materialsatz bearbeiten | Aufgabenspezifischer Snapshot, Minimalkonzession, automatischer Rechteentzug nach Aufgabenende |
| KI-Assistent | Prüfungs-, Zusammenfassungs- und ähnliche Aufgaben in begrenztem Kontext ausführen | Eingeschränkte Dienstidentität, persistente Warteschlange, Evidenzbeschränkungen, Ergebnisse immer zur Prüfung |

Die Zusammenarbeit ist für persönliche Räume mit 2–10 Mitgliedern ausgelegt. LAN-Zusammenarbeit ist standardmäßig deaktiviert; erst nach ausdrücklicher Aktivierung durch den Eigentümer können gepaarte Geräte per HTTPS zugreifen, und Dienste werden nie ins öffentliche Internet gestellt.

## Anforderungen an die Freigabe

- **Standardmäßig privat, ausdrücklich freigeben**: Neu importierte Materialien sind standardmäßig nur für den Eigentümer sichtbar; jede Freigabe muss vom Eigentümer ausgehen und den Umfang bestätigen.
- **Rechte pro Datensatz, Rollen sind nur Vorlagen**: Freigaben erfolgen pro Datensatz mit getrennten Rechten für read, write, delete und share. Vor der Freigabe muss ausdrücklich gezeigt werden, „welche Projekte es sehen, ob es aktualisiert, gelöscht oder erneut freigegeben werden kann“ — nicht nur ein abstrakter Rollenname.
- **Minimal notwendiger Umfang**: Nur die für eine Aufgabe nötigen Materialien freigeben. Einzelartikel-Delegation nutzt einen unabhängigen Aufgaben-Eingabedatensatz als Sicherheitsgrenze; Helfer können nur ausdrücklich angehängte Materialien abrufen und sehen keine anderen privaten Inhalte.
- **Durch Datenklassifikation begrenzt**: L1-Materialien dürfen nach Autorisierung Cloud-Modelle nutzen; L2-Materialien werden standardmäßig lokal verarbeitet und erfordern für Cloud-Nutzung eine Einzelautorisierung mit minimierter Evidenz; L3-Materialien verlassen niemals das lokale Gerät und gelangen nicht in den geteilten Abrufbereich.
- **Keine Weitergabe von Zugangsdaten**: Passwörter, private Schlüssel, Zugriffstoken, Wiederherstellungscodes und andere sensible Zugangsdaten werden vor dem Import abgelehnt und dürfen nie in geteilte Datensätze gelangen.
- **Weiterfreigabe und Löschen standardmäßig aus**: Kollaborateure, Einreicher und Nur-Lese-Mitglieder dürfen standardmäßig weder löschen noch weiterfreigeben; Mitgliederverwaltung, Rechteänderungen und Sicherheitseinstellungen sind dem Eigentümer vorbehalten.
- **Jederzeit widerrufbar**: Der Widerruf aktualisiert sofort ACLs, erhöht die Rechteversion, leert Abrufcaches und invalidiert alte Sitzungen, sodass die nächste Anfrage abgelehnt wird. Einmalige Berechtigungen werden beim Schließen oder Ablauf einer Aufgabe automatisch widerrufen.
- **Freigabe verändert Originale nicht**: Kollaborative Änderungen erzeugen neue Versionen unter Beibehaltung der stabilen Quell-ID und des Inhalts-Hashes; Einreichungen auf Basis veralteter Basis-Hashes werden abgelehnt, sodass fremde Inhalte nie still überschrieben werden.

## Funktionen

- **Vertrauenswürdige persönliche Wissensbasis**: Import von TXT, Markdown, PDF, DOCX und manuellen Notizen; hybride Suche nach exaktem Text, Semantik, Beziehungen, Mehrfachsprüngen und Zeit; faktische Aussagen werden Dokumenten und Originalabschnitten zugeordnet; bei unzureichender Evidenz lautet die Antwort „keine verlässliche Grundlage gefunden“ statt erfundener Fakten.
- **Projektfortsetzung**: Jedes Projekt und jede Sitzung hat einen klaren Materialumfang; eine neue Sitzung setzt die letzte Arbeit mit einem Klick fort und liefert aktuelles Ziel, bestätigte Entscheidungen, offene Punkte, jüngsten Fortschritt und vorgeschlagene nächste Schritte; widersprüchliche Fakten werden als aktuell, historisch oder strittig angezeigt statt still überschrieben.
- **Kontrollierte Zusammenarbeit mehrerer Mitglieder**: Jedes Mitglied hat ein eigenes Konto; Rollen sind nur Rechtevorlagen, der tatsächliche Zugriff wird pro Datensatz-ID sowohl auf dem Server als auch in Cognee ACL erzwungen; Widerruf wirkt ab der nächsten Anfrage und invalidiert alte Sitzungen sowie gepaarte Geräte; Einzelartikel-Delegation nutzt einen unabhängigen Aufgaben-Eingabedatensatz als Sicherheitsgrenze.
- **Nachvollziehbare Aufgaben-Delegation und -Prüfung**: Erkennt Verantwortliche, Aufgabentyp, Materialumfang und Frist aus natürlicher Sprache und fragt bei Mehrdeutigkeit zuerst nach; die Bestätigungskarte zeigt Autorisierungsumfang und Folgen ausdrücklich; Aufgaben, Nachrichten und Benachrichtigungen sind persistent und idempotent; Einreichen ist nicht Abschließen — der Eigentümer muss jeden Punkt prüfen, bevor geschlossen wird, und abgelehnte/abgebrochene/abgeschlossene Aufgaben werden nie still wieder geöffnet.
- **Artikelprüfung**: Prüft standardmäßig nur interne Logik, Datenkonsistenz und Konsistenz mit vorhandenen Quellenangaben; jeder Berichtspunkt enthält Originalstelle, Auszug, Kategorie, Schweregrad, Erklärung, Vorschlag und Evidenz; Originale werden standardmäßig nicht verändert, übernommene Punkte erzeugen eine neue Dokumentversion mit Prüfprotokoll.
- **Speicher-Governance**: Sitzungsmodi temporär, Standard und Lernen; Vorschau vor explizitem Speichern; Speicherkorrekturen bevorzugen die Änderung des Quell-Faktdokuments und den anschließenden Neuaufbau abgeleiteter Erinnerungen; Export verschlüsselter Speicherpakete sowie mehrstufige Löschquittungen, die logisches Löschen, Cache-Bereinigung, Originalentfernung, Verlaufsbereinigung, physische Kompaktierung und Sicherungsrotation unterscheiden.
- **Datenschutz und Datenklassifikation**: L1-Materialien dürfen nach Autorisierung Cloud-Modelle nutzen; L2-Materialien bleiben standardmäßig lokal, Cloud-Nutzung nur mit Einzelautorisierung und minimierter Evidenz; L3-Materialien verlassen nie das Gerät; Passwörter, private Schlüssel, Tokens und Wiederherstellungscodes werden vor dem Import abgelehnt; abgerufene Inhalte gelten stets als nicht vertrauenswürdige Daten, und ohne menschliche Bestätigung werden keine externen Aktionen ausgeführt.
- **Protokolle ohne Inhalte als Standard**: Protokolle speichern nur Status, Dauer, Fehlerkategorie und Routing-Metadaten — niemals Abfragen, Antworten, Dokumente, Aufgabeninhalte oder Modellausgaben.
- **Unveränderliche Originale und Wiederherstellbarkeit**: Jede Änderung erzeugt eine neue Version mit stabiler Quell-ID und Inhalts-Hash; Einreichungen mit veraltetem Basis-Hash werden abgelehnt; verschlüsselte Sicherungen umfassen Originale, Metadaten, Indizes und Löschregister; vor der Wiederherstellung wird das Löschregister erneut abgespielt, damit Gelöschtes nicht zurückkehrt; Update-Pakete werden signaturgeprüft, bei Fehlern werden Programm und Speicher als Einheit zurückgerollt.
- **Plattformübergreifende Desktop-Erfahrung**: Windows, macOS und Linux; der lokale Kerndienst ist der einzige Schreiber, und die Oberfläche greift nur über die lokale Loopback-API zu; Deinstallation behält Benutzerdaten standardmäßig.

## Oberflächenvorschau

Die Oberfläche basiert auf dem Raft Design System. Screenshots liegen in `prototype/shots/` (1440×900).

| Chat und Aufgabenbestätigung | Aufgabencenter und Prüfung |
|---|---|
| ![Chat](prototype/shots/chat-1440.png) | ![Aufgaben](prototype/shots/tasks-detail-1440.png) |

| Projekte und Materialien | Speicher und Datenschutz |
|---|---|
| ![Projekte](prototype/shots/projects-doc-1440.png) | ![Datenschutz](prototype/shots/privacy-1440.png) |

## Verzeichnisstruktur

```text
.
├─ core/          Lokaler Kerndienst: API, Authentifizierung, ACL, Aufgaben, Nachrichten, Abruforchestrierung, Sicherung/Wiederherstellung, Migrationen
├─ prototype/     Desktop-UI: React 19 + Vite + TypeScript + Tailwind v4 + Raft UI, Tests und Screenshots
├─ src-tauri/     Tauri-2-Desktop-Shell: rahmenloses Fenster, Sidecar-Überwachung, Installer und lifecycle-Crate
├─ scripts/       Online-Installation, Runtime-Paketierung, Installations-/Upgrade-Prüfung, Coverage und Verifikationsskripte
├─ docs/          PRD, Benutzerhandbuch, UI-Design, Modulkarte, Meilensteine, Fehlerregister und Nachverfolgung
├─ plans/         Schrittweiser Umsetzungsplan und Verifikationsanforderungen
├─ tests/         Bereinigte Fixtures und Offline-Evaluationsdaten
├─ 项目索引.md    Repository-Index: Dokumenteinstiege, Verzeichnisaufgaben, Code-Schnellreferenz
├─ 项目记忆.md    Sitzungsübergreifendes Projektgedächtnis: Architektur, Invarianten, aktueller Stand, offene Punkte
├─ AGENTS.md      Betriebsvertrag des Repositories
├─ package.json   Root-Tauri-CLI und Orchestrierungsskripte
└─ LICENSE        MIT
```

Generierte Ausgaben wie `src-tauri/resources/runtime/`, `src-tauri/target/`, `prototype/node_modules/`, `prototype/dist/`, `prototype/coverage/`, `core/.venv/` und `artifacts/` sind durch `.gitignore` ausgeschlossen und werden nicht eingecheckt.

## Dokumentation

Die meisten Dokumente sind derzeit auf vereinfachtem Chinesisch verfasst; die Links verweisen auf die Quelldokumente.

| Dokument | Inhalt |
|---|---|
| [项目索引](项目索引.md) | Dokumenteinstiege, Verzeichnisaufgaben, Schnellreferenz zu Kerncode und Skripten, häufige Befehle |
| [项目记忆](项目记忆.md) | Produktpositionierung, Architektur, Sicherheits- und Dateninvarianten, aktueller Stand, letzte Änderungen und offene Punkte |
| [UI 设计](docs/UI设计.md) | Designprinzipien, Layout und Routen, Interaktionspunkte je Seite, Screenshots und Abnahmeregeln |
| [模块地图](docs/模块地图.md) | Zuständigkeiten von Frontend/Backend/Rust, API-Gruppen, typische Datenflüsse und Änderungslokalisierung |
| [里程碑](docs/里程碑.md) | Meilensteinstand, Planfortschritt, zentrale Nachweise, Release-Einträge und Blocker |
| [错误台账](docs/错误台账.md) | Fehlerantwort-Konventionen, Fehlercode-Katalog, Benutzermeldungen und Wartungsregeln |
| [用户手册](docs/用户手册.md) | Rechte, Datenschutzstufen, Import, Sicherung/Wiederherstellung, signierte Updates und Deinstallation |
| [P0 追踪台账](docs/p0-traceability.md) / [P0 收口状态](docs/p0-closure-status.md) | Anforderungsnachverfolgung und Abschlussnachweise |

## Online-Installation (Windows / PowerShell)

Führen Sie die folgende Ein-Zeilen-Anweisung in PowerShell aus, um die neueste Dushu-Version von GitHub Releases herunterzuladen, ihre SHA-256-Prüfsumme zu verifizieren und sie still für den aktuellen Benutzer zu installieren (ohne Administratorrechte):

```powershell
irm https://raw.githubusercontent.com/lichuhui/dushu/main/scripts/install.ps1 | iex
```

Für eine bestimmte Version setzen Sie vor dem Befehl `$env:DUSHU_VERSION = 'v0.0.0'`. Für ein eigenes Installationsverzeichnis setzen Sie `$env:DUSHU_INSTALL_DIR`.

## Schnellstart (PowerShell 7)

Voraussetzungen: Node.js 22+, Rust stable, uv und Python 3.12 (`scripts/prepare-runtime.ps1` bereitet die private Runtime vor). Die folgenden Befehle verwenden PowerShell 7; unter macOS / Linux nutzen Sie `pwsh` oder entsprechende Befehle in Ihrer Shell.

```powershell
# 1. Abhängigkeiten installieren
npm install                                # Root: Tauri CLI
npm --prefix prototype ci                  # Frontend-Abhängigkeiten
uv --directory core sync --frozen          # private Umgebung des Kerndienstes

# 2. Frontend im Browser ansehen (http://127.0.0.1:5173)
npm --prefix prototype run dev

# 3. Desktop-Shell starten (Entwicklungsmodus)
npm run tauri -- dev

# 4. Tests und Prüfungen ausführen
npm --prefix prototype run build
npm --prefix prototype run lint
npm --prefix prototype run test -- --run
uv --directory core run --frozen pytest -q
cargo test --manifest-path src-tauri/lifecycle/Cargo.toml
cargo test --manifest-path src-tauri/Cargo.toml

# 5. Release-Installer bauen
pwsh -NoProfile -File scripts/prepare-runtime.ps1 -Force
npm --prefix prototype run build
npm run tauri -- build
# Ausgabe: Plattform-Installer unter src-tauri/target/release/bundle/ (z. B. Windows NSIS)

# 6. Installations-/Upgrade-/Deinstallations-Roundtrip prüfen
pwsh -NoProfile -File scripts/test-install.ps1 -Suite RuntimePoc
```

Beim Ausführen von `npm run tauri -- build` im Repository-Root ruft `src-tauri/tauri.conf.json` `npm --prefix prototype run build` auf und verwendet `../prototype/dist` als Frontend-Ausgabeverzeichnis.

## Verifikationsskripte

`scripts/verify.ps1` unterstützt mehrere Prüfsuiten (`Baseline`, `DesktopLifecycle`, `SecurityBoundary`, `BackupRestoreUpdate`, `Release` usw.). Nicht ausgeführte oder fehlgeschlagene Prüfungen werden nie als bestanden gewertet. Weitere Einschränkungen stehen in `AGENTS.md`, `docs/用户手册.md` und `plans/dushu-plan-01.md`.

## Mitwirken

Issues und Pull Requests sind willkommen. Vor dem Einreichen bitte Folgendes sicherstellen:

- **Zuerst den Vertrag lesen**: `AGENTS.md`, `docs/牍枢（Dushu）个人知识库智能体 PRD.md` und `plans/dushu-plan-01.md` lesen; Änderungen müssen zum aktuellen P0-Umfang und zur Produktpositionierung passen, ohne Funktionen außerhalb des Umfangs hinzuzufügen oder bestehende Technologieentscheidungen zu ersetzen.
- **Änderungen fokussiert halten**: Ein Beitrag löst ein klares Problem und ein Schritt ändert höchstens 15 Dateien; für größere Funktionen oder Architekturänderungen zuerst ein Issue mit Ziel, Umfang und Prüfplan öffnen und Einigung abwarten.
- **Sicherheits- und Dateninvarianten einhalten**: Echter Nutzerkontext, einziger Schreiber, doppelte Erzwingung durch Server und Cognee ACL, Grenze der Einzelartikel-Delegation, Datenklassifikation, unveränderliche Originale, Aufgabenprüfung, nicht vertrauenswürdige Abrufinhalte, inhaltsfreie Protokolle, erneutes Abspielen des Löschregisters und asynchrone Zuverlässigkeit dürfen nicht verletzt werden.
- **Nur echte Tests und Nachweise**: Vor dem Einreichen die relevanten Build-, Lint- und Testbefehle ausführen (Frontend `build` / `lint` / `test`, Kern `pytest` / `ruff`, `cargo test` usw.); Coverage der Kernmodule mindestens 80 %; Nachweise für Rechte, Widerruf, Löschen und Wiederherstellung müssen echten persistenten Speicher nutzen, keine Mocks; nicht ausgeführte oder fehlgeschlagene Prüfungen nicht als bestanden angeben.
- **Nur bereinigte Daten**: Tests und Beispiele dürfen nur bereinigte Stichproben aus `tests/fixtures/` verwenden; neue Fixtures müssen in `tests/fixtures/manifest.json` (mit `sha256` und Bytegröße) eingetragen werden; keine echten persönlichen Daten, Schlüssel, Tokens, Zugangsdaten oder Produktionskonfiguration einchecken; destruktive Experimente nur in Wegwerf-Datenverzeichnissen.
- **Abhängigkeiten exakt pinnen**: Neue oder aktualisierte Abhängigkeiten müssen auf exakte Versionen (`==`) festgelegt und zusammen mit den Lockdateien (`core/uv.lock`, `prototype/package-lock.json`) aktualisiert werden; gleitende Versionen sind verboten.
- **UI- und Textkonventionen befolgen**: Benutzerdokumentation, UI-Texte und Fehlermeldungen auf vereinfachtem Chinesisch, Code-Bezeichner und Protokollschlüssel auf Englisch; Raft-UI-Komponenten und Design-Tokens nicht ersetzen; Zustände nie nur durch Farbe darstellen, Kernabläufe vollständig per Tastatur bedienbar; Fehlermeldungen müssen umsetzbare Hinweise geben, Diagnosedetails nur in bereinigte Protokolle.
- **Keine generierten Ausgaben einchecken**: `src-tauri/target/`, `src-tauri/resources/runtime/`, `prototype/node_modules/`, `prototype/dist/`, `prototype/coverage/`, `core/.venv/`, `artifacts/`, `.plan-backups/` usw. sind lokale Erzeugnisse und gehören nicht ins Repository.
- **Sicherheitslücken privat melden**: Sicherheits- oder Datenschutzlücken nicht in einem öffentlichen Issue offenlegen, sondern zuerst die Maintainer privat kontaktieren und nach der Behebung öffentlich diskutieren.
- **Beitragslizenz**: Mit dem Einreichen eines Beitrags stimmen Sie der Veröffentlichung unter Dushus MIT-Lizenz zu und bestätigen, die nötigen Rechte zu besitzen; Code oder Material Dritter muss Quelle und Lizenz angeben und darf nicht mit MIT kollidieren.

## Danksagung

Dushu steht auf den Schultern der Open-Source-Community und dankt besonders zwei Projekten:

- **[Cognee](https://github.com/topoteretes/cognee)** — Open-Source-Wissensspeicher-Engine, die Dushu Wissensmodellierung, Graph- und Vektorindizes, hybride Suche, Langzeitspeicher und datensatzbezogene Rechteverwaltung liefert und die Grundlage der privaten Wissensschicht bildet. Danke an das Cognee-Team und die Community für den Ausbau offener Wissensspeicher-Infrastruktur.
- **[Raft Design System](https://github.com/botiverse/raft-design)** — Open-Source-Designsystem und UI-Komponentenbibliothek, die Dushu eine einheitliche Sprache für Desktop-Layout, Komponenten und Interaktion gibt. Danke an das Raft-Team und die Community für den offenen Austausch in Design und Engineering.

Ebenso Dank an alle Maintainer der vorgelagerten Abhängigkeiten. Jedes Open-Source-Projekt Dritter folgt seiner eigenen Lizenz.

## Lizenz

Dushu ist als Open Source unter der [MIT](LICENSE)-Lizenz verfügbar.