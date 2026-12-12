import xbmc
import xbmcaddon
import xbmcgui
import xbmcvfs
import json
import socket
import threading
import hashlib
import os
import shutil
import sys
import base64
import io
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import re

from PIL import Image, ImageOps
TAG_RE = re.compile(r'\[/?(COLOR[^\]]*|B|I|UPPERCASE|LOWERCASE|LIGHT)\]', re.IGNORECASE)

ADDON = xbmcaddon.Addon()
ADDON_PATH = xbmcvfs.translatePath(ADDON.getAddonInfo('path'))
PROFILE_PATH = xbmcvfs.translatePath(ADDON.getAddonInfo('profile'))

DEFAULT_XML = os.path.join(ADDON_PATH, 'resources', 'KodiBar.xml')
USER_XML = os.path.join(PROFILE_PATH, 'KodiBar.xml')

FALLBACK_LAYOUTS = {
    "music": {"title": "$INFO[MusicPlayer.Title]", "subtitle": "$INFO[MusicPlayer.Artist]", "extra1": "", "extra2": ""},
    "video": {"title": "$INFO[VideoPlayer.Title]", "subtitle": "", "extra1": "", "extra2": ""},
    "livetv": {"title": "$INFO[VideoPlayer.ChannelName]", "subtitle": "$INFO[VideoPlayer.Title]", "extra1": "", "extra2": ""},
    "navigation": {"title": "$INFO[System.CurrentControl]", "subtitle": "$INFO[System.CurrentWindow]", "extra1": "$INFO[Container.FolderName]", "extra2": "$INFO[System.Time(hh:mm)]"},
    "none": {"title": "Kodi", "subtitle": "$INFO[System.Date]", "extra1": "$INFO[System.Time]", "extra2": ""}
}

# Translation table for typographic characters not in U8g2 _te fonts
CHAR_MAP = str.maketrans({
    "’": "'",   # True typographical apostrophe
    "‘": "'",   # Left typographic apostrophe
    "“": '"',   # Left double quotes
    "”": '"',   # Right double quotes
    "„": '"',   # Czech quotation marks
    "–": "-",   # En-dash (very common in song and show titles!)
    "—": "-",   # Em-dash
    "…": "...", # Lead (three dots as one character)
    "•": "|",   # Dot
    "\xa0": " ",# Non-breaking space
})

def LANG(id):
    return ADDON.getLocalizedString(id)

def clean_text(text):
    if not text:
        return ""
    text = text.replace("[CR]", " ")
    text = TAG_RE.sub("", text)
    return text.translate(CHAR_MAP).strip()

def edit_kodibar_xml():
    # Translation of mode IDs for clearer display by the user
    MODE_NAMES = {
        'navigation': LANG(30010),
        'music':      LANG(30011),
        'video':      LANG(30012),
        'livetv':     LANG(30013),
        'none':       LANG(30014)
    }

    profile_dir = xbmcvfs.translatePath(ADDON.getAddonInfo('profile'))
    xml_path = os.path.join(profile_dir, 'kodibar.xml')

    if not os.path.exists(xml_path):
        xbmcgui.Dialog().ok(LANG(30024), LANG(30025) % xml_path)
        return

    try:
        tree = ET.parse(xml_path)
        root = tree.getroot()
    except ET.ParseError as e:
        xbmcgui.Dialog().ok(LANG(30026), LANG(30027) % e)
        return

    dialog = xbmcgui.Dialog()

    while True:
        modes = root.findall('mode')
        mode_labels = [MODE_NAMES.get(m.get('id'), m.get('id')) for m in modes]
        
        selected_mode_idx = dialog.select(LANG(30015), mode_labels)
        if selected_mode_idx == -1:
            break

        selected_mode = modes[selected_mode_idx]
        mode_title = mode_labels[selected_mode_idx]

        while True:
            slots = selected_mode.findall('slot')
            slot_labels = [f"[B]{s.get('id')}:[/B] {s.text or ''}" for s in slots]

            selected_slot_idx = dialog.select(LANG(30016) % mode_title, slot_labels)
            if selected_slot_idx == -1:
                break

            selected_slot = slots[selected_slot_idx]
            current_value = selected_slot.text or ''

            kb = xbmc.Keyboard(current_value, LANG(30017) % selected_slot.get('id'))
            kb.doModal()

            if kb.isConfirmed():
                new_value = kb.getText()
                if new_value != current_value:
                    selected_slot.text = new_value
                    
                    if hasattr(ET, 'indent'):
                        ET.indent(tree, space="    ", level=0)
                    
                    tree.write(xml_path, encoding='utf-8', xml_declaration=True)
                    dialog.notification(LANG(30018), LANG(30019) % selected_slot.get('id'), xbmcgui.NOTIFICATION_INFO, 2000)

def reset_kodibar_xml():
    addon_dir = xbmcvfs.translatePath(ADDON.getAddonInfo('path'))
    profile_dir = xbmcvfs.translatePath(ADDON.getAddonInfo('profile'))

    default_xml = os.path.join(addon_dir, 'resources', 'KodiBar.xml')
    target_xml = os.path.join(profile_dir, 'KodiBar.xml')

    dialog = xbmcgui.Dialog()
    if not dialog.yesno(LANG(30020), LANG(30021)):
        return

    try:
        if not os.path.exists(profile_dir):
            os.makedirs(profile_dir)
        shutil.copyfile(default_xml, target_xml)
        dialog.notification(LANG(30022), LANG(30023), xbmcgui.NOTIFICATION_INFO, 3000)
    except Exception as e:
        dialog.ok(LANG(30024), LANG(30028) % e)



class ConfigManager:
    def __init__(self):
        self.layouts = FALLBACK_LAYOUTS
        self.last_mtime = 0
        self.ensure_user_config()
        self.load_config()

    def ensure_user_config(self):
        if not xbmcvfs.exists(PROFILE_PATH):
            xbmcvfs.mkdirs(PROFILE_PATH)
        if not xbmcvfs.exists(USER_XML) and xbmcvfs.exists(DEFAULT_XML):
            xbmcvfs.copy(DEFAULT_XML, USER_XML)

    def check_reload(self):
        if os.path.exists(USER_XML):
            try:
                mtime = os.path.getmtime(USER_XML)
                if mtime != self.last_mtime:
                    self.load_config()
            except Exception:
                pass

    def load_config(self):
        target_file = USER_XML if os.path.exists(USER_XML) else DEFAULT_XML
        try:
            tree = ET.parse(target_file)
            root = tree.getroot()
            new_layouts = {}
            for mode_elem in root.findall('mode'):
                mode_id = mode_elem.get('id')
                if mode_id:
                    slots = {s.get('id'): (s.text or "") for s in mode_elem.findall('slot') if s.get('id')}
                    new_layouts[mode_id] = slots
            if new_layouts:
                self.layouts = new_layouts
                self.last_mtime = os.path.getmtime(target_file)
                xbmc.log(LANG(33001).format(target_file), xbmc.LOGINFO)
        except Exception as e:
            xbmc.log(LANG(33002).format(e), xbmc.LOGERROR)


class KodiBarServer:
    def __init__(self):
        self.monitor = xbmc.Monitor()
        self.config_mgr = ConfigManager()
        self.server_sock = None
        self.clients = []  # List of dictionaries: {'sock': socket, 'name': str, 'art_size': int, 'last_hash': str}
        self.lock = threading.Lock()
        self.running = True
        self.last_status = None
        self.last_nav_sig = ""
        self.last_nav_time = 0

    def start_server(self, port):
        try:
            self.server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            self.server_sock.bind(('0.0.0.0', port))
            self.server_sock.listen(5)
            self.server_sock.settimeout(1.0)
            xbmc.log(LANG(33003).format(port), xbmc.LOGINFO)
            threading.Thread(target=self.accept_loop, daemon=True).start()
            return True
        except Exception as e:
            xbmc.log(LANG(33004).format(e), xbmc.LOGERROR)
            return False

    def accept_loop(self):
        """Thread receiving new displays."""
        while self.running and not self.monitor.abortRequested():
            try:
                conn, addr = self.server_sock.accept()
                conn.settimeout(0.5)
                client_info = {
                    'sock': conn,
                    'addr': addr[0],
                    'name': f"Display-{addr[0]}",
                    'art_size': 76,
                    'last_hash': ""
                }
                # We read the initial 'hello' message if the client sent it right away
                try:
                    raw = conn.recv(1024).decode('utf-8').strip()
                    if raw:
                        first_line = raw.split('\n')[0]
                        msg = json.loads(first_line)
                        if msg.get("type") == "hello":
                            client_info['name'] = msg.get("name", client_info['name'])
                            client_info['art_size'] = int(msg.get("art_size", 76))
                except Exception:
                    pass

                with self.lock:
                    self.clients.append(client_info)
                xbmc.log(LANG(33005).format(client_info['name'], addr[0], client_info['art_size']), xbmc.LOGINFO)

                # We will immediately send the current status and image to the new client
                if self.last_status:
                    self.send_to_client(client_info, self.last_status)
                    self.update_client_art(client_info, self.last_status["art"]["thumb"], self.last_status["art"]["hash"])

            except socket.timeout:
                continue
            except Exception as e:
                if self.running:
                    xbmc.log(LANG(33006).format(e), xbmc.LOGWARNING)

    def send_to_client(self, client, data_dict):
        try:
            payload = (json.dumps(data_dict, ensure_ascii=False) + "\n").encode('utf-8')
            client['sock'].sendall(payload)
            return True
        except Exception:
            return False

    def prepare_art_payload(self, thumb_url, thumb_hash, size):
        try:
            # Unpacking special Kodi paths 'image://pvrchannel_tv@https%3a%2f%2f.../'
            if thumb_url.startswith("image://"):
                inner = thumb_url[8:]
                if inner.endswith("/"):
                    inner = inner[:-1]
                # Removal of prefix of type 'pvrchannel_tv@' or 'music@'
                if "@" in inner and not inner.startswith(("http", "/")):
                    inner = inner.split("@", 1)[1]
                decoded_url = urllib.parse.unquote(inner)
                if decoded_url:
                    thumb_url = decoded_url

            raw_bytes = None
            if thumb_url.startswith(("http://", "https://")) and not thumb_url.startswith("http://127.0.0.1"):
                # For remote HTTP/HTTPS images (e.g., TV station logos), we will use `urllib` with a User-Agent.
                clean_http_url = thumb_url.split("|", 1)[0] # We will remove any Kodi '|user-agent=...' parameters.
                req = urllib.request.Request(clean_http_url, headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req, timeout=5) as resp:
                    raw_bytes = resp.read()              
            else:
                # For local files and the internal Kodi cache (127.0.0.1), we will use xbmcvfs.
                f = xbmcvfs.File(thumb_url)
                raw_bytes = f.readBytes()
                f.close()

            if not raw_bytes:
                xbmc.log(LANG(33007).format(thumb_url), xbmc.LOGWARNING)
                return {"type": "art", "hash": thumb_hash, "data": ""}

            img = Image.open(io.BytesIO(raw_bytes))
            if img.mode in ("RGBA", "P"):
                bg = Image.new("RGB", img.size, (0, 0, 0))
                if img.mode == "P":
                    img = img.convert("RGBA")
                bg.paste(img, mask=img.split()[3])
                img = bg
            else:
                img = img.convert("RGB")
            resample_filter = getattr(Image, 'Resampling', Image).LANCZOS
            img_resized = ImageOps.fit(img, (size, size), method=resample_filter)
            buf = io.BytesIO()
            img_resized.save(buf, format="JPEG", quality=85)
            b64_data = base64.b64encode(buf.getvalue()).decode('ascii')

            return {
                "type": "art",
                "hash": thumb_hash,
                "width": size,
                "height": size,
                "format": "jpeg",
                "data": b64_data
            }
        except Exception as e:
            xbmc.log(LANG(33008).format(e), xbmc.LOGERROR)
            return None

    def update_client_art(self, client, thumb_url, thumb_hash):
        if not thumb_url or not thumb_hash:
            client['last_hash'] = ""
            return
        if client['last_hash'] == thumb_hash:
            return
        art_payload = self.prepare_art_payload(thumb_url, thumb_hash, client['art_size'])
        if art_payload and self.send_to_client(client, art_payload):
            client['last_hash'] = thumb_hash

    def get_kodi_data(self, config_mgr):
        config_mgr.check_reload()
        player = xbmc.Player()
        is_playing = player.isPlaying()
        is_paused = xbmc.getCondVisibility("Player.Paused")

        if not is_playing:
            state = "stopped"
            nav_win = xbmc.getInfoLabel("System.CurrentWindow")
            nav_ctrl = xbmc.getInfoLabel("System.CurrentControl")
            nav_sig = f"{nav_win}|{nav_ctrl}"

            now_ts = time.time()
            if nav_sig != self.last_nav_sig:
                self.last_nav_sig = nav_sig
                self.last_nav_time = now_ts
    
            # If the user has moved in the menu in the last 15 seconds and there is a 'navigation' mode
            if (now_ts - self.last_nav_time < 15) and ("navigation" in config_mgr.layouts):
                media = "navigation"
            else:
                media = "none"
        else:
            state = "paused" if is_paused else "playing"
            if xbmc.getCondVisibility("VideoPlayer.Content(livetv)"):
                media = "livetv"
            elif player.isPlayingAudio():
                media = "music"
            elif player.isPlayingVideo():
                media = "video"
            else:
                media = "none"

        active_layout = config_mgr.layouts.get(media, config_mgr.layouts.get("none", {}))

        elapsed, total, percent = 0, 0, 0
        if is_playing:
            try:
                elapsed = int(player.getTime())
                total = int(player.getTotalTime())
                if total > 0:
                    percent = int((elapsed / total) * 100)
            except Exception:
                pass

        vol_str = xbmc.getInfoLabel("Player.Volume").replace(" %", "").replace("%", "")
        try:
            vol_level = int(float(vol_str))
        except Exception:
            vol_level = 100
        is_muted = xbmc.getCondVisibility("Player.Muted")
  
        thumb = ""
        if is_playing:
            for label in (
                "Player.Art(thumb)",
                "Player.Art(channelicon)",
                "Player.Art(poster)",
                "VideoPlayer.Cover",
                "Player.Icon"
            ):
                val = xbmc.getInfoLabel(label)
                # We ignore empty values and default skin icons (DefaultVideo.png, DefaultAudio.png, etc.)
                if val and not os.path.basename(val).startswith("Default"):
                    thumb = val
                    break
        thumb_hash = hashlib.md5(thumb.encode('utf-8')).hexdigest()[:8] if thumb else ""
        evaluated_slots = {k: clean_text(xbmc.getInfoLabel(v) if v else "") for k, v in active_layout.items()}

    # Insurance for add-ons (podcasts, archives) that only fill in the generic Player.Title
        if is_playing and not evaluated_slots.get("title"):
            evaluated_slots["title"] = clean_text(xbmc.getInfoLabel("Player.Title"))

        return {
            "type": "status",
            "state": state,
            "media": media,
            "time": {"elapsed": elapsed, "total": total, "percent": percent},
            "volume": {"level": vol_level, "muted": is_muted},
            "slots": evaluated_slots,
            "art": {"thumb": thumb, "hash": thumb_hash},
            "system": {
                "clock": xbmc.getInfoLabel("System.Time(hh:mm)"),
                "date": xbmc.getInfoLabel("System.Date(dd.mm.yyyy)")
            }
        }


    def broadcast(self, status_data):
        with self.lock:
            if not self.clients:
                return
            dead_clients = []
            for client in self.clients:
                if not self.send_to_client(client, status_data):
                    dead_clients.append(client)
                else:
                    self.update_client_art(client, status_data["art"]["thumb"], status_data["art"]["hash"])

            for dead in dead_clients:
                xbmc.log(LANG(33009).format(dead['name']), xbmc.LOGINFO)
                try:
                    dead['sock'].close()
                except Exception:
                    pass
                self.clients.remove(dead)
    def run(self):
        port = ADDON.getSettingInt("port")
        if not self.start_server(port):
            return

        while not self.monitor.abortRequested():
            self.last_status = self.get_kodi_data(self.config_mgr)
            self.broadcast(self.last_status)
            if self.monitor.waitForAbort(1.0):
                break

        self.running = False
        with self.lock:
            for c in self.clients:
                try:
                    c['sock'].close()
                except Exception:
                    pass
            self.clients.clear()
        if self.server_sock:
            self.server_sock.close()
        xbmc.log(LANG(33010), xbmc.LOGINFO)



if __name__ == '__main__':
    # Checking if the script was run by a button from the settings (with a parameter)
    if len(sys.argv) > 1:
        action = sys.argv[1]
        if action == 'edit_xml':
            edit_kodibar_xml()
        elif action == 'reset_xml':
            reset_kodibar_xml()
    else:
        # Normal service start when starting Kodi
        server = KodiBarServer()
        server.run()

