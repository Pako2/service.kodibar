# service.kodibar

**KodiBar Service** is a lightweight, multi-client background service add-on for **Kodi (Matrix / Nexus / Omega)** that broadcasts real-time playback metadata, menu navigation states, and resized media cover art / channel logos over TCP to external network displays such as [ESP32-KodiBar](https://github.com/Pako2/ESP32-KodiBar).

## Background & Motivation

This project is a direct successor to my earlier display project [esp-oledproc](https://github.com/Pako2/esp-oledproc), which relied on the traditional [XBMC LCDproc](https://kodi.tv/addons/matrix/script.xbmc.lcdproc) add-on. While `LCDproc` served well for simple character or monochrome OLED screens, it lacked native support for cover art / channel logos and required configuring individual target IP addresses on the Kodi side.

`service.kodibar` solves these limitations from the ground up with a modern JSON-based protocol and an **inverted client-server architecture**.

## Key Features & Architecture

* **Inverted Client-Server Architecture:** Unlike `LCDproc` (where Kodi acts as a client pushing data to a single display IP), `service.kodibar` runs as a **TCP server inside Kodi**. External displays connect to Kodi as clients.
  * **Multi-Display Support:** Connect multiple displays (e.g., living room, kitchen, bedroom) to a single Kodi instance simultaneously.
  * **Zero IP Maintenance in Kodi:** Displays using DHCP do not require static IP tracking in Kodi settings—each display simply connects to Kodi's IP/hostname.
  * **Per-Client Art Resolution:** Upon connecting, each display sends a `hello` handshake specifying its name and requested image size (e.g., `76×76 px`). Kodi automatically scales and sends cover art tailored to each client.
* **Server-Side Image Processing:** Uses Kodi's built-in `Pillow (PIL)` module to fetch local files, HTTP streams, and PVR channel logos, resize them cleanly with aspect-ratio cropping, composite transparent PNGs onto a black background, and transmit compact Base64-encoded JPEGs only when the media changes.
* **Live XML Layout Configuration:** All displayed text slots for `music`, `video`, `livetv`, `navigation`, and `none` modes are mapped to standard Kodi `$INFO[...]` labels in `KodiBar.xml` (stored in `userdata/addon_data/service.kodibar/KodiBar.xml`) and hot-reloaded immediately without restarting Kodi.
* **Text Sanitization:** Automatically strips Kodi formatting tags (`[COLOR]`, `[B]`, `[I]`, `[CR]`) and normalizes typographic characters for clean rendering on embedded fonts.

## Installation

1. Download the latest [service.kodibar-*.zip](https://github.com/Pako2/service.kodibar/releases/latest) release.
2. In Kodi, go to **Settings → Add-ons → Install from zip file** and select the downloaded archive.
3. Configure the listening TCP port (default: `8888`) in **Settings → Add-ons → My add-ons → Services → KodiBar Service → Configure**.

## Companion Hardware Project

* **[ESP32-KodiBar](https://github.com/Pako2/ESP32-KodiBar)** – ESP32-S3-Zero firmware and hardware project driving a `76×284` color TFT display with cover art, smooth text scrolling, weather forecast, clock, and web configuration UI.

## License

This project is licensed under the **MIT License**.
