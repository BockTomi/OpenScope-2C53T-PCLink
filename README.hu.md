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
  <b><a href="#mit-tud-a-rendszer">Funkciók</a></b> ·
  <b><a href="#fej-kalibrálás--erősítő-bemérés">Fej kal. &amp; Erősítő bemérés</a></b> ·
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
- **Nem volt fej-kalibráló segéd**, sem protokoll-dekóder, sem kényelmes **erősítő bemérő** (Bode-görbe, RMS teljesítmény, klippelés).

Az **OpenScope-2C53T PC-Link Cockpit** pont ezeket teszi bele. Egyetlen USB-C kábellel rádugod a gépre, és a 2C53T **valódi, egyidejű 3-az-1-ben műszerré** válik: egyszerre fut a 2 csatornás oszcilloszkóp, a galvanikusan leválasztott 12-funkciós multiméter és a jelgenerátor — egy 60 FPS-es, kétnyelvű (**HU ⇄ EN**) webes felületen, amit akár tabletről vagy telefonról is nézhetsz WiFi-n.

> [!WARNING]
> **Kizárólag FNIRSI 2C53T-hez!** Ne flasheld 2C23T-re, 2C53P-re vagy más típusra.
>
> **Első flashelés előtt mindig mentsd le a 4 KB-os gyári kalibrációt (`0x08006000`)** az OpenScope `caldump` segítségével — minden készüléknek egyedi, és felülírás után nem állítható vissza!

---

## Mit tud a rendszer?

### Egyesített egyedi firmware (a kész `.bin` már bent van a [`firmware_bin/`](firmware_bin/) mappában)
- **Nyílt FPGA (`ownfpga`) + teljes 12-funkciós multiméter** egyetlen buildben — megkapod a `Peak Detect`, `Average`, hardveres él-trigger és széles trigger-pozíció extrákat úgy, hogy a multiméter minden funkciója megmarad.
- **Egyidejű Szkóp + Leválasztott Multiméter:** Kapcsolható magán a műszeren (`Settings → Oscilloscope → Dual DMM`) és PC-ről is. Szkóp módban is életben tartja a leválasztott `SD7502` multimétert (`USART2`) a CH1/CH2 relék megzavarása nélkül, és a kis LCD-n is mutatja az élő értéket.
- **Párhuzamos Jelgenerátor (`GEN`):** USB-ről bármikor állíthatod a jelalakot, frekvenciát, amplitúdót és kitöltést, miközben a szkópon rögtön látod a jelet.
- **Gyári 0 V nullpont export:** A PC pontosan tudja a két csatorna valós 0 V szintjét a pontos DC mérésekhez.

### Élő PC-Link Cockpit felület (`openscope_pclink/`)
- **60 FPS oszcilloszkóp:** Bal szélen egérrel húzható `CH1`/`CH2` 0 V-os nyilak (dupla kattintással középre, plusz `Középre` / `Szét ±2` gyorsgombok), csatornánként független `X 1×–16×` nagyítás, egérgörgős időalap-zoom, pontos hardveres trigger-szint húzás + `0 V` / `50%` gombok, `Δt / 1/Δt / ΔV` kurzorok, Matek (`CH1 − CH2`, `CH1 + CH2`, `CH1 × CH2`) és élő FFT spektrum (dBV + csúcsfrekvencia + THD%).
- **Mindig látható Multiméter kártya:** Nagy, messziről is olvasható számok, `HOLD` / `REL` / `RST`, élő mini trendgrafikon és 1 kattintásos teljes képernyős nézet.
- **5 szoftveres protokoll-dekóder:** **CAN 2.0A/B** (125k–1M bit-destuffing + CRC-15), **LIN 1.3/2.x**, **UART**, **I2C** és **SPI**.
- **Szinkron felvétel & visszajátszás:** Rögzíti a szkóp + DMM adatokat lemezre, idővonalon visszatekerhető, és exportálható **CSV / NPZ / PNG** formátumba.
- **1 kattintásos WiFi / LAN megosztás (`📶 WiFi`):** Bármikor ki-be kapcsolható közvetlenül a felső sávból, ha telefonról vagy tabletről is néznéd/vezérelnéd azonos WiFi-n (a megjelenő `http://192.168.x.x:8765` címre kattintva vágólapra másolja). Kikapcsoláskor a hálózati port azonnal bezáródik.
- **Műszer nélkül is kipróbálható:** Indítsd `--demo` kapcsolóval, és minden nézetet rögtön végigkattinthatsz.

---

## Fej kalibrálás & Erősítő bemérés

| 1 kattintásos Fej kalibrálás (`Fej kalibrálás`) | Erősítő bemérés (`Erősítő bemérés`) |
|---|---|
| ![Élő fej kalibrálás nagyított sarok-összehasonlítással és útmutatóval](docs/images/cockpit-probe-cal.png) | ![Erősítő bemérés 20 Hz - 20 kHz Bode görbével, RMS teljesítménnyel, DC offsettel és slew rate-tel](docs/images/cockpit-amp-bench.png) |
| Automatikusan bekapcsolja a beépített **1 kHz / 3.0 Vpp** négyszögjelet (`GEN`) és beállítja a szkópot. Élőben nagyítva mutatja a szonda felfutó sarkát az ideális négyszögjelhez képest, kiemeli az **Alul / Optimális / Túlkompenzált** állapotot, szól ha az **1× / 10× kapcsoló** nem egyezik, tud 0 V nullpont-ellenőrzést, kilépéskor pedig visszaállít mindent. | Bármilyen erősítőhöz (**sima egyvégű `CH1`/`CH2`** és **hidalt `BTL: CH1 − CH2`** mód is): automata **20 Hz – 20 kHz Bode-sweep** (`-3 dB` határfrekvenciák és egyenesség), élő és ramp **RMS teljesítmény** (`8 / 4 / 2 / 1 Ω`, `1% / 10%` klippelés figyelés), valós hatásfok (`η %`) a leválasztott DMM-mel, kimeneti DC offset, 1 kHz Slew Rate és **1 kattintásos nyomtatható HTML/SVG jegyzőkönyv**. |

---

## Telepítés (Windows, macOS, Linux)

Csak **Python 3.10+** kell hozzá. A GPL-3.0-s OpenScope protokoll (`openscope/`) már be van csomagolva — nem kell külön semmi mást klónozni.

### Windows (10 / 11)
1. Telepítsd a [Python 3.10+](https://www.python.org/downloads/) csomagot — mindenképp pipáld be az **"Add Python to PATH"** jelölőnégyzetet!
2. Klónozd a repót, vagy töltsd le ZIP-ben és csomagold ki.
3. Kattints duplán az **`install_windows.bat`** fájlra — létrehozza a `.venv` környezetet, feltelepíti a függőségeket, és kiteszi az **OpenScope-2C53T PC-Link** ikont az Asztalra.
4. Indítás az asztali ikonnal vagy a **`start_windows.bat`** fájllal *(WiFi-s tabletes nézethez: `start_windows.bat --lan`, hardver nélkül: `--demo`)*.

> [!TIP]
> Windows 10 és 11 alapból felismeri az Artery AT32 Virtual COM Portot (`VID:2E3C PID:5740`) a beépített `usbser.sys` driverrel — nem kell külön USB drivert vadászni.

### macOS (Apple Silicon és Intel)
1. Legyen telepítve Python 3.10+ (`brew install python` vagy python.org).
2. Ha ZIP-ből csomagoltad ki, Terminálban egyszer adj futtatási jogot:
   ```bash
   chmod +x install_macos.command start_macos.command flash_macos.command
   ```
3. Dupla kattintás az **`install_macos.command`**-ra, majd indítás a **`start_macos.command`** fájllal *(WiFi mód: `./start_macos.command --lan`)*.

### Linux (Ubuntu / Pop!_OS / Debian / Arch / Fedora)
```bash
git clone https://github.com/BockTomi/OpenScope-2C53T-PCLink.git
cd OpenScope-2C53T-PCLink
chmod +x install_linux.sh start_linux.sh flash_linux.sh
./install_linux.sh
```
- Ha a telepítő kéri, egyszer add hozzá magad a `dialout` csoporthoz (`sudo usermod -aG dialout $USER`, majd kijelentkezés/bejelentkezés) a `sudo` nélküli USB-hozzáféréshez.
- Indítás az alkalmazás-menüből (**OpenScope-2C53T PC-Link**) vagy `./start_linux.sh` (`--lan` WiFi/tablethez, `--demo` műszer nélkül).

---

## Firmware flashelés

A kész, SHA-256-tal ellenőrzött binárisok már ott vannak a [`firmware_bin/`](firmware_bin/) mappában:
- **`openscope-2c53t-ownfpga-meter-pclink.bin`** *(ajánlott — nyílt FPGA + teljes 12-funkciós DMM + PC-Link)*
- **`openscope-2c53t-coldtrace-meter-pclink.bin`** *(gyári FPGA bitstream tartalék + teljes DMM + PC-Link)*

Ha már fut OpenScope (v0.5+ `fwload`-dal) a 2C53T-n, egyetlen kattintással flashelhetsz sima USB-C-n (IAP mód nélkül):
- **Windows:** dupla kattintás a **`flash_windows.bat`** fájlra *(alapból az `ownfpga` verziót flasheli; másik `.bin`-t rá is húzhatsz, vagy `flash_windows.bat coldtrace`)*
- **macOS:** dupla kattintás a **`flash_macos.command`** fájlra *(vagy `./flash_macos.command coldtrace`)*
- **Linux:** `./flash_linux.sh` *(vagy `./flash_linux.sh coldtrace`)*

> [!IMPORTANT]
> **Most váltasz először `ownfpga` firmware-re?** Flashelés után csinálj **egy teljes áramtalanítást** (USB kihúz → **POWER** hosszan kikapcsol → 3 mp várakozás → visszadug), hogy a GW1N-2 FPGA SRAM kiürüljön és tisztán betöltse az új nyílt bitstreamet.

Ha magad szeretnéd lefordítani forrásból, minden lépés le van írva itt: [`firmware_patch/BUILD.md`](firmware_patch/BUILD.md).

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
