<p align="center">
  <a href="README.md">🇬🇧 English</a> &nbsp;|&nbsp; <strong>🇭🇺 Magyar</strong>
</p>

<h1 align="center">OpenScope-2C53T PC-Link Cockpit</h1>

<p align="center">
  <strong>A zsebméretű FNIRSI 2C53T-ből valódi, egyidejű 3-az-1-ben asztali műszer a gépeden.</strong>
</p>

<p align="center">
  <a href="https://github.com/BockTomi/OpenScope-2C53T-PCLink/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/BockTomi/OpenScope-2C53T-PCLink/ci.yml?branch=main&label=CI&style=flat-square" alt="CI állapot"></a>
  <img src="https://img.shields.io/badge/Rendszer-Windows%20%7C%20macOS%20%7C%20Linux-38bdf8?style=flat-square" alt="Platformok">
  <img src="https://img.shields.io/badge/Python-3.10%2B-3776ab?style=flat-square&logo=python&logoColor=white" alt="Python 3.10+">
  <img src="https://img.shields.io/badge/Fel%C3%BClet-HU%20%E2%87%84%20EN-22c55e?style=flat-square" alt="Kétnyelvű felület">
  <a href="LICENSE"><img src="https://img.shields.io/badge/Licenc-GPL--3.0-f59e0b?style=flat-square" alt="GPL-3.0"></a>
</p>

<p align="center">
  <b><a href="#telepítés-windows-macos-linux">Telepítés</a></b> ·
  <b><a href="#a-kezelőfelület-és-a-plusz-oszcilloszkóp-funkciók">Kezelőfelület &amp; Szkóp extrák</a></b> ·
  <b><a href="#fej-kalibrálás--erősítő-bemérés">Fej kal. &amp; Erősítő bemérés</a></b> ·
  <b><a href="#esp32-s3-hordozható-wifi-híd-laptop-nélkül">ESP32-S3 WiFi-híd</a></b> ·
  <b><a href="#firmware-flashelés">Firmware frissítés</a></b> ·
  <b><a href="#elektromos-biztonság">Biztonság</a></b> ·
  <b><a href="firmware_patch/BUILD.md">Fordítás forrásból</a></b>
</p>

<p align="center">
  <img src="docs/images/cockpit-main-hu.png" alt="OpenScope-2C53T PC-Link Cockpit — élő 2 csatornás oszcilloszkóp, leválasztott multiméter, FFT spektrum és jelgenerátor egyszerre" width="100%">
</p>

---

## Miért készült ez a projekt?

A **FNIRSI 2C53T** ár-érték arányban szuper kis kézi műszer, a [`DavidClawson/OpenScope-2C53T`](https://github.com/DavidClawson/OpenScope-2C53T) nyílt firmware pedig már hatalmasat dobott rajta rendes triggereléssel, nyílt FPGA-val és átlátható menükkel.

Munkapadon viszont még mindig hiányzott belőle pár dolog, ami egy komolyabb asztali szkópban alap:
- **Gyárilag USB-n csak képernyőmentést lehet lehúzni** — nincs élő nézet PC-n, nincs távvezérlés, nincs hosszabb adatmentés.
- **Mindig választani kellett egy módot** — vagy szkópoztál, *vagy* multimétereztél, *vagy* a jelgenerátort állítottad.
- **Nem voltak PC-s kurzorok, matek csatornák, zajszűrés, fej-kalibráló segéd vagy protokoll-dekóderek**, sem kényelmes **erősítő bemérő** (Bode-görbe, RMS teljesítmény, klippelés).

Az **OpenScope-2C53T PC-Link Cockpit** pont ezeket teszi bele. Egyetlen USB-C kábellel rádugod a gépre, és a 2C53T **valódi, egyidejű 3-az-1-ben műszerré** válik: egyszerre fut a 2 csatornás oszcilloszkóp, a galvanikusan leválasztott 12-funkciós multiméter és a jelgenerátor — egy 60 FPS-es, kétnyelvű (**HU ⇄ EN**) felületen, amit a felső sávból 1 kattintással (**`📶 WiFi`**) meg is oszthatsz telefonra vagy tabletre.

> [!WARNING]
> **Kizárólag FNIRSI 2C53T-hez!** Ne flasheld 2C23T-re, 2C53P-re vagy más típusra.
>
> **ÁLLJ — Új firmware felrakása előtt KÖTELEZŐ lementeni a 4 KB-os gyári kalibrációt (`0x08006000`) ÉS ellenőrizni a CRC32-t!** Minden 2C53T kalibrációja egyedi, felülírás után nem állítható vissza — lásd a [0. lépés: Kötelező mentés és CRC/SHA-256 ellenőrzés](#firmware-flashelés) részt!

---

## A kezelőfelület és a plusz oszcilloszkóp-funkciók

<p align="center">
  <img src="docs/images/cockpit-scope-extras.png" alt="Plusz oszcilloszkóp funkciók: külön eltolt CH1/CH2 görbék, lila CH1-CH2 Matek görbe, húzható T1/T2 és V1/V2 kurzorok, DSP zajszűrés és élő FFT" width="100%">
</p>

A felület úgy épül fel, mint egy igazi asztali labor-oszcilloszkóp — minden fontos beállítás közvetlenül egérrel vagy egy kattintással kézre áll:

### 1. Interaktív 60 FPS Oszcilloszkóp vászon & extrák
- **Közvetlen egérrel húzható vezérlés a képen:**
  - A bal szélen lévő sárga **`1`** és kék **`2`** 0 V-os nyilakat szabadon húzhatod fel-le (dupla kattintással azonnal középre áll, vagy a **`Középre`** / **`Szét ±2`** gombokkal egy mozdulattal szétválaszthatod a két jelet).
  - A jobb szélen lévő **`T`** trigger-nyíl pontosan a hardveres trigger-szintet állítja, élő volt-kijelzéssel (**`0 V`** és **`50%`** gyorsgombokkal, visszaugrás-védelemmel).
  - **Egérgörgős időalap-zoom** közvetlenül a szkóp képén (`200 ns/div` – `50 ms/div` gyári 1-2-5 léptékben).
- **Csatornánként független X-Zoom (`X 1×` – `16×`):** A *Csatornák* kártyában külön nagyíthatsz vízszintesen a CH1-re és a CH2-re, miközben a hardver mindkét csatornát egyszerre, fázishelyesen rögzíti.
- **Interaktív kurzorok (`T1 / T2` és `V1 / V2`):** A **`Kurzorok`** pipával megjelenő szaggatott vonalakat egérrel húzhatod a hullámformán — a felső sáv azonnal számolja a **`Δt`**, **`1/Δt` (Hz)** és **`ΔV`** értékeket.
- **Élő Matek csatorna (`SUB / ADD / MUL`):** Lila színnel rajzolja a **`CH1 − CH2`** (differenciál / hidalt BTL), `CH2 − CH1`, `CH1 + CH2` vagy `CH1 × CH2` görbét saját `Vpp / Vrms / Vavg` mérősávval.
- **3 lépcsős Zajszűrés és kijelzés-stabilizálás (`Zajszűrés` sor):**
  - **Fázishű DSP Aluláteresztő szűrő (`Ki` / `Enyhe` / `Közepes` / `Erős`):** 3-, 5- és 9-pontos szimmetrikus szűrő, ami kisimítja a 8-bites ADC kvantálási zaját az élek eltolása nélkül.
  - **PC-s többképkockás átlagolás (`Avg 1× / 4× / 8× / 16×`):** Periodikus jeleknél $\sqrt{N}$-nel csökkenti a véletlen zajt (léptékváltáskor automatikusan törli a puffert, így sosem kenődik el a kép).
  - **Adaptív számkijelzés-stabilizálás (`✓ Stabil`):** Megszünteti a `Vpp / Vrms / Vavg / Freq / Duty` idegesítő villogását, de ha új mérőpontra érinted a szondát (>28% ugrás), késleltetés nélkül azonnal ráugrik.
  - **Hardveres FPGA mintavétel (`Acquire`):** Élőben kapcsolható **`Normal`**, **`Peak Detect`** (elkapja a rövid tűimpulzusokat is) és **`Average`** a nyílt FPGA-ban.

### 2. Felső vezérlősáv — Rögzítés, Export & 1 kattintásos WiFi
- **`RUN / STOP`, `SINGLE`, `AUTO`** + **`Szkóp + DMM`** egyidejű üzemmód kapcsoló.
- **`● Felvétel` & `Felvételek`:** Szinkronban menti lemezre a szkóp képkockákat és a multiméter méréseit, idővonalon visszatekerhető, és exportálható **CSV / NPZ / DMM CSV** formátumba — plusz 1 kattintásos **`PNG`** képmentés.
- **`⬆ FW` (Beépített Firmware frissítő):** Egy kattintással ellenőrzi és letölti a legfrissebb firmware-t a GitHub repóból (automatikus **SHA-256 + műszeres CRC32 ellenőrzéssel**), vagy betölthetsz bármilyen saját helyi `.bin` fájlt, és a felületen belül, élő folyamatjelzővel fel is flasheli USB-C-n — a PC-Link közben tisztán átadja a soros portot, majd újracsatlakozik.
- **`📶 WiFi` (1 kattintásos hálózati megosztás):** Újraindítás nélkül megnyitja a helyi hálózati címedet (pl. `http://192.168.x.x:8765`), rákattintva vágólapra másolja, így telefonról vagy tabletről is élőben nézheted/vezérelheted azonos WiFi-n. Kikapcsoláskor a LAN port azonnal bezáródik.
- **`Demo` & `HU ⇄ EN`:** Műszer nélkül is végigpróbálható minden nézet, és élőben váltható a magyar/angol nyelv.

### 3. Jobb oldali műszerfal — Mindig kéznél lévő 3-az-1-ben
- **Leválasztott Multiméter kártya (`SD7502`):** Nagy, messziről is olvasható számok, `HOLD` / `REL` / `RST`, élő `Min / Max`, zöld **`TREND`** grafikon, mind a 11–12 mérési mód élőben kapcsolható szkópozás közben is, plusz 1 kattintásos **teljes képernyős DMM** nézet.
- **Csatornák / Időalap & Trigger / Jelgenerátor (`GEN`):** Teljes távvezérlés minden csatornabeállításra, triggerre (mód, él, szint, X-pozíció) és a párhuzamosan futó beépített jelgenerátorra (`Sine`, `Square`, `Triangle`, `Sawtooth`, `Pulse`, `Noise`, `25 kHz`-ig, `3.3 Vpp`-ig).

### 4. Lenyitható alsó elemző panel (4 fül)
- **`FFT Spectrum`:** Élő dBV spektrum (`Hann`, `Hamming`, `Blackman`, `Rect`) CH1-re, CH2-re vagy Matekra, pontos csúcsfrekvenciával és közelítő THD%-kal.
- **`Protokoll-dekóder`:** 5 szoftveres dekóder időbélyegzett táblázattal — **CAN 2.0A/B** (125k–1M bit-destuffing + CRC-15), **LIN 1.3/2.x**, **UART**, **I2C** és **SPI**.
- **`Erősítő bemérés`** és **`Fej kalibrálás`** — lásd lentebb! *(A `⤢` gombbal nagyítható, teljes képernyőn pedig a szkóp kép felfelé összehúzódik, hogy semmi ne csússzon le.)*

---

## Fej kalibrálás & Erősítő bemérés

| 1 kattintásos Fej kalibrálás (`Fej kalibrálás`) | Erősítő bemérés (`Erősítő bemérés`) |
|---|---|
| ![Élő fej kalibrálás nagyított sarok-összehasonlítással és útmutatóval](docs/images/cockpit-probe-cal.png) | ![Erősítő bemérés 20 Hz - 20 kHz Bode görbével, RMS teljesítménnyel, DC offsettel és slew rate-tel](docs/images/cockpit-amp-bench.png) |
| Automatikusan bekapcsolja a beépített **1 kHz / 3.0 Vpp** négyszögjelet (`GEN`) és beállítja a szkópot. Mindig a nyers, szűretlen élen méri és nagyítva mutatja a szonda sarkát az ideális négyszögjelhez képest, kiemeli az **Alul / Optimális / Túlkompenzált** állapotot, szól ha az **1× / 10× kapcsoló** nem egyezik, tud 0 V nullpont-ellenőrzést, kilépéskor pedig visszaállít mindent. | Bármilyen erősítőhöz (**sima egyvégű `CH1`/`CH2`** és **hidalt `BTL: CH1 − CH2`** mód is): automata **20 Hz – 20 kHz Bode-sweep** (`-3 dB` határfrekvenciák és egyenesség), élő és ramp **RMS teljesítmény** (`8 / 4 / 2 / 1 Ω`, `1% / 10%` klippelés figyelés), valós hatásfok (`η %`) a leválasztott DMM-mel, kimeneti DC offset, 1 kHz Slew Rate és **1 kattintásos nyomtatható HTML/SVG jegyzőkönyv**. |

---

## Egyesített egyedi firmware (`firmware_bin/` & `firmware_patch/`)

Minden a saját egyesített `OpenScope-2C53T` firmware buildünkre épül (a kész, SHA-256-tal ellenőrzött `.bin` fájlok már benne vannak a repóban):
- **Nyílt FPGA (`ownfpga`) + teljes 12-funkciós multiméter** egyetlen binárisban.
- **Egyidejű Szkóp + Leválasztott DMM:** Szkóp módban is életben tartja a `PC11` + `USART2` ágat a CH1/CH2 relék megzavarása nélkül, és a 2C53T LCD-jén is mutat egy kompakt élő DMM kijelzést.
- **Párhuzamos távoli Jelgenerátor (`GEN`)** + **gyári 0 V nullpont export**.

---

## Telepítés (Windows, macOS, Linux)

Csak **Python 3.10+** kell hozzá. A GPL-3.0-s OpenScope protokoll (`openscope/`) már be van csomagolva — nem kell külön semmi mást klónozni.

> [!NOTE]
> **Platform teszteltség:** Jelenleg **Linuxon** van élesben, valódi FNIRSI 2C53T hardveren letesztelve. A **Windows** és **macOS** telepítő-, indító- és flashelő szkriptek elkészültek és az automata CI tesztek lefutnak rajtuk, **de fizikai Windows és macOS gépen még nincsenek tesztelve** — ha kipróbálod, minden visszajelzést szívesen fogadunk!

### Windows (10 / 11)
1. Telepítsd a [Python 3.10+](https://www.python.org/downloads/) csomagot — mindenképp pipáld be az **"Add Python to PATH"** jelölőnégyzetet!
2. Klónozd a repót, vagy töltsd le ZIP-ben és csomagold ki.
3. Kattints duplán az **`install_windows.bat`** fájlra — létrehozza a `.venv` környezetet, feltelepíti a függőségeket, és kiteszi az **OpenScope-2C53T PC-Link** ikont az Asztalra.
4. Indítás az asztali ikonnal vagy a **`start_windows.bat`** fájllal *(a WiFi megosztást bármikor kapcsolhatod a felületről a `📶 WiFi` gombbal; hardver nélkül: `--demo`)*.

> [!TIP]
> Windows 10 és 11 alapból felismeri az Artery AT32 Virtual COM Portot (`VID:2E3C PID:5740`) a beépített `usbser.sys` driverrel — nem kell külön USB drivert vadászni.

### macOS (Apple Silicon és Intel)
1. Legyen telepítve Python 3.10+ (`brew install python` vagy python.org).
2. Ha ZIP-ből csomagoltad ki, Terminálban egyszer adj futtatási jogot:
   ```bash
   chmod +x install_macos.command start_macos.command flash_macos.command
   ```
3. Dupla kattintás az **`install_macos.command`**-ra, majd indítás a **`start_macos.command`** fájllal.

### Linux (Ubuntu / Pop!_OS / Debian / Arch / Fedora)
```bash
git clone https://github.com/BockTomi/OpenScope-2C53T-PCLink.git
cd OpenScope-2C53T-PCLink
chmod +x install_linux.sh start_linux.sh flash_linux.sh
./install_linux.sh
```
- Ha a telepítő kéri, egyszer add hozzá magad a `dialout` csoporthoz (`sudo usermod -aG dialout $USER`, majd kijelentkezés/bejelentkezés) a `sudo` nélküli USB-hozzáféréshez.
- Indítás az alkalmazás-menüből (**OpenScope-2C53T PC-Link**) vagy `./start_linux.sh` (`--demo` műszer nélkül).
- Ha a **`📶 WiFi`** módot használod és a Linux tűzfal (`ufw`) megfogja a telefonod/tableted, egyszer engedélyezd a `8765`-ös portot:
  ```bash
  sudo ufw allow 8765/tcp comment "OpenScope-2C53T PC-Link WiFi"
  ```

---

## Firmware flashelés

> [!CAUTION]
> ### 0. lépés (KÖTELEZŐ minden első firmware-csere előtt!): Gyári kalibráció mentése & CRC32 ellenőrzés
> Ha a 2C53T-den még **gyári FNIRSI firmware** van (vagy még nincs meg a kalibrációs mentésed), **ezt SEMMIKÉPP ne hagyd ki!**
> 1. Kövesd a hivatalos [`OpenScope-2C53T` kalibráció-mentési útmutatót](https://github.com/DavidClawson/OpenScope-2C53T/blob/main/docs/install.md#back-up-your-factory-calibration-first) a **`caldump`** segítségével IAP módban (`MENU + Power`).
> 2. Mentsd el a **4 KB-os kalibrációs fájlt (`0x08006000`) legalább két külön helyre** (pl. gép + felhő / pendrive).
> 3. **CRC32 ellenőrzés:** Ellenőrizd, hogy a **2C53T kijelzőjén kiírt CRC32** pontosan megegyezik-e a lementett 4 KB-os `.bin` fájl CRC32 értékével!
>    ```bash
>    # Linux / macOS / Windows (Python) — lementett kalibráció CRC32 ellenőrzése:
>    python3 -c "import zlib,sys; print(f'{zlib.crc32(open(sys.argv[1],\"rb\").read()):08X}')" kalibracio-mentes.bin
>    ```

### 1. lépés: A firmware `.bin` fájl ellenőrzése (SHA-256 / CRC32)
A kész binárisok a [`firmware_bin/`](firmware_bin/) mappában vannak:
- **`openscope-2c53t-ownfpga-meter-pclink.bin`** *(ajánlott — nyílt FPGA + teljes 12-funkciós DMM + PC-Link)*
- **`openscope-2c53t-coldtrace-meter-pclink.bin`** *(gyári FPGA bitstream tartalék + teljes DMM + PC-Link)*

Flashelés előtt mindig ellenőrizd a fájl integritását a [`firmware_bin/SHA256SUMS.txt`](firmware_bin/SHA256SUMS.txt) alapján:
```bash
# Linux / macOS:
(cd firmware_bin && sha256sum -c SHA256SUMS.txt)
# Windows (PowerShell):
Get-FileHash firmware_bin\openscope-2c53t-ownfpga-meter-pclink.bin -Algorithm SHA256
```
*(USB-C flashelés közben a `cdc_flash.py` először a külső W25Q flash cache-be tölti fel a képfájlt, és **a műszeren magán is ellenőrzi a teljes CRC32-t**, csak hibátlan egyezés esetén írja felül az aktív firmware-t.)*

### 2. lépés: Flashelés USB-C-n (ha már fut OpenScope v0.5+ `fwload`-dal, nem kell IAP mód)
- **Windows:** dupla kattintás a **`flash_windows.bat`** fájlra *(alapból az `ownfpga` verziót flasheli; másik `.bin`-t rá is húzhatsz, vagy `flash_windows.bat coldtrace`)*
- **macOS:** dupla kattintás a **`flash_macos.command`** fájlra *(vagy `./flash_macos.command coldtrace`)*
- **Linux:** `./flash_linux.sh` *(vagy `./flash_linux.sh coldtrace`)*

> [!IMPORTANT]
> **Most váltasz először `ownfpga` firmware-re?** Flashelés után csinálj **egy teljes áramtalanítást** (USB kihúz → **POWER** hosszan kikapcsol → 3 mp várakozás → visszadug), hogy a GW1N-2 FPGA SRAM kiürüljön és tisztán betöltse az új nyílt bitstreamet.

Ha magad szeretnéd lefordítani forrásból, minden lépés le van írva itt: [`firmware_patch/BUILD.md`](firmware_patch/BUILD.md).

---

## ESP32-S3 Hordozható WiFi-híd (Laptop nélkül)

Autószereléshez (pl. indítózás közbeni akkufeszültség-esés vagy jelmérés a vezetőülésből, miközben a 2C53T a motortérben marad) egy külső, forrasztásmentes **ESP32-S3-DevKitC-1** modullal laptop nélkül, közvetlenül telefonról vagy tabletről is használhatod a műszert!

- **Plug-and-play USB-C OTG Host:** a DevKitC-1 `USB` (OTG) portját egyszerűen összedugod a 2C53T USB-C portjával, a `UART` portra pedig 5 V tápot (powerbank / autós töltő) adsz.
- **Saját Hotspot + Helyi WiFi + `http://openscope.local` (mDNS):** `Auto / AP Only / Local WiFi` módok közvetlenül a 2C53T **`Settings → WiFi Bridge`** menüjéből kapcsolhatók (élő IP, kliensszám, dinamikus AP jelszó és opcionális 1S Li-Po ESP32 akku `%` kijelzéssel).
- **Teljes reszponzív mobilos / fekvő / laptop WebUI:** élő **Multiméter idővonal grafikon** (`30s / 1m / 3m`), `MIN/MAX/Δ` indítózási tartás, azonnali zöld **`SHORT`** szakadásvizsgáló jelzés, teljes **Szkóp** vezérlés (`Time / FFT / Split / Waterfall / XY` + `Fixed / Autofit` + hardveres `Pos ▲/▼`), **Jelgenerátor (`Gen`)** és **`☀` kijelző ébren tartás**.

Részletes bekötési, akku-osztó (`GPIO4`) és PlatformIO flashelési útmutató: **[`esp32_bridge/README.md`](esp32_bridge/README.md)**.

---

## Elektromos biztonság

> [!CAUTION]
> - A **Multiméter (`SD7502`)** **galvanikusan le van választva** (`π122U31`).
> - A **CH1 BNC GND, CH2 BNC GND, GEN GND és az USB-C GND viszont össze van kötve!**
> - Földelt készüléken, autón vagy hidalt erősítőn méréskor a laptopot **akkumulátorról használd**, vagy tegyél közbe **USB-izolátort**.
> - **Hidalt (BTL) erősítőnél SOHA** ne csíptesd a szonda GND csipeszét a hangszóró `(-)` kimenetre! A GND csipesz CSAK a táp/közös GND-re menjen, `CH1 → SPK+`, `CH2 → SPK−`, és válaszd a **Hidalt / BTL (`CH1 − CH2`)** módot.

---

## Licenc és köszönet

- **GPL-3.0-or-later** licenc alatt ([`LICENSE`](LICENSE)).
- Hatalmas köszönet a [`DavidClawson/OpenScope-2C53T`](https://github.com/DavidClawson/OpenScope-2C53T) projektnek — erre a nyílt firmware-re, FPGA-munkára, `openscope_host` protokollra és `cdc_flash.py` eszközre épül minden.
