<p align="center">
  <a href="README.md">🇬🇧 English</a> &nbsp;|&nbsp; <strong>🇭🇺 Magyar</strong>
</p>

# OpenScope-2C53T PC-Link Cockpit

Platformfüggetlen (**Windows, macOS, Linux**) PC-s műszerfal, egyesített egyedi firmware-bővítés, protokoll-dekóder és erősítő bemérő rendszer a [`DavidClawson/OpenScope-2C53T`](https://github.com/DavidClawson/OpenScope-2C53T) firmware-t futtató **FNIRSI 2C53T** kézi műszerhez.

> **Fő újdonság:** A 2C53T-t USB-C-n keresztül **valódi egyidejű 3-az-1-ben asztali műszerré** alakítja — egyszerre fut a **2-csatornás oszcilloszkóp**, a **galvanikusan leválasztott 12-funkciós multiméter** és a **jelgenerátor**, 60 FPS-es Cockpit felülettel (élőben váltható **HU ⇄ EN** nyelvvel) és opcionális WiFi-s tabletes/telefonos nézettel.

---

## Funkciók

### 1. Egyesített nyílt firmware (`firmware_patch/`)
- **Saját nyílt FPGA (`ownfpga`) + Teljes 12-funkciós multiméter** egyetlen buildben (`Peak Detect`, `Average`, hardveres él-trigger, széles vízszintes trigger-pozíció, gyors újrafelfegyverzés).
- **Egyidejű Szkóp + Leválasztott DMM (`ESP_KEY_DUAL_DMM`):** Kapcsolható a műszer menüjéből (`Settings → Oscilloscope → Dual DMM`) és PC-ről is. Szkóp módban is életben tartja a `PC11` + `USART2` ágat **a CH1/CH2 szkóp relék megzavarása nélkül**, és a 2C53T LCD-jén is mutat egy kompakt élő DMM kijelzést.
- **Párhuzamos távoli Jelgenerátor (`ESP_KEY_SG_*`):** A `DAC2/PA5` + `TMR7` + `DMA2` kimenet függetlenül vezérelhető, miközben a szkóp és a multiméter is fut.
- **Gyári 0 V nullpont export (`ESP_KEY_CH_ZERO`):** Pontos abszolút DC feszültségmérés PC-n.

### 2. PC-Link Cockpit műszerfal (`openscope_pclink/`)
- **60 FPS Canvas oszcilloszkóp:** Bal szélen húzható `CH1`/`CH2` 0 V-os nyilak (dupla kattintással középre, `Középre` és `Szét ±2` gyorsgombok), csatornánként független `X 1×–16×` nagyítás, egérgörgős időalap-zoom, pontos hardveres trigger-vonal (`0 V` és `50%` gyorsgombokkal, visszaugrás-védelemmel), `Δt / 1/Δt / ΔV` kurzorok és PNG képmentés.
- **Mindig látható élő Multiméter kártya:** Nagy számkijelző, `HOLD` / `REL` / `RST`, élő mini trendgrafikon és 1 kattintásos teljes képernyős DMM nézet.
- **Matek és élő FFT spektrum:** `CH1 − CH2` (differenciál / BTL), `CH1 + CH2`, `CH1 × CH2`, Hann/Hamming/Blackman/Rect FFT dBV-ben csúcsfrekvenciával és közelítő THD%-kal.
- **5 szoftveres protokoll-dekóder:** **CAN 2.0A/B** (125k–1M, bit-destuffing + CRC-15), **LIN 1.3/2.x** (Break/Sync/PID/Checksum), **UART**, **I2C** és **SPI**.
- **Szinkron session-rögzítés & visszajátszás:** Időbélyegzett szkóp + DMM mentés lemezre, idővonalas visszatekerés és **CSV / NPZ / DMM CSV** export.
- **Kétnyelvű felület:** 1 kattintással váltható **magyar** és **angol** nyelv (`HU ⇄ EN`).

### 3. Erősítő Bemérő Modul (Sima & Hidalt / BTL)
- **Automata 20 Hz – 20 kHz Bode-sweep** automatikus időalap-választással, logaritmikus grafikonnal, `−3 dB` alsó/felső határfrekvenciákkal (LPF/HPF/Subsonic ellenőrzés) és `±dB` egyenességgel.
- **Élő és automata ramp RMS teljesítmény & klippelés-mérő** (`8 Ω / 4 Ω / 2 Ω / 1 Ω`, `1%` és `10%` THD határ) **sima (egyvégű: `CH1`/`CH2`)** és **hidalt (`BTL: CH1 − CH2`)** méréshez, beépített GND védelmi figyelmeztetéssel.
- **Valós hatásfok (`η = P_ki / P_be %`) és hőveszteség (`W`)** a leválasztott SD7502 multiméterrel (`Shunt mV`, `Direct A`, `V_DC`, vagy kézi áram).
- **Kimeneti DC Offset (`mV`)** és **1 kHz négyszögjel Slew Rate (`V/µs`) / felfutási idő / túllövés**.
- **1-kattintásos nyomtatható HTML/SVG + JSON mérési jegyzőkönyv.**

---

## Telepítés (Windows, macOS, Linux)

Csak **Python 3.10+** kell hozzá. Nem szükséges külön repót klónozni — a GPL-3.0-s `openscope/` protokollréteg már be van csomagolva.

### Windows (10 / 11)
1. Telepítsd a [Python 3.10+](https://www.python.org/downloads/) csomagot (pipáld be az **"Add Python to PATH"** opciót!).
2. Töltsd le vagy klónozd ezt a repót.
3. Kattints duplán az **`install_windows.bat`** fájlra — létrehozza a `.venv` környezetet, feltelepíti a csomagokat, és kiteszi az **OpenScope-2C53T PC-Link** ikont az Asztalra.
4. Indítás az asztali ikonnal vagy a **`start_windows.bat`** fájllal (WiFi-s tabletes nézethez: `start_windows.bat --lan`, hardver nélküli próbához: `--demo`).
5. *(USB driver)*: Windows 10/11 automatikusan felismeri az Artery AT32 Virtual COM Portot (`VID:2E3C PID:5740`).

### macOS (Apple Silicon és Intel)
1. Legyen telepítve Python 3.10+ (`brew install python` vagy python.org).
2. Ha ZIP-ből csomagoltad ki, Terminálban egyszer adj futtatási jogot:
   ```bash
   chmod +x install_macos.command start_macos.command flash_macos.command
   ```
3. Dupla kattintás az **`install_macos.command`**-ra, majd indítás a **`start_macos.command`** fájllal (WiFi mód: `./start_macos.command --lan`).

### Linux (Ubuntu / Pop!_OS / Debian / Arch / Fedora)
```bash
git clone https://github.com/BockTomi/OpenScope-2C53T-PCLink.git
cd OpenScope-2C53T-PCLink
chmod +x install_linux.sh start_linux.sh flash_linux.sh
./install_linux.sh
```
- Ha a telepítő jelzi, add hozzá magad egyszer a `dialout` csoporthoz (`sudo usermod -aG dialout $USER`, majd újra bejelentkezés) a `sudo` nélküli USB-hozzáféréshez.
- Indítás az alkalmazás-menüből (**OpenScope-2C53T PC-Link**) vagy `./start_linux.sh` (`--lan` WiFi/tablethez, `--demo` hardver nélkül).

---

## Firmware flashelés (USB-C, IAP mód nélkül)

> **Mielőtt bármit flashelsz, mindig mentsd le a 4 KB-os egyedi gyári kalibrációt (`0x08006000`)** az OpenScope `caldump` segítségével!

Ha már fut OpenScope (v0.5+ `fwload`-dal) a 2C53T-n, a kész firmware binárisok már bent vannak a [`firmware_bin/`](firmware_bin/) mappában — 1 kattintással flashelhetsz USB-C-n:
- **Windows:** dupla kattintás a **`flash_windows.bat`** fájlra (alapból az `ownfpga-meter-pclink.bin`-t flasheli; vagy húzz rá másik `.bin`-t / add meg a `coldtrace` paramétert)
- **macOS:** dupla kattintás a **`flash_macos.command`** fájlra (vagy `./flash_macos.command coldtrace`)
- **Linux:** `./flash_linux.sh` (vagy `./flash_linux.sh coldtrace`)

Ha gyári FPGA bitstreamről most váltasz először **`ownfpga`** firmware-re, flashelés után csinálj **egy teljes áramtalanítást** (USB kihúz → `POWER` hosszan kikapcsol → 3 mp várakozás → visszadug), hogy a GW1N-2 FPGA SRAM kiürüljön.

Forrásból való firmware-fordításhoz lásd: [`firmware_patch/BUILD.md`](firmware_patch/BUILD.md).

---

## Elektromos biztonság
- A **Multiméter (SD7502)** galvanikusan le van választva (`π122U31`).
- A **CH1 / CH2 BNC GND, a GEN GND és az USB-C GND össze van kötve!** Földelt készüléken, autón vagy hidalt (BTL) erősítőn méréskor:
  - A laptopot **akkumulátorról** használd, vagy tegyél közbe **USB-izolátort**.
  - **Hidalt (BTL) erősítőnél** SOHA ne csíptesd a szonda GND-jét a hangszóró `(-)` kimenetre! A GND csipesz CSAK a táp/közös GND-re menjen, `CH1 → SPK+`, `CH2 → SPK−`, és válaszd a **Hidalt / BTL (`CH1 − CH2`)** módot.

## Licenc és köszönet
- Licenc: **GPL-3.0-or-later** ([`LICENSE`](LICENSE)).
- A [`DavidClawson/OpenScope-2C53T`](https://github.com/DavidClawson/OpenScope-2C53T) nyílt firmware-re, `openscope_host` protokolljára és `cdc_flash.py` eszközére épül.
