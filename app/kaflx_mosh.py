# KAFLX MOSH · real-time datamosh & glitch effects for OBS
# https://github.com/  (see README.md)
#
# One OBS scene (the "effect scene") reaches this program through the OBS Virtual Camera.
# Effects are applied here and sent back to OBS as a clean video stream (tcp 47103) that the
# "MOSH" media source shows on top of the stream through a Downstream Keyer.
# Broken video is decoded HERE, so corrupt data never reaches OBS (OBS can't crash from it).
#
# Effects:  STUTTER, SYNC (beat stutter), SLIT (slit-scan), GHOST, COLOR (color split),
#           MOSH, BLOOM, MUSIC (beat-synced mosh), CORRUPT (bit corruption), CRASH (fake stream crash)
# Triggers: hidden 2x2 color sources in the effect scene; their visibility is toggled by
#           OBS hotkeys / the script window / Stream Deck ("Source visibility" action).
# Settings: written by kaflx_mosh.lua into settings.json, read live.
#
# (Code comments are partly Turkish: this started as a tool for the KAFLX stream.)
import base64, configparser, hashlib, json, os, random, sys, threading, time
from fractions import Fraction

import av
import numpy as np

VERSION = "1.0.0"
APP_DIR = os.path.dirname(os.path.abspath(__file__))

KAYNAK = "sanalkamera"                              # "sanalkamera" ya da "sourcerecord"
SANAL_KAMERA = "video=OBS Virtual Camera"
GIRIS_RTMP = "rtmp://127.0.0.1:1936/live/mosh"     # eski yol: Source Record
CIKIS = os.environ.get("MOSH_CIKIS", "tcp://127.0.0.1:47103?listen=1&tcp_nodelay=1")
W, H = 1280, 720
FPS = 30
BITRATE = 9_000_000
KESME_ESIK = 22.0          # iki kare arası fark bundan büyükse sahne değişti say (0-255)
MOSH_DAMLA = 8             # mosh açıkken her 8 hareket karesinden birini at → aynı plan içinde de erime/iz
SLIT_KARE = 36             # slit-scan: en üst satır bu kadar kare geride (~1.2 sn)
BOZ_ORAN = 1 / 700         # bit bozma: her ~700 baytta bir bayt bozulur (artırırsan daha bozuk)
BOZ_KORU = 48              # paket başındaki bu kadar bayta dokunma (başlıklar bozulmasın)
TAMPON = 96                # geçmiş kare arabelleği (~3.2 sn)
TAKIL_KARE, TAKIL_TEKRAR = 5, 3     # takılma: 5 karelik parçayı 3 kez oynat
HAYALET = ((3, 0.13), (6, 0.11), (9, 0.09), (12, 0.08), (15, 0.065), (18, 0.055), (22, 0.045), (26, 0.035))   # (kaç kare geri, saydamlık) — 8 yankı
RENK_GECIKME, RENK_KAYMA = 12, 6    # renk katmanı 12 kare geriden ve 6 piksel kaymış
MUZIK_KAYNAK = "Desktop Audio"      # (yedek yol) ses kaynağı; asıl yol bilgisayarın hoparlör sesini doğrudan dinler
BAS_HZ = (35, 160)                  # bas vuruşu aranan frekans aralığı
BAS_ARA = 0.20                      # iki bas vuruşu arasında en az 0.20 sn
# MUSIC settings + general settings: written by kaflx_mosh.lua (OBS > Tools > Scripts) into
# settings.json; read live (no restart needed).
AYAR_DOSYA = os.path.join(APP_DIR, "settings.json")
DURUM_DOSYA = os.path.join(APP_DIR, "status.json")        # engine status for the script window checklist
# general settings (strings): effect scene, Kick channel for channel-point rewards
CFG = {"scene": "Scene", "kick_channel": "", "kick_chatroom": "", "reward_title": "Crash the stream", "reward_seconds": 12.0}
AYAR_VARSAYILAN = {             # = "Dengeli" şablonu
    "karisim": 0.85,            # mosh'un canlı görüntünün üstüne biniş oranı (1 = tam mosh)
    "patlama_sn": 0.20,         # vuruşta bloom (patlama) süresi
    "akis_sn": 0.30,            # patlamadan sonra mosh'un akmaya devam ettiği süre (4 = hiç durmaz)
    "donus_sn": 0.40,           # mosh'tan temiz görüntüye yumuşak geçiş (0 = sert kesme)
    "zoom": 0.14,               # zoom darbesi (0.14 = %14; vuruş gücüyle %7-%14 arası)
    "zoom_sonum": 0.82,         # zoom her karede bu oranla söner
    "dongu": 8,                 # kaç vuruşta bir büyük vuruş (0 = kapalı, hepsi eşit)
    "hafif": 0.60,              # döngüdeki hafif vuruşların gücü
    "vurgu": 1.70,              # büyük vuruşun çarpanı (daha uzun patlama, daha büyük zoom)
    "esik": 0.35,               # bu güçten zayıf vuruşlar mosh yapmaz (sadece zoom)
    "tazele": 0,                # her N vuruşta zorla temizle (0 = kapalı)
    "erime": False,             # mosh akarken ekstra kare at (eski sert erime)
    "bas_esik": 1.55,           # bas vuruşu hassasiyeti: enerji ortalamanın bu katını geçince vuruş
}
AYAR = dict(AYAR_VARSAYILAN)
AYAR_SINIR = {"karisim": (0.0, 1.0), "patlama_sn": (0.02, 2.0), "akis_sn": (0.0, 4.0), "donus_sn": (0.0, 3.0),
              "zoom": (0.0, 0.5), "zoom_sonum": (0.3, 0.97), "dongu": (0, 32), "hafif": (0.0, 1.0),
              "vurgu": (0.5, 4.0), "esik": (0.0, 1.0), "tazele": (0, 32), "bas_esik": (1.05, 4.0)}
SYNC_KARE, SYNC_SN = 4, 0.32        # sync takılma: vuruşta son 4 kareyi döngüye al, en fazla 0.32 sn

# ÇÖKME zamanlaması (basıştan itibaren saniye)
COKME_BLOK, COKME_DONUK, COKME_SIYAH = 1.3, 2.6, 4.2     # blok bozulma başlar / görüntü donar + simge / ekran kararır
COKME_SES = ((0.70, True), (0.82, False), (1.05, True), (1.20, False), (1.50, True), (1.58, False),
             (1.75, True), (2.00, False), (2.10, True), (2.25, False), (2.50, True))   # (an, sessiz mi) → ses takılır, sonra kesilir
SIMGE_R, SIMGE_KALINLIK, SIMGE_TUR = 19.5, 4.5, 0.85     # Kick yükleniyor simgesi: yarıçap, çizgi, bir tur süresi (720p'de)
SIMGE_RENK = (167, 53, 70)                               # Kick yeşili (#53FC18) Y, U, V
# Kick channel-point reward (title set in the script window) → fake crash, fixes itself after reward_seconds
PUSHER_KEY, PUSHER_KUME = "34bf7a0ff419a2a775b9", "us2"     # Kick's public chat (Pusher) key

SAHNE = CFG["scene"]                 # effect scene (changed live from settings.json)
MOSH_TETIK, BLOOM_TETIK, BOZ_TETIK, SLIT_TETIK = "MOSH TOGGLE", "MOSH BLOOM", "MOSH CORRUPT", "MOSH SLIT"
SYNC_TETIK, MUZIK_TETIK, RENK_TETIK, TAKIL_TETIK, HAYALET_TETIK = "MOSH SYNC", "MOSH MUSIC", "MOSH COLOR", "MOSH STUTTER", "MOSH GHOST"
COKME_TETIK = "MOSH CRASH"
TETIKLER = (MOSH_TETIK, BLOOM_TETIK, BOZ_TETIK, SLIT_TETIK, SYNC_TETIK, MUZIK_TETIK, RENK_TETIK, TAKIL_TETIK, HAYALET_TETIK, COKME_TETIK)
ACKAPA = {BOZ_TETIK: "boz", SLIT_TETIK: "slit", MUZIK_TETIK: "muzik", RENK_TETIK: "renk", TAKIL_TETIK: "takil", HAYALET_TETIK: "hayalet", SYNC_TETIK: "sync"}
KATMAN_SAHNE, KATMAN_KAYNAK, DSK_ADI = "MOSH LAYER", "MOSH", "KAFLX MOSH"
PORTLAR = [4455, 4444]


def obs_ws_ayar():
    """Port and password of OBS's WebSocket server, read from OBS's own config (OBS 31+: user.ini, older: global.ini)."""
    kok = os.path.join(os.environ.get("APPDATA", ""), "obs-studio")
    try:  # newer obs-websocket keeps its settings in this JSON file
        with open(os.path.join(kok, "plugin_config", "obs-websocket", "config.json"), encoding="utf-8-sig") as f:
            j = json.load(f)
        return {"enabled": j.get("server_enabled", True), "port": int(j.get("server_port", 4455)),
                "auth": j.get("auth_required", False), "password": j.get("server_password", "")}
    except Exception:
        pass
    for ad in ("user.ini", "global.ini"):
        c = configparser.ConfigParser(strict=False, interpolation=None)
        c.optionxform = str
        try:
            with open(os.path.join(kok, ad), encoding="utf-8-sig") as f:
                c.read_file(f)
        except Exception:
            continue
        if c.has_section("OBSWebSocket"):
            s = c["OBSWebSocket"]
            return {"enabled": s.get("ServerEnabled", "true").lower() == "true",
                    "port": int(s.get("ServerPort", "4455") or 4455),
                    "auth": s.get("AuthRequired", "false").lower() == "true",
                    "password": s.get("ServerPassword", "")}
    return {}


def ws_kimlik(sifre, auth):
    gizli = base64.b64encode(hashlib.sha256((sifre + auth["salt"]).encode()).digest()).decode()
    return base64.b64encode(hashlib.sha256((gizli + auth["challenge"]).encode()).digest()).decode()
TEST = "--test" in sys.argv

LOG_DOSYA = os.path.join(APP_DIR, "kaflx_mosh_log.txt")
SES_DOSYA = os.path.join(APP_DIR, "crash_muted.json")   # çökmede susturulan sesler (program kapanırsa geri açmak için)


def log(*a):
    satir = time.strftime("%H:%M:%S") + " " + " ".join(str(x) for x in a)
    try:
        print(satir, flush=True)
    except Exception:
        pass                                    # pythonw: no console
    try:
        if os.path.getsize(LOG_DOSYA) > 2_000_000:
            os.replace(LOG_DOSYA, LOG_DOSYA + ".old")
    except OSError:
        pass
    try:
        with open(LOG_DOSYA, "a", encoding="utf-8") as f:
            f.write(satir + "\n")
    except Exception:
        pass


class Durum:
    mosh = bloom = boz = slit = muzik = renk = takil = hayalet = sync = False
    cokme = False          # sahte yayın çökmesi
    cokme_t = 0.0          # çökmenin başladığı an (perf_counter)
    cokme_no = 0           # her çökme/düzelmede artar
    vurus_no = 0           # her bas vuruşunda artar
    vurus_guc = 0.0        # son vuruşun gücü (0-1)
    ritim_dogrudan = False # hoparlör sesi doğrudan dinlenebiliyor mu
    temizle = False        # bir sonraki kare temiz anahtar kare olsun
    gorunur = False

    def aktif(self):
        return (self.mosh or self.bloom or self.boz or self.slit or self.muzik or self.renk
                or self.takil or self.hayalet or self.sync or self.cokme)


D = Durum()
kilit = threading.Lock()
OBS_BAG = None
DURUM = {"version": VERSION, "obs": False, "obs_error": "", "video": False, "dsk": None,
         "kick": "", "audio": "", "scene_ok": None, "missing": []}


def durum_yazici():
    """Writes status.json every second (heartbeat) for the checklist in the script window."""
    while True:
        ayar_oku()                              # settings changes also apply while there is no video
        try:
            d = dict(DURUM, t=time.time(), missing_text=", ".join(DURUM["missing"]))
            tmp = DURUM_DOSYA + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(d, f)
            os.replace(tmp, DURUM_DOSYA)
        except Exception:
            pass
        time.sleep(1.0)


_ayar_mt = None


_ayar_kilit = threading.Lock()


def ayar_oku():
    """Reloads settings.json when it changed."""
    with _ayar_kilit:
        _ayar_oku()


def _ayar_oku():
    global _ayar_mt
    try:
        mt = os.stat(AYAR_DOSYA).st_mtime
    except OSError:
        return
    if mt == _ayar_mt:
        return
    try:
        with open(AYAR_DOSYA, encoding="utf-8") as f:
            d = json.load(f)
    except Exception:
        return                              # tam yazılmadan okunduysa bir sonraki turda tekrar
    _ayar_mt = mt
    yeni = dict(AYAR_VARSAYILAN)
    for k, v0 in AYAR_VARSAYILAN.items():
        if k not in d:
            continue
        try:
            if isinstance(v0, bool):
                v = bool(d[k])
            elif isinstance(v0, int):
                v = int(round(float(d[k])))
            else:
                v = float(d[k])
        except Exception:
            continue
        if k in AYAR_SINIR:
            lo, hi = AYAR_SINIR[k]
            v = max(lo, min(hi, v))
        yeni[k] = v
    AYAR.update(yeni)
    global SAHNE
    eski_sahne, eski_kick = CFG["scene"], (CFG["kick_channel"], CFG["kick_chatroom"])
    for k, v0 in CFG.items():
        if k in d:
            try:
                CFG[k] = float(d[k]) if isinstance(v0, float) else str(d[k]).strip()
            except Exception:
                pass
    if not CFG["scene"]:
        CFG["scene"] = "Scene"
    SAHNE = CFG["scene"]
    log("Settings loaded" + (" (" + str(d.get("sablon")) + ")" if d.get("sablon") else "") + ": scene=" + SAHNE + ", "
        + ", ".join("%s=%s" % (k, AYAR[k]) for k in AYAR_VARSAYILAN))
    if SAHNE != eski_sahne and OBS_BAG and OBS_BAG.ws:
        threading.Thread(target=OBS_BAG.idleri_al, daemon=True).start()
    if (CFG["kick_channel"], CFG["kick_chatroom"]) != eski_kick:
        KICK_DEGISTI.set()


KICK_DEGISTI = threading.Event()


def karistir(temiz, mosh, w):
    """Mosh'lanmış kareyi canlı karenin üstüne w oranında bindirir (yuv420p, uint8)."""
    k = int(w * 256 + 0.5)
    if k >= 256:
        return mosh
    if k <= 0:
        return temiz
    o = mosh.astype(np.uint16)
    o *= k
    o += temiz.astype(np.uint16) * (256 - k)
    o >>= 8
    return o.astype(np.uint8)


_son_log = {}


def log1(anahtar, *a):
    """log, but skip the line if it is the same as last time for this key (no spam while waiting)."""
    metin = " ".join(str(x) for x in a)
    if _son_log.get(anahtar) != metin:
        _son_log[anahtar] = metin
        log(*a)


def vurus_bildir(guc):
    with kilit:
        D.vurus_guc = float(max(0.0, min(1.0, guc)))
        D.vurus_no += 1


class Ritim(threading.Thread):
    """Bilgisayarın hoparlör sesini (WASAPI loopback) dinler, bas vuruşlarını bulur."""
    def __init__(self):
        super().__init__(daemon=True)

    def run(self):
        while True:
            try:
                import soundcard as sc
                hop = sc.default_speaker()
                mik = sc.get_microphone(id=str(hop.name), include_loopback=True)
                SR, N = 48000, 1024
                pencere = np.hanning(N).astype(np.float32)
                fr = np.fft.rfftfreq(N, 1 / SR)
                bant = (fr >= BAS_HZ[0]) & (fr <= BAS_HZ[1])
                ort, tepe, onceki, son = 1e-6, 1e-6, 0.0, 0.0
                with mik.recorder(samplerate=SR, channels=2, blocksize=N) as kayit:
                    D.ritim_dogrudan = True
                    log("Listening to music: " + hop.name + " (bass beats)")
                    DURUM["audio"] = hop.name
                    while True:
                        x = kayit.record(numframes=N)
                        if not (D.muzik or D.sync):
                            continue
                        m = x.mean(axis=1) if x.ndim == 2 else x
                        if len(m) < N:
                            continue
                        e = float(np.abs(np.fft.rfft(m[-N:] * pencere))[bant].mean())
                        tepe = max(e, tepe * 0.9995)
                        simdi = time.perf_counter()
                        bas_esik = AYAR["bas_esik"]
                        if (e > ort * bas_esik and e > tepe * 0.22 and e > onceki
                                and simdi - son > BAS_ARA):
                            son = simdi
                            vurus_bildir((e / ort - bas_esik) / 2.0 + 0.45)
                        onceki = e
                        ort = ort * 0.96 + e * 0.04                  # ~0.5 sn'lik ortalama
            except Exception as ex:
                D.ritim_dogrudan = False
                log("Could not listen to the speakers (falling back to OBS audio levels):", repr(ex)[:200])
                DURUM["audio"] = ""
                time.sleep(30)


def _norm(x):
    import unicodedata
    x = str(x or "").replace("ı", "i").replace("İ", "i").lower()
    x = "".join(c for c in unicodedata.normalize("NFD", x) if unicodedata.category(c) != "Mn")
    return " ".join("".join(c if c.isalnum() else " " for c in x).split())


class Kick(threading.Thread):
    """Kick sohbet akışını dinler; 'Yayını Çökert' ödülü alınınca yayını çökertir."""
    def __init__(self):
        super().__init__(daemon=True)

    def odul(self, d):
        try:
            if isinstance(d, str):
                d = json.loads(d)
        except Exception:
            return
        if not isinstance(d, dict):
            return
        rw = d.get("reward") if isinstance(d.get("reward"), dict) else {}
        us = d.get("user") if isinstance(d.get("user"), dict) else {}
        baslik = d.get("reward_title") or rw.get("title") or rw.get("name") or d.get("title") or ""
        kim = d.get("username") or us.get("username") or us.get("slug") or ""
        if CFG["reward_title"] and _norm(baslik) == _norm(CFG["reward_title"]):
            log("Channel-point reward: " + str(baslik) + " · " + str(kim))
            if OBS_BAG:
                OBS_BAG.odul_cokme(str(kim))

    def chatroom(self):
        """Chatroom id: the typed number, or looked up from the channel name (Kick's API may refuse; then type the id)."""
        if CFG["kick_chatroom"].isdigit():
            return int(CFG["kick_chatroom"])
        kanal = CFG["kick_channel"].strip().lower().replace("https://", "").replace("kick.com/", "").strip("/")
        if not kanal:
            return None
        import urllib.request
        hata = ""
        for url in ("https://kick.com/api/v2/channels/%s" % kanal, "https://kick.com/api/v1/channels/%s" % kanal):
            try:
                rq = urllib.request.Request(url, headers={
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36",
                    "Accept": "application/json"})
                with urllib.request.urlopen(rq, timeout=10) as r:
                    cid = (json.loads(r.read().decode("utf-8")).get("chatroom") or {}).get("id")
                if cid:
                    return int(cid)
            except Exception as ex:
                hata = repr(ex)[:120]
        log("Kick: could not find the chatroom id of '%s' (%s). Type the chatroom id in the script window." % (kanal, hata))
        return -1

    def run(self):
        import websocket
        geri = 1
        while True:
            KICK_DEGISTI.clear()
            oda = self.chatroom()
            if oda is None:
                DURUM["kick"] = ""                          # rewards not used
                KICK_DEGISTI.wait()
                continue
            if oda < 0:
                DURUM["kick"] = "chatroom id not found"
                KICK_DEGISTI.wait(600)
                continue
            ws = None
            try:
                ws = websocket.create_connection("wss://ws-%s.pusher.com/app/%s?protocol=7&client=js&version=8.4.0&flash=false" % (PUSHER_KUME, PUSHER_KEY), timeout=30)
                ws.settimeout(5)
                while not KICK_DEGISTI.is_set():
                    try:
                        m = json.loads(ws.recv())
                    except websocket.WebSocketTimeoutException:
                        continue
                    ev = m.get("event", "")
                    if ev == "pusher:connection_established":
                        ws.send(json.dumps({"event": "pusher:subscribe", "data": {"auth": "", "channel": "chatroom_%d" % oda}}))
                    elif ev == "pusher_internal:subscription_succeeded":
                        geri = 1
                        DURUM["kick"] = "listening (chatroom %d)" % oda
                        log("Kick: listening for channel-point rewards (chatroom %d)." % oda)
                    elif ev == "pusher:ping":
                        ws.send(json.dumps({"event": "pusher:pong", "data": {}}))
                    elif "RewardRedeem" in ev:
                        self.odul(m.get("data"))
            except Exception as ex:
                DURUM["kick"] = "disconnected"
                log("Kick connection lost, retrying:", repr(ex)[:120])
                KICK_DEGISTI.wait(geri)
                geri = min(geri * 2, 60)
            finally:
                try:
                    ws and ws.close()
                except Exception:
                    pass


# ----------------------------- OBS bağlantısı -----------------------------
class OBS(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True)
        self.ws = None
        self.ids = {}
        self.n = 0
        self.bekle = {}
        self.gonder_kilit = threading.Lock()
        self.ort = 0.0
        self.son_vurus = 0.0

    def istek(self, tip, veri, bekle=True):
        if not self.ws:
            return None
        self.n += 1
        rid = "m%d" % self.n
        ev = threading.Event() if bekle else None
        if bekle:
            self.bekle[rid] = [ev, None]
        try:
            with self.gonder_kilit:
                self.ws.send(json.dumps({"op": 6, "d": {"requestType": tip, "requestId": rid, "requestData": veri}}))
        except Exception:
            return None
        if not bekle:
            return None
        ev.wait(3)
        return self.bekle.pop(rid, [None, None])[1]

    def cevap(self, tip, veri):
        r = self.istek(tip, veri) or {}
        return r.get("responseData") or {}

    def dsk(self, istek, veri):
        veri = dict(veri, view_name="")
        return self.istek("CallVendorRequest", {"vendorName": "downstream-keyer", "requestType": istek, "requestData": veri})

    def dsk_hazirla(self):
        r = self.dsk("get_downstream_keyers", {})
        if r is None or not (r.get("requestStatus") or {}).get("result"):
            log("Downstream Keyer plugin not found! Install it (see README).")
            DURUM["dsk"] = False
            return
        self.dsk("add_downstream_keyer", {"dsk_name": DSK_ADI})        # zaten varsa hata döner, sorun değil
        self.dsk("dsk_add_scene", {"dsk_name": DSK_ADI, "scene": KATMAN_SAHNE})
        self.dsk("dsk_select_scene", {"dsk_name": DSK_ADI, "scene": KATMAN_SAHNE})
        log("Downstream Keyer ready (" + DSK_ADI + ").")
        DURUM["dsk"] = True

    def sanal_kamera(self):
        if KAYNAK != "sanalkamera":
            return
        if not self.cevap("GetVirtualCamStatus", {}).get("outputActive"):
            self.istek("StartVirtualCam", {})
            log("Virtual Camera started.")

    def katman(self, acik):
        if D.gorunur == acik:
            return
        D.gorunur = acik
        kid = self.ids.get("katman")
        if kid is not None:
            self.istek("SetSceneItemEnabled", {"sceneName": KATMAN_SAHNE, "sceneItemId": kid, "sceneItemEnabled": bool(acik)}, bekle=False)

    def guncelle(self):
        if D.aktif():
            threading.Thread(target=self.katman, args=(True,), daemon=True).start()   # okuma döngüsünü bekletmesin
        else:
            threading.Timer(0.45, lambda: (not D.aktif()) and self.katman(False)).start()

    # --- ÇÖKME: ses takılması ---
    def acik_sesler(self):
        """Şu an susturulmamış tüm ses kaynakları."""
        acik = []
        ses_turleri = ("wasapi_output_capture", "wasapi_input_capture", "wasapi_process_output_capture")
        for g in self.cevap("GetInputList", {}).get("inputs", []):
            ad = g.get("inputName")
            tur = g.get("inputKind") or g.get("unversionedInputKind") or ""
            if not tur.startswith(ses_turleri):
                # yalnızca yayında görünen (aktif) kaynaklar: medya/tarayıcı kaynaklarının çoğu zaten kapalı
                if not self.cevap("GetSourceActive", {"sourceName": ad}).get("videoActive"):
                    continue
            m = self.istek("GetInputMute", {"inputName": ad}) or {}
            if (m.get("requestStatus") or {}).get("result") and not (m.get("responseData") or {}).get("inputMuted"):
                acik.append(ad)
        return acik

    def sustur(self, adlar, sessiz):
        for ad in adlar:
            self.istek("SetInputMute", {"inputName": ad, "inputMuted": bool(sessiz)}, bekle=False)

    def cokme_sesi(self, no, t0):
        adlar = self.acik_sesler()
        self.cokme_adlar = adlar
        try:
            with open(SES_DOSYA, "w", encoding="utf-8") as f:
                json.dump(adlar, f, ensure_ascii=False)
        except Exception:
            pass
        log("CRASH: audio stutter (" + ", ".join(adlar) + ")")
        for an, sessiz in COKME_SES:
            bekle = t0 + an - time.perf_counter()
            if bekle > 0:
                time.sleep(bekle)
            if D.cokme_no != no or not D.cokme:
                return                                  # bu arada düzeltildi
            self.sustur(adlar, sessiz)

    def sesi_geri_ac(self):
        adlar = getattr(self, "cokme_adlar", None)
        if adlar is None:
            try:
                with open(SES_DOSYA, encoding="utf-8") as f:
                    adlar = json.load(f)
            except Exception:
                adlar = []
        if adlar:
            self.sustur(adlar, False)
            time.sleep(0.35)
            self.sustur(adlar, False)                   # takılma adımıyla çakışırsa diye bir kez daha
            log("Audio unmuted again (" + ", ".join(adlar) + ")")
        self.cokme_adlar = None
        try:
            os.remove(SES_DOSYA)
        except Exception:
            pass

    def cokme_ayarla(self, acik, kaynak=""):
        """Çökmeyi başlatır/bitirir (kilit altında çağrılmalı). Döner: yeni çökme numarası."""
        if bool(acik) == D.cokme:
            return D.cokme_no
        D.cokme = bool(acik)
        D.cokme_no += 1
        if D.cokme:
            D.cokme_t = time.perf_counter()
            log("CRASH started (" + kaynak + ")")
            threading.Thread(target=self.cokme_sesi, args=(D.cokme_no, D.cokme_t), daemon=True).start()
        else:
            D.temizle = True
            log("CRASH over, stream back (" + kaynak + ")")
            threading.Thread(target=self.sesi_geri_ac, daemon=True).start()
        return D.cokme_no

    def odul_cokme(self, kim):
        """Kanal puanı ödülü: yayın çöker, ODUL_SURE sn sonra kendiliğinden düzelir."""
        with kilit:
            if D.cokme:
                log("REWARD (" + kim + "): already crashed")
                return
            no = self.cokme_ayarla(True, "reward · " + kim)
        self.guncelle()

        def bitir():
            with kilit:
                if D.cokme and D.cokme_no == no:          # bu arada tuşla düzeltilmediyse
                    self.cokme_ayarla(False, "reward time over")
            self.guncelle()
        threading.Timer(max(2.0, CFG["reward_seconds"]), bitir).start()

    def tetik_olustur(self, ad):
        """Eksik tetik kaynağını (gizli 2x2 renk kaynağı) Scene'e ekler."""
        r = self.istek("CreateInput", {"sceneName": SAHNE, "inputName": ad, "inputKind": "color_source_v3",
                                       "inputSettings": {"width": 2, "height": 2, "color": 0}, "sceneItemEnabled": False}) or {}
        if not (r.get("requestStatus") or {}).get("result"):
            self.istek("CreateSceneItem", {"sceneName": SAHNE, "sourceName": ad, "sceneItemEnabled": False})
        sid = self.cevap("GetSceneItemId", {"sceneName": SAHNE, "sourceName": ad}).get("sceneItemId")
        if sid is not None:
            self.istek("SetSceneItemTransform", {"sceneName": SAHNE, "sceneItemId": sid, "sceneItemTransform": {"positionX": 2080, "positionY": 220}}, bekle=False)
            self.istek("SetSceneItemLocked", {"sceneName": SAHNE, "sceneItemId": sid, "sceneItemLocked": True}, bekle=False)
            log("Trigger source added: " + ad)
        return sid

    def idleri_al(self):
        if os.path.exists(SES_DOSYA) and not D.cokme:   # önceki çökmeden kapalı kalmış ses varsa aç
            self.sesi_geri_ac()
        for ad in TETIKLER:
            self.ids[ad] = self.cevap("GetSceneItemId", {"sceneName": SAHNE, "sourceName": ad}).get("sceneItemId")
            if self.ids[ad] is None and ad == COKME_TETIK:
                self.ids[ad] = self.tetik_olustur(ad)
        self.ids["katman"] = self.cevap("GetSceneItemId", {"sceneName": KATMAN_SAHNE, "sourceName": KATMAN_KAYNAK}).get("sceneItemId")
        if self.ids["katman"] is not None:
            self.istek("SetSceneItemEnabled", {"sceneName": KATMAN_SAHNE, "sceneItemId": self.ids["katman"], "sceneItemEnabled": False}, bekle=False)
        eksik = [k for k, v in self.ids.items() if v is None]
        DURUM["missing"] = eksik
        DURUM["scene_ok"] = bool(self.cevap("GetSceneItemList", {"sceneName": SAHNE}).get("sceneItems") is not None)
        if eksik and eksik == getattr(self, "_son_eksik", None):
            threading.Timer(3, self.idleri_al).start()      # same problem as last time: retry quietly
            return
        self._son_eksik = eksik
        log("Connected to OBS." + (" Missing sources: " + ", ".join(eksik) + " (OBS may still be loading, or press 'Set up / repair' in the script window; checking again in 3 s)" if eksik else " Ready."))
        if eksik:
            threading.Timer(3, self.idleri_al).start()
            return
        for ad, alan in ACKAPA.items():                  # aç/kapa tetiklerinin şu anki hali
            acik = bool(self.cevap("GetSceneItemEnabled", {"sceneName": SAHNE, "sceneItemId": self.ids[ad]}).get("sceneItemEnabled"))
            with kilit:
                setattr(D, alan, acik)
        self.dsk_hazirla()
        self.sanal_kamera()
        D.gorunur = False
        if D.aktif():
            self.katman(True)

    def tetik(self, sahne_item, acik):
        ad = next((k for k in TETIKLER if self.ids.get(k) == sahne_item), None)
        if ad is None:
            return
        with kilit:
            if ad == MOSH_TETIK:
                D.mosh = not D.mosh                         # her basış aç/kapa
                log("MOSH", "ON" if D.mosh else "off")
            elif ad == COKME_TETIK:
                self.cokme_ayarla(not D.cokme, "trigger")      # her basış: çök / düzel
            elif ad == BLOOM_TETIK:
                D.bloom = bool(acik)                       # basılı tutulduğu sürece
                log("BLOOM", "ON" if D.bloom else "off")
            else:
                alan = ACKAPA[ad]
                setattr(D, alan, bool(acik))
                log(alan.upper(), "ON" if acik else "off")
            if not D.mosh and not D.bloom:
                D.temizle = True
        self.guncelle()

    def ses(self, e):
        # yedek yol: hoparlör sesi doğrudan dinlenemiyorsa OBS'in ses seviyelerinden vuruş çıkar (bas ayrımı yok)
        if D.ritim_dogrudan or not (D.muzik or D.sync):
            return
        for g in e.get("inputs", []):
            if g.get("inputName") != MUZIK_KAYNAK:
                continue
            seviyeler = g.get("inputLevelsMul") or []
            s = max((k[1] for k in seviyeler if len(k) > 1), default=0.0)
            simdi = time.perf_counter()
            if s > self.ort * 1.45 and s > 0.06 and simdi - self.son_vurus > 0.26:
                self.son_vurus = simdi
                vurus_bildir(min(1.0, (s / max(self.ort, 1e-4) - 1.45) / 1.5 + 0.4))
            self.ort = self.ort * 0.93 + s * 0.07

    def run(self):
        import websocket
        global OBS_BAG
        OBS_BAG = self
        pi = 0
        son_hata = ""
        while True:
            ayar = obs_ws_ayar()
            portlar = [ayar["port"]] + [p for p in PORTLAR if p != ayar["port"]] if ayar.get("port") else PORTLAR
            port = portlar[pi % len(portlar)]
            pi += 1
            try:
                ws = websocket.create_connection("ws://127.0.0.1:%d" % port, timeout=5)
                ws.settimeout(None)
                hello = json.loads(ws.recv())
                kimlik = {"rpcVersion": 1, "eventSubscriptions": 128 | 65536}   # scene items + audio levels
                auth = hello.get("d", {}).get("authentication")
                if auth:
                    kimlik["authentication"] = ws_kimlik(ayar.get("password", ""), auth)
                ws.send(json.dumps({"op": 1, "d": kimlik}))
                self.ws = ws
                while True:
                    m = json.loads(ws.recv())
                    if m.get("op") == 2:
                        DURUM["obs"], DURUM["obs_error"], son_hata = True, "", ""
                        with kilit:                      # yeni bağlantı: eski durumu sıfırla
                            if D.mosh or D.bloom:
                                D.temizle = True
                            D.mosh = D.bloom = False
                            if D.cokme:
                                D.cokme = False
                                D.cokme_no += 1
                                D.temizle = True
                        D.gorunur = None
                        threading.Thread(target=self.idleri_al, daemon=True).start()
                    elif m.get("op") == 7:
                        b = self.bekle.get(m["d"]["requestId"])
                        if b:
                            b[1] = m["d"]
                            b[0].set()
                    elif m.get("op") == 5:
                        t, e = m["d"]["eventType"], m["d"].get("eventData", {})
                        if t == "InputVolumeMeters":
                            self.ses(e)
                        elif t == "SceneItemEnableStateChanged" and e.get("sceneName") == SAHNE:
                            self.tetik(e.get("sceneItemId"), e.get("sceneItemEnabled"))
                        elif t in ("SceneItemCreated", "SceneItemRemoved"):
                            threading.Thread(target=self.idleri_al, daemon=True).start()
            except Exception as ex:
                if self.ws:
                    log("Lost connection to OBS, retrying...", ex)
                self.ws = None
                DURUM["obs"] = False
                if ayar and not ayar.get("enabled", True):
                    hata = "WebSocket server is off"
                elif "4009" in repr(ex) or "Authentication" in repr(ex):
                    hata = "WebSocket password rejected"
                else:
                    hata = "cannot reach OBS WebSocket"
                DURUM["obs_error"] = hata
                if hata != son_hata:
                    log("OBS:", hata, repr(ex)[:100])
                    son_hata = hata
                time.sleep(2)


# ----------------------------- görüntü hattı -----------------------------
def mosh_kodlayici():
    cc = av.CodecContext.create("mpeg4", "w")
    cc.width, cc.height, cc.pix_fmt = W, H, "yuv420p"
    cc.time_base = Fraction(1, 1000)
    cc.framerate = Fraction(FPS, 1)
    cc.bit_rate = BITRATE
    cc.gop_size = 30               # her 1 sn anahtar kare; mosh açıkken bunlar atılıyor
    cc.max_b_frames = 0
    cc.options = {"sc_threshold": "1000000000", "qmin": "2", "qmax": "14", "mbd": "simple"}
    return cc


def cozucu():
    dc = av.CodecContext.create("mpeg4", "r")
    dc.thread_count = 1            # çerçeve iş parçacığı gecikme ekler
    return dc


def cikis_akisi(cikis):
    st = cikis.add_stream("mpeg4", rate=FPS)
    cc = st.codec_context
    cc.width, cc.height, cc.pix_fmt = W, H, "yuv420p"
    cc.time_base = Fraction(1, 1000)
    st.time_base = Fraction(1, 90000)
    cc.bit_rate = 14_000_000
    cc.gop_size = 15
    cc.max_b_frames = 0
    cc.options = {"qmin": "2", "qmax": "8"}
    return st


def giris_ac():
    if os.environ.get("MOSH_GIRIS"):                    # deneme: dosyadan oku
        return av.open(os.environ["MOSH_GIRIS"])
    if KAYNAK == "sanalkamera":
        log1("bekle", "Waiting for video (OBS Virtual Camera)...")
        return av.open(SANAL_KAMERA, format="dshow", options={"rtbufsize": "128M"}, timeout=(10, 5))
    log("Waiting for video (Source Record → rtmp 1936)...")
    return av.open(GIRIS_RTMP, format="flv", options={"listen": "1", "fflags": "nobuffer"}, timeout=(3600, 5))


def boz(veri):
    b = bytearray(veri)
    n = len(b)
    if n <= BOZ_KORU + 4:
        return bytes(b)
    adet = max(1, int((n - BOZ_KORU) * BOZ_ORAN * random.uniform(0.5, 1.6)))
    for _ in range(adet):
        i = random.randrange(BOZ_KORU, n)
        if random.random() < 0.7:
            b[i] ^= 1 << random.randrange(8)            # tek bit çevir
        else:
            b[i] = random.randrange(256)                # baytı tamamen değiştir
    return bytes(b)


# yuv420p kare = (H*3/2, W) dizi: önce Y (H satır), sonra U ve V (her biri H/4 satır)
YB, UB, VB = H, H + H // 4, H + H // 2


class Tampon:
    """Son TAMPON karenin halkası."""
    def __init__(self):
        self.k = np.zeros((TAMPON, H * 3 // 2, W), np.uint8)
        self.i = -1
        self.dolu = 0
        self.durdur = False

    def ekle(self, a):
        if self.durdur:
            return
        self.i = (self.i + 1) % TAMPON
        self.k[self.i] = a
        self.dolu = min(TAMPON, self.dolu + 1)

    def geri(self, n):                                  # n kare önceki (0 = en son)
        n = min(n, max(0, self.dolu - 1))
        return self.k[(self.i - n) % TAMPON]


class Slit:
    def __init__(self):
        self.y = None
        self.i = 0
        self.dolu = 0
        satir = np.arange(H)
        self.gecikme_y = ((H - 1 - satir) * (SLIT_KARE - 1) // (H - 1)).astype(np.int64)
        satir2 = np.arange(H // 2)
        self.gecikme_c = ((H // 2 - 1 - satir2) * (SLIT_KARE - 1) // (H // 2 - 1)).astype(np.int64)

    def sifirla(self):
        self.dolu = 0

    def isle(self, a):
        y = a[:YB]
        u = a[YB:UB].reshape(H // 2, W // 2)
        v = a[UB:].reshape(H // 2, W // 2)
        if self.y is None:
            self.y = np.empty((SLIT_KARE, H, W), np.uint8)
            self.u = np.empty((SLIT_KARE, H // 2, W // 2), np.uint8)
            self.v = np.empty((SLIT_KARE, H // 2, W // 2), np.uint8)
        if self.dolu == 0:                               # yeni başlarken arabelleği şimdiki kareyle doldur
            self.y[:] = y; self.u[:] = u; self.v[:] = v
        self.i = (self.i + 1) % SLIT_KARE
        self.y[self.i] = y; self.u[self.i] = u; self.v[self.i] = v
        self.dolu = min(SLIT_KARE, self.dolu + 1)
        iy = (self.i - self.gecikme_y) % SLIT_KARE
        ic = (self.i - self.gecikme_c) % SLIT_KARE
        oy = self.y[iy, np.arange(H)]
        ou = self.u[ic, np.arange(H // 2)]
        ov = self.v[ic, np.arange(H // 2)]
        return np.concatenate([oy, ou.reshape(H // 4, W), ov.reshape(H // 4, W)])


_zoom_onbellek = {}


def zoomla(a, z):
    """Merkezden z kat yakınlaştır (en yakın komşu)."""
    z = round(z, 3)
    ix = _zoom_onbellek.get(z)
    if ix is None:
        r = np.clip(((np.arange(H) - H / 2) / z + H / 2), 0, H - 1).astype(np.intp)
        c = np.clip(((np.arange(W) - W / 2) / z + W / 2), 0, W - 1).astype(np.intp)
        r2 = np.clip(((np.arange(H // 2) - H / 4) / z + H / 4), 0, H // 2 - 1).astype(np.intp)
        c2 = np.clip(((np.arange(W // 2) - W / 4) / z + W / 4), 0, W // 2 - 1).astype(np.intp)
        ix = (r, c, r2, c2)
        if len(_zoom_onbellek) > 400:
            _zoom_onbellek.clear()
        _zoom_onbellek[z] = ix
    r, c, r2, c2 = ix
    o = np.empty_like(a)
    o[:YB] = a[:YB][r][:, c]
    for s0, s1 in ((YB, UB), (UB, VB)):
        p = a[s0:s1].reshape(H // 2, W // 2)
        o[s0:s1] = p[r2][:, c2].reshape(H // 4, W)
    return o


def titret(y):
    """Satır bloklarını rastgele yana kaydırır (bantlı görüntü titremesi)."""
    for _ in range(6):
        r0 = random.randrange(0, H - 24)
        r1 = r0 + random.randrange(4, 24)
        y[r0:r1] = np.roll(y[r0:r1], random.randrange(-14, 15), axis=1)


def hayalet(tp, a):
    acc = a.astype(np.uint16) * int(256 * (1 - sum(s for _, s in HAYALET)))
    for n, s in HAYALET:
        acc += tp.geri(n).astype(np.uint16) * int(256 * s)
    return (acc >> 8).astype(np.uint8)


def renk(tp, a):
    a = a.copy()
    eski = tp.geri(RENK_GECIKME)
    for s0, s1 in ((YB, UB), (UB, VB)):
        c = eski[s0:s1].reshape(H // 2, W // 2)
        a[s0:s1] = np.roll(c, RENK_KAYMA if s0 == YB else -RENK_KAYMA, axis=1).reshape(H // 4, W)
    return a


# ----------------------------- ÇÖKME görüntüsü -----------------------------
def _simge_maskeleri(n=60, ss=4):
    """Kick yükleniyor simgesi: 270°'lik yeşil yay, n açı için kenarı yumuşak maskeler."""
    S = int(2 * (SIMGE_R + SIMGE_KALINLIK) + 6) // 2 * 2
    k = (np.arange(S * ss) + 0.5) / ss - S / 2
    xx, yy = np.meshgrid(k, k)
    d = np.hypot(xx, yy)
    aci = np.arctan2(yy, xx)
    halka = np.abs(d - SIMGE_R) <= SIMGE_KALINLIK / 2
    out = []
    for i in range(n):
        bas = 2 * np.pi * i / n
        fark = (aci - bas) % (2 * np.pi)
        m = (halka & (fark <= 1.5 * np.pi)).astype(np.float32)
        out.append(m.reshape(S, ss, S, ss).mean(axis=(1, 3)))
    return S, out


_SIMGE = None


def simge_ciz(a, t):
    global _SIMGE
    if _SIMGE is None:
        _SIMGE = _simge_maskeleri()
    S, maskeler = _SIMGE
    al = maskeler[int((t / SIMGE_TUR) * len(maskeler)) % len(maskeler)]
    y0, x0 = (H - S) // 2 // 2 * 2, (W - S) // 2 // 2 * 2
    Y = a[:YB]
    blok = Y[y0:y0 + S, x0:x0 + S].astype(np.float32)
    Y[y0:y0 + S, x0:x0 + S] = (blok * (1 - al) + SIMGE_RENK[0] * al).astype(np.uint8)
    alc = al.reshape(S // 2, 2, S // 2, 2).mean(axis=(1, 3))
    for (s0, s1), deger in zip(((YB, UB), (UB, VB)), SIMGE_RENK[1:]):
        p = a[s0:s1].reshape(H // 2, W // 2)
        b = p[y0 // 2:(y0 + S) // 2, x0 // 2:(x0 + S) // 2].astype(np.float32)
        p[y0 // 2:(y0 + S) // 2, x0 // 2:(x0 + S) // 2] = (b * (1 - alc) + deger * alc).astype(np.uint8)
    return a


def karart(a, k):
    o = np.empty_like(a)
    o[:YB] = (16 + (a[:YB].astype(np.float32) - 16) * k).astype(np.uint8)
    o[YB:] = (128 + (a[YB:].astype(np.float32) - 128) * k).astype(np.uint8)
    return o


def blok_boz(a, donuk, alan, oran):
    """16x16 bloklar: bir kısmı donmuş kareden kalır, bir kısmı yana kayar, birkaçı renkli çöp olur."""
    o = a.copy()
    donan = alan < oran
    kayan = (alan >= oran) & (alan < oran + 0.05)
    cop = (alan >= oran + 0.05) & (alan < oran + 0.0515)
    m = np.repeat(np.repeat(donan, 16, 0), 16, 1)
    o[:YB][m] = donuk[:YB][m]
    mc = np.repeat(np.repeat(donan, 8, 0), 8, 1)
    for s0, s1 in ((YB, UB), (UB, VB)):
        p = o[s0:s1].reshape(H // 2, W // 2)
        p[mc] = donuk[s0:s1].reshape(H // 2, W // 2)[mc]
    for by, bx in zip(*np.nonzero(kayan)):
        k = random.choice((-48, -32, -16, 16, 32, 48))
        y0, x0 = by * 16, bx * 16
        x1 = min(W - 16, max(0, x0 + k))
        o[y0:y0 + 16, x0:x0 + 16] = a[y0:y0 + 16, x1:x1 + 16]
    for by, bx in zip(*np.nonzero(cop)):
        u, v = random.choice(((40, 40), (210, 200), (60, 220), (200, 60)))
        o[by * 16:by * 16 + 16, bx * 16:bx * 16 + 16] = random.randrange(60, 200)
        for s0, deger in ((YB, u), (UB, v)):
            p = o[s0:s0 + H // 4].reshape(H // 2, W // 2)
            p[by * 8:by * 8 + 8, bx * 8:bx * 8 + 8] = deger
    # dikey sızma: bir blok satırı aşağı doğru uzar (bozuk akışın klasik görüntüsü)
    for _ in range(random.randint(1, 3)):
        by, bx = random.randrange(H // 16 - 2), random.randrange(W // 16)
        g = random.randint(2, 6) * 16
        y0, x0 = by * 16, bx * 16
        x1 = min(W, x0 + random.randint(3, 14) * 16)
        y1 = min(H, y0 + 16 + g)
        o[y0 + 16:y1, x0:x1] = o[y0 + 15:y0 + 16, x0:x1]
    return o


def hat():
    I = av.video.frame.PictureType.I
    NONE = av.video.frame.PictureType.NONE
    while True:
        try:
            log1("cikis", "Waiting for the OBS 'MOSH' media source to connect (tcp 47103)...")
            cikis = av.open(CIKIS, "w", format="mpegts", options={"muxdelay": "0", "muxpreload": "0"})
        except Exception as ex:
            log1("cikis", "Could not open output:", ex)
            time.sleep(1)
            continue
        try:
            giris = giris_ac()
        except Exception as ex:
            log1("giris", "Could not open input (is the Virtual Camera running?):", ex)
            DURUM["video"] = False
            try:
                cikis.close()
            except Exception:
                pass
            time.sleep(2)
            continue
        try:
            giris.streams.video[0].codec_context.thread_type = "AUTO"
        except Exception:
            pass
        st = cikis_akisi(cikis)
        mk = mosh_kodlayici()
        dc = cozucu()
        sl = Slit()
        tp = Tampon()
        t0 = time.perf_counter()
        son_pts = -1
        son_islenen = -1.0
        onceki = None
        bloom_paket = None
        bloom_once = False
        atilan = 0
        st_kare = st_paket = st_bayt = 0
        toplam_kare = 0
        p_say = 0
        takil_parca, takil_k = None, 0
        muz_gorulen = sync_gorulen = D.vurus_no
        zoom, muz_bloom_bitis, muz_akis_bitis, muz_say = 1.0, 0.0, 0.0, 0
        muz_mosh = False        # müzik yüzünden mosh akıyor mu (patlama + akış + dönüş boyunca)
        ayar_oku()
        sync_parca, sync_k, sync_bitis = None, 0, 0.0
        test_vurus = 0.0
        cok_no, cok_donuk, cok_alan, cok_son = -1, None, None, None
        st_t = time.perf_counter()
        log("Video is coming in, effects ready.")
        _son_log.clear()
        DURUM["video"] = True
        try:
            for kare in giris.decode(video=0):
                if os.environ.get("MOSH_GIRIS"):
                    time.sleep(1.0 / FPS)
                simdi = time.perf_counter() - t0
                if simdi - son_islenen < (1.0 / FPS) * 0.8:     # 60 fps gelirse 30'a indir
                    continue
                son_islenen = simdi
                toplam_kare += 1
                if toplam_kare == 1:
                    log("input frame: %dx%d %s" % (kare.width, kare.height, kare.format.name))
                if TEST:
                    with kilit:
                        D.mosh = 4 <= simdi < 8
                        D.boz = 9 <= simdi < 11
                        D.slit = 12 <= simdi < 15
                        D.hayalet = 16 <= simdi < 19
                        D.renk = 20 <= simdi < 23
                        D.takil = 24 <= simdi < 27
                        D.muzik = 28 <= simdi < 32
                        D.sync = 33 <= simdi < 37
                    if os.environ.get("MOSH_COKME_TEST"):
                        with kilit:
                            yeni = 2 <= simdi < 9
                            if yeni != D.cokme:
                                D.cokme, D.cokme_no = yeni, D.cokme_no + 1
                                D.cokme_t = time.perf_counter()
                                if not yeni:
                                    D.temizle = True
                            D.mosh = D.boz = D.slit = D.hayalet = D.renk = D.takil = D.muzik = D.sync = False
                    if 28 <= simdi < 37 and simdi - test_vurus > 0.5:
                        test_vurus = simdi
                        vurus_bildir(0.8)
                a = kare.reformat(width=W, height=H, format="yuv420p").to_ndarray()
                tp.ekle(a)
                with kilit:
                    mosh, bloom, bozuk = D.mosh, D.bloom, D.boz
                    slit, hyl, rnk, tkl, muz, syn = D.slit, D.hayalet, D.renk, D.takil, D.muzik, D.sync
                    vno, vguc = D.vurus_no, D.vurus_guc
                    cok, cok_t, cno = D.cokme, D.cokme_t, D.cokme_no
                    temizle = D.temizle
                    if temizle:
                        D.temizle = False
                if toplam_kare % 10 == 0:
                    ayar_oku()
                A = AYAR
                # MÜZİK: vuruşta zoom + patlama (bloom), kısa akış, sonra yumuşakça temize döner.
                # Arada görüntü temiz kalır → bir sonraki vuruş temiz görüntünün üstünde patlar.
                if muz and vno != muz_gorulen:
                    muz_say += 1
                    dongu = A["dongu"]
                    if dongu > 0:
                        carp = A["vurgu"] if muz_say % dongu == 0 else A["hafif"]
                    else:
                        carp = 1.0
                    zoom = max(zoom, 1.0 + A["zoom"] * (0.5 + 0.5 * vguc) * carp)
                    if vguc * carp >= A["esik"]:
                        if muz_mosh and simdi >= muz_akis_bitis and not mosh:
                            temizle = True      # dönüş bitmeden yeni vuruş: vuruşta temize kes, taze görüntüde patla
                        uz = max(0.5, min(carp, 2.5))                  # büyük vuruş daha uzun patlar
                        muz_bloom_bitis = simdi + A["patlama_sn"] * uz
                        akis = A["akis_sn"]
                        muz_akis_bitis = muz_bloom_bitis + (1e9 if akis >= 3.95 else akis * uz)
                        tz = A["tazele"]
                        if tz > 0 and muz_say % tz == 0:
                            muz_akis_bitis = muz_bloom_bitis           # bu vuruşun sonunda temizlen
                        muz_mosh = True
                muz_gorulen = vno
                if not muz:
                    zoom, muz_bloom_bitis = 1.0, 0.0
                    muz_akis_bitis = min(muz_akis_bitis, simdi)        # kapatınca da yumuşakça dön
                muz_w = 0.0                                            # müzik mosh'unun görünürlüğü
                if muz_mosh:
                    if simdi < muz_akis_bitis:
                        muz_w = 1.0
                    else:
                        d = A["donus_sn"]
                        e = 0.0 if d <= 0.01 else 1.0 - (simdi - muz_akis_bitis) / d
                        if e <= 0.0:
                            muz_mosh = False
                            if not mosh:
                                temizle = True          # görünmezken temiz anahtar kare
                        else:
                            muz_w = e * e * (3 - 2 * e)                # yumuşak (smoothstep) dönüş
                bloom_et = bloom or (muz and simdi < muz_bloom_bitis)
                mosh_et = mosh or muz_mosh
                # ÇÖKME: önce mosh, sonra blok bozulma + takılma, sonra donma + simge, sonra siyah
                ct = (time.perf_counter() - cok_t) if cok else -1.0
                if cok and cno != cok_no:
                    cok_no, cok_donuk, cok_son = cno, None, None
                    cok_alan = np.random.random((H // 16, W // 16))
                if cok:
                    mosh_et = True
                    if 0.9 <= ct < COKME_BLOK + 0.2:
                        bloom_et = True                     # akış koyulaşsın
                    if COKME_BLOK <= ct < COKME_DONUK:
                        bozuk = True
                        tkl = True                          # görüntü de takılsın
                if cok and ct >= COKME_DONUK and cok_son is not None:
                    # donmuş son kare kararır, üstünde Kick yükleniyor simgesi; sonra tamamen siyah
                    k = 0.0 if ct >= COKME_SIYAH else 1.0     # geçiş yok: donmuş kare, sonra pat diye siyah
                    o = simge_ciz(karart(cok_son, k), ct)
                    g = av.VideoFrame.from_ndarray(o, format="yuv420p")
                    pts = int(simdi * 1000)
                    if pts <= son_pts:
                        pts = son_pts + 1
                    son_pts = pts
                    g.pts, g.time_base = pts, Fraction(1, 1000)
                    for op in st.encode(g):
                        st_paket += 1
                        st_bayt += op.size
                        cikis.mux(op)
                    st_kare += 1
                    bloom_once = bloom_et
                    continue
                bloom_once = bloom_et
                # ekstra erime (kare atma): elle MOSH ve ÇÖKME'de hep, MÜZİK'te ayara bağlı
                damla_et = mosh_et and (mosh or cok or A["erime"])
                # karışım: sadece müzik mosh'u akarken (elle MOSH/BLOOM/ÇÖKME açıkken tam mosh)
                kar_w = None
                if muz_mosh and not (mosh or bloom or cok):
                    kar_w = A["karisim"] * muz_w

                # kare kaynağı: sync takılma > takılma > canlı
                if syn and vno != sync_gorulen:
                    sync_parca = [tp.geri(k).copy() for k in range(SYNC_KARE - 1, -1, -1)]
                    sync_k, sync_bitis = 0, simdi + SYNC_SN
                sync_gorulen = vno
                if syn and sync_parca is not None and simdi < sync_bitis:
                    a = sync_parca[sync_k % SYNC_KARE]
                    sync_k += 1
                elif tkl:
                    if takil_parca is None or takil_k >= TAKIL_KARE * TAKIL_TEKRAR:
                        takil_parca = [tp.geri(k).copy() for k in range(TAKIL_KARE - 1, -1, -1)]
                        takil_k = 0
                    a = takil_parca[takil_k % TAKIL_KARE]
                    takil_k += 1
                else:
                    takil_parca = None
                if slit:
                    a = sl.isle(a)
                else:
                    sl.sifirla()
                if hyl:
                    a = hayalet(tp, a)
                if rnk:
                    a = renk(tp, a)
                if zoom > 1.003:
                    a = zoomla(a, zoom)
                    zoom = 1.0 + (zoom - 1.0) * A["zoom_sonum"]

                f = av.VideoFrame.from_ndarray(a, format="yuv420p")
                pts = int(simdi * 1000)
                if pts <= son_pts:
                    pts = son_pts + 1
                son_pts = pts
                f.pts, f.time_base = pts, Fraction(1, 1000)

                # sahne değişimi tespiti (küçük gri karede ortalama fark)
                kucuk = a[:YB:27, ::27].astype(np.int16)
                kesme = onceki is not None and kucuk.shape == onceki.shape and float(np.mean(np.abs(kucuk - onceki))) > KESME_ESIK
                onceki = kucuk

                # MOSH açıkken sahne değişince yeni sahneyi anahtar kare yaptırıp onu sileriz:
                # sonraki kareler yeni sahnenin hareketini eski görüntünün üstüne uygular.
                f.pict_type = I if (temizle or (mosh_et and kesme)) else NONE
                if not bloom_et:
                    bloom_paket = None

                for p in mk.encode(f):
                    if p.is_keyframe and (mosh_et or bloom_et) and not temizle:
                        atilan += 1
                        continue                                   # anahtar kareyi at → datamosh
                    if damla_et and not bloom_et and not temizle and not p.is_keyframe:
                        p_say += 1
                        if p_say % MOSH_DAMLA == 0:
                            continue                               # referans kayar → hareket eden yerler akar
                    veri = bytes(p)
                    if bloom_et and not p.is_keyframe:
                        if bloom_paket is None:
                            bloom_paket = veri
                        else:
                            veri = bloom_paket
                    if bozuk:
                        veri = boz(veri)
                    q = av.Packet(veri)
                    q.pts = q.dts = pts
                    q.time_base = Fraction(1, 1000)
                    try:
                        cozulen = dc.decode(q)
                    except Exception:
                        cozulen = []                               # bozuk paket çözülemedi: atla
                    for g in cozulen:
                        if g.width != W or g.height != H or g.format.name != "yuv420p":
                            g = g.reformat(width=W, height=H, format="yuv420p")
                        if cok:
                            ga = g.to_ndarray()
                            if ct >= COKME_BLOK:
                                if cok_donuk is None:
                                    cok_donuk = ga.copy()
                                oran = 0.08 + 0.6 * (ct - COKME_BLOK) / (COKME_DONUK - COKME_BLOK)
                                ga = blok_boz(ga, cok_donuk, cok_alan, oran)
                            cok_son = ga
                            g = av.VideoFrame.from_ndarray(ga, format="yuv420p")
                        elif kar_w is not None and kar_w < 0.996:
                            g = av.VideoFrame.from_ndarray(karistir(a, g.to_ndarray(), kar_w), format="yuv420p")
                        g.pts, g.time_base, g.pict_type = pts, Fraction(1, 1000), NONE
                        for op in st.encode(g):
                            st_paket += 1
                            st_bayt += op.size
                            cikis.mux(op)
                st_kare += 1
                if time.perf_counter() - st_t > 10:
                    log("status: frames %d, packets %d, %d KB, dropped I %d" % (st_kare, st_paket, st_bayt // 1024, atilan))
                    st_kare = st_paket = st_bayt = 0
                    st_t = time.perf_counter()
        except Exception as ex:
            log("Video stopped:", repr(ex))
        DURUM["video"] = False
        for x in (cikis, giris):
            try:
                x.close()
            except Exception:
                pass
        time.sleep(0.5)


if __name__ == "__main__":
    import socket
    _kilit = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        _kilit.bind(("127.0.0.1", 47198))          # aynı anda tek kopya çalışsın
    except OSError:
        print("KAFLX MOSH zaten çalışıyor.")
        sys.exit(0)
    log("KAFLX MOSH %s started (input: %s)." % (VERSION, KAYNAK))
    threading.Thread(target=durum_yazici, daemon=True).start()
    ayar_oku()
    if not TEST:
        OBS().start()
        Ritim().start()
        Kick().start()
    hat()
