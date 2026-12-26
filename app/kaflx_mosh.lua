-- KAFLX MOSH · real-time datamosh & glitch effects for OBS
-- Load this in OBS: Tools > Scripts > + > kaflx_mosh.lua  (keep it in the same folder as kaflx_mosh.py)
obs = obslua

local VERSION = "1.0.0"
local KATMAN = "MOSH"                  -- media source showing the processed video
local KATMAN_SAHNE = "MOSH LAYER"      -- scene the Downstream Keyer shows on top of the stream
local DSK_URL = "https://obsproject.com/forum/resources/downstream-keyer.1254/"

-- trigger sources (hidden 2x2 color sources in the effect scene) · id, label, type
local TETIKLER = {
  {"MOSH TOGGLE",  "Mosh",                       "toggle"},
  {"MOSH BLOOM",   "Bloom (hold)",               "hold"},
  {"MOSH MUSIC",   "Music mosh (beat-synced)",   "toggle"},
  {"MOSH SYNC",    "Beat stutter",               "toggle"},
  {"MOSH STUTTER", "Stutter",                    "toggle"},
  {"MOSH SLIT",    "Slit-scan",                  "toggle"},
  {"MOSH GHOST",   "Ghost trail",                "toggle"},
  {"MOSH COLOR",   "Color split",                "toggle"},
  {"MOSH CORRUPT", "Corrupt",                    "toggle"},
  {"MOSH CRASH",   "Fake stream crash (press again to recover)", "toggle"},
}
local hotkeys = {}
local ayarlar = nil

-- ============================ helpers ============================
local function klasor() return script_path() end                            -- ends with "/"
local function win(p) return (p:gsub("/", "\\")) end
local function var_mi(p) local f = io.open(p, "rb"); if f then f:close() return true end return false end

-- start programs without a console window and without inheriting OBS's handles
-- (inherited handles kept the WebSocket port busy after OBS closed)
local ffi_ok, ffi = pcall(require, "ffi")
if ffi_ok then
  pcall(ffi.cdef, [[
    typedef struct { unsigned long cb; void* r1; void* desk; void* title; unsigned long x,y,xs,ys,xc,yc,fill,flags; unsigned short show, r2; void* r3; void *hi,*ho,*he; } KFXM_SI;
    typedef struct { void *hp, *ht; unsigned long pid, tid; } KFXM_PI;
    int CreateProcessW(const uint16_t*, uint16_t*, void*, void*, int, unsigned long, void*, const uint16_t*, KFXM_SI*, KFXM_PI*);
    int MultiByteToWideChar(unsigned int, unsigned long, const char*, int, uint16_t*, int);
    unsigned long WaitForSingleObject(void*, unsigned long);
    int CloseHandle(void*);
  ]])
end

local function genis(s)                 -- UTF-8 → UTF-16 (paths with non-English letters)
  local n = ffi.C.MultiByteToWideChar(65001, 0, s, -1, nil, 0)
  local b = ffi.new("uint16_t[?]", n + 1)
  ffi.C.MultiByteToWideChar(65001, 0, s, -1, b, n)
  return b
end

local function calistir(komut, dizin, bekle_ms)
  if ffi_ok then
    local ok, sonuc = pcall(function()
      local si = ffi.new("KFXM_SI"); si.cb = ffi.sizeof("KFXM_SI"); si.flags = 1; si.show = 0
      local pi = ffi.new("KFXM_PI")
      local d = dizin and genis(dizin) or nil
      if ffi.C.CreateProcessW(nil, genis(komut), nil, nil, 0, 0x08000000, nil, d, si, pi) == 0 then return false end
      if bekle_ms then ffi.C.WaitForSingleObject(pi.hp, bekle_ms) end
      ffi.C.CloseHandle(pi.hp); ffi.C.CloseHandle(pi.ht)
      return true
    end)
    if ok and sonuc then return true end
  end
  os.execute('start "" /min ' .. komut)
  return false
end

local function motoru_durdur(bekle)
  calistir('powershell.exe -NoProfile -WindowStyle Hidden -Command "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like \'*kaflx_mosh.py*\' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"',
           nil, bekle and 8000 or nil)
end

local function motoru_baslat()
  motoru_durdur(true)
  local k = win(klasor())
  local py = k .. "python\\pythonw.exe"
  local komut
  if var_mi(py) then komut = '"' .. py .. '" "' .. k .. 'kaflx_mosh.py"'
  else komut = 'pyw.exe -3.12 "' .. k .. 'kaflx_mosh.py"' end          -- manual install (Python 3.12 on the PC)
  calistir(komut, k, nil)
  print("KAFLX MOSH: effect engine started")
end

local function ac(hedef) os.execute('start "" "' .. hedef .. '"') end

-- ============================ OBS scene helpers ============================
local function sahne_al(ad)   -- returns source, must_release
  local s = obs.obs_get_source_by_name(ad)
  if s ~= nil then return s, true end
  local yeni = obs.obs_scene_create(ad)
  print("scene created: " .. ad)
  return obs.obs_scene_get_source(yeni), false
end

local function ekle(sahne_ad, src, x, y, gorunur)
  local scs, sahip = sahne_al(sahne_ad)
  local scene = obs.obs_scene_from_source(scs)
  local name = obs.obs_source_get_name(src)
  local item = obs.obs_scene_find_source(scene, name)
  if item == nil then item = obs.obs_scene_add(scene, src) print("added: " .. sahne_ad .. " → " .. name) end
  local pos = obs.vec2(); pos.x = x; pos.y = y
  obs.obs_sceneitem_set_pos(item, pos)
  if gorunur ~= nil then obs.obs_sceneitem_set_visible(item, gorunur) end
  obs.obs_sceneitem_set_locked(item, true)
  if sahip then obs.obs_source_release(scs) end
  return item
end

local function kaynak_al(id, ad, s)
  local src = obs.obs_get_source_by_name(ad)
  if src == nil then src = obs.obs_source_create(id, ad, s, nil) print("created: " .. ad)
  else obs.obs_source_update(src, s) end
  return src
end

local function efekt_sahnesi()
  local s = ayarlar and obs.obs_data_get_string(ayarlar, "scene") or ""
  if s == nil or s == "" then s = "Scene" end
  return s
end

local function goster(ad, acik, cevir)
  local scs = obs.obs_get_source_by_name(efekt_sahnesi())
  if scs == nil then return end
  local item = obs.obs_scene_find_source(obs.obs_scene_from_source(scs), ad)
  if item ~= nil then
    if cevir then obs.obs_sceneitem_set_visible(item, not obs.obs_sceneitem_visible(item))
    else obs.obs_sceneitem_set_visible(item, acik) end
  end
  obs.obs_source_release(scs)
end

-- ============================ MUSIC settings (sliders + presets) ============================
-- key, label, type ("i" int / "f" float / "b" bool), min, max, step, divide-by when written to settings.json
local ALANLAR = {
  {"karisim",    "Mosh mix %  (100 = full mosh, lower = live picture shows through)", "i", 20, 100, 5, 100},
  {"patlama_sn", "Beat burst (seconds)",                                           "f", 0.05, 0.6, 0.01, 1},
  {"akis_sn",    "Flow after the burst (seconds)  · 4 = never stops",              "f", 0, 4, 0.05, 1},
  {"donus_sn",   "Fade back to clean (seconds)  · 0 = hard cut",                   "f", 0, 1.5, 0.05, 1},
  {"zoom",       "Zoom punch %",                                                   "i", 0, 30, 1, 100},
  {"zoom_sonum", "Zoom decay (higher = slower)",                                   "f", 0.5, 0.95, 0.01, 1},
  {"dongu",      "Big beat every N beats  · 0 = off",                              "i", 0, 16, 1, 1},
  {"hafif",      "Strength of the beats in between %",                             "i", 0, 100, 5, 100},
  {"vurgu",      "Big beat multiplier",                                            "f", 1, 3, 0.1, 1},
  {"esik",       "Strength threshold %  (weaker beats only zoom)",                 "i", 0, 90, 5, 100},
  {"tazele",     "Force clean every N beats  · 0 = off",                           "i", 0, 16, 1, 1},
  {"erime",      "Extra melt (drop frames while moshing, harsher look)",           "b"},
  {"bas_esik",   "Bass sensitivity (lower = catches more beats)",                  "f", 1.2, 2.5, 0.05, 1},
}
local TUR = {}
for _, a in ipairs(ALANLAR) do TUR[a[1]] = a[3] end

local SABLON_SIRA = {"Subtle", "Balanced", "Hard", "Dream", "Classic"}
local SABLON_ETIKET = {Subtle = "Subtle · light touch", Balanced = "Balanced · recommended", Hard = "Hard · strong but recovers",
                       Dream = "Dream · slow melts", Classic = "Classic · non-stop mosh"}
local SABLONLAR = {
  Subtle   = {karisim = 60,  patlama_sn = 0.14, akis_sn = 0.10, donus_sn = 0.35, zoom = 8,  zoom_sonum = 0.80, dongu = 8,  hafif = 50,  vurgu = 1.6, esik = 40, tazele = 0, erime = false, bas_esik = 1.60},
  Balanced = {karisim = 85,  patlama_sn = 0.20, akis_sn = 0.30, donus_sn = 0.40, zoom = 14, zoom_sonum = 0.82, dongu = 8,  hafif = 60,  vurgu = 1.7, esik = 35, tazele = 0, erime = false, bas_esik = 1.55},
  Hard     = {karisim = 100, patlama_sn = 0.26, akis_sn = 0.80, donus_sn = 0.25, zoom = 20, zoom_sonum = 0.80, dongu = 4,  hafif = 75,  vurgu = 1.8, esik = 20, tazele = 4, erime = true,  bas_esik = 1.50},
  Dream    = {karisim = 70,  patlama_sn = 0.30, akis_sn = 0.60, donus_sn = 1.00, zoom = 6,  zoom_sonum = 0.88, dongu = 16, hafif = 55,  vurgu = 2.0, esik = 50, tazele = 0, erime = false, bas_esik = 1.60},
  Classic  = {karisim = 100, patlama_sn = 0.22, akis_sn = 4.00, donus_sn = 0.00, zoom = 20, zoom_sonum = 0.78, dongu = 0,  hafif = 100, vurgu = 1.0, esik = 0,  tazele = 4, erime = true,  bas_esik = 1.55},
}

local function deger_al(s, k)
  local t = TUR[k]
  if t == "b" then return obs.obs_data_get_bool(s, k)
  elseif t == "i" then return obs.obs_data_get_int(s, k)
  else return obs.obs_data_get_double(s, k) end
end

local function deger_koy(s, k, v, varsayilan)
  local t = TUR[k]
  if t == "b" then
    if varsayilan then obs.obs_data_set_default_bool(s, k, v) else obs.obs_data_set_bool(s, k, v) end
  elseif t == "i" then
    if varsayilan then obs.obs_data_set_default_int(s, k, v) else obs.obs_data_set_int(s, k, v) end
  else
    if varsayilan then obs.obs_data_set_default_double(s, k, v) else obs.obs_data_set_double(s, k, v) end
  end
end

local function hangi_sablon(s)
  for _, ad in ipairs(SABLON_SIRA) do
    local ayni = true
    for k, v in pairs(SABLONLAR[ad]) do
      local d = deger_al(s, k)
      if type(v) == "boolean" then ayni = ayni and (d == v) else ayni = ayni and math.abs(d - v) < 0.001 end
    end
    if ayni then return ad end
  end
  return "custom"
end

local function sayi(x) return (string.format("%.4f", x):gsub(",", ".")) end        -- safe with comma-decimal locales
local function metin(x) return '"' .. tostring(x or ""):gsub('\\', '\\\\'):gsub('"', '\\"') .. '"' end

local function ayar_yaz(s)
  if s == nil then return end
  local parca = {}
  for _, a in ipairs(ALANLAR) do
    local k, t = a[1], a[3]
    local v
    if t == "b" then v = obs.obs_data_get_bool(s, k) and "true" or "false"
    elseif t == "i" then v = sayi(obs.obs_data_get_int(s, k) / a[7])
    else v = sayi(obs.obs_data_get_double(s, k) / a[7]) end
    table.insert(parca, '"' .. k .. '": ' .. v)
  end
  table.insert(parca, '"sablon": ' .. metin(hangi_sablon(s)))
  table.insert(parca, '"scene": ' .. metin(efekt_sahnesi()))
  table.insert(parca, '"kick_channel": ' .. metin(obs.obs_data_get_string(s, "kick_channel")))
  table.insert(parca, '"kick_chatroom": ' .. metin(obs.obs_data_get_string(s, "kick_chatroom")))
  table.insert(parca, '"reward_title": ' .. metin(obs.obs_data_get_string(s, "reward_title")))
  table.insert(parca, '"reward_seconds": ' .. sayi(obs.obs_data_get_int(s, "reward_seconds")))
  local f = io.open(klasor() .. "settings.json", "w")
  if f == nil then print("ERROR: could not write settings.json") return end
  f:write("{" .. table.concat(parca, ", ") .. "}\n")
  f:close()
end

-- ============================ status checklist ============================
local function durum_metni()
  local d = obs.obs_data_create_from_json_file(klasor() .. "status.json")
  local tamam = function(b) return b and "<span style='color:#4caf50'>✔</span>" or "<span style='color:#f44336'>✘</span>" end
  local satir = {}
  local motor = d ~= nil and (os.time() - obs.obs_data_get_double(d, "t")) < 5
  table.insert(satir, tamam(motor) .. " Effect engine running" .. (motor and "" or "  → press <b>Start effect engine</b>"))
  local vcam = obs.obs_frontend_virtualcam_active()
  table.insert(satir, tamam(vcam) .. " Virtual Camera running" .. (vcam and "" or "  → press <b>Start Virtual Camera</b>"))
  if motor then
    local bag = obs.obs_data_get_bool(d, "obs")
    local hata = obs.obs_data_get_string(d, "obs_error")
    table.insert(satir, tamam(bag) .. " Engine connected to OBS" .. (bag and "" or ("  → " .. (hata ~= "" and hata or "waiting") ..
      ((hata:find("off") and "  → press <b>Enable WebSocket server</b>, then restart OBS") or ""))))
    if bag then
      local dsk_var = obs.obs_data_has_user_value(d, "dsk") and obs.obs_data_get_bool(d, "dsk")
      table.insert(satir, tamam(dsk_var) .. " Downstream Keyer plugin" .. (dsk_var and "" or "  → press <b>Get Downstream Keyer</b>, install it, restart OBS"))
      local eksik = obs.obs_data_get_string(d, "missing_text")
      table.insert(satir, tamam(eksik == "") .. " Effect scene \"" .. efekt_sahnesi() .. "\" set up" .. (eksik == "" and "" or "  → press <b>Set up / repair</b>"))
    end
    local video = obs.obs_data_get_bool(d, "video")
    table.insert(satir, tamam(video) .. " Video reaching the engine" .. (video and "" or "  → Virtual Camera must be on (Output Type: Scene, your effect scene)"))
    local kick = obs.obs_data_get_string(d, "kick")
    if kick ~= "" then table.insert(satir, "Kick rewards: " .. kick) end
  end
  if d ~= nil then obs.obs_data_release(d) end
  return table.concat(satir, "<br>")
end

-- ============================ setup ============================
local function kur()
  local sahne_ad = efekt_sahnesi()
  local ovi = obs.obs_video_info(); obs.obs_get_video_info(ovi)
  local cw, ch = ovi.base_width or 1920, ovi.base_height or 1080
  local ana = obs.obs_get_source_by_name(sahne_ad)
  if ana == nil then print("ERROR: scene '" .. sahne_ad .. "' not found. Pick your effect scene in the list first.") return false end
  obs.obs_source_release(ana)

  -- processed video (media source)
  local m = obs.obs_data_create()
  obs.obs_data_set_bool(m, "is_local_file", false)
  obs.obs_data_set_string(m, "input", "tcp://127.0.0.1:47103")
  obs.obs_data_set_string(m, "input_format", "mpegts")
  obs.obs_data_set_bool(m, "hw_decode", false)
  obs.obs_data_set_int(m, "buffering_mb", 1)
  obs.obs_data_set_int(m, "reconnect_delay_sec", 1)
  obs.obs_data_set_bool(m, "close_when_inactive", false)
  obs.obs_data_set_bool(m, "restart_on_activate", false)
  obs.obs_data_set_bool(m, "clear_on_media_end", false)
  obs.obs_data_set_string(m, "ffmpeg_options", "fflags=nobuffer flags=low_delay")
  local med = kaynak_al("ffmpeg_source", KATMAN, m)
  obs.obs_data_release(m)
  -- scene the Downstream Keyer shows (fills the canvas)
  local item = ekle(KATMAN_SAHNE, med, 0, 0, false)
  obs.obs_sceneitem_set_bounds_type(item, obs.OBS_BOUNDS_STRETCH)
  local b = obs.vec2(); b.x = cw; b.y = ch
  obs.obs_sceneitem_set_bounds(item, b)
  -- a tiny copy outside the canvas of the effect scene keeps the media source active (never visible)
  local item2 = ekle(sahne_ad, med, cw + 100, 300, true)
  local sc = obs.vec2(); sc.x = 0.05; sc.y = 0.05; obs.obs_sceneitem_set_scale(item2, sc)
  obs.obs_source_release(med)

  -- triggers
  for i, t in ipairs(TETIKLER) do
    local ts = obs.obs_data_create()
    obs.obs_data_set_int(ts, "width", 2); obs.obs_data_set_int(ts, "height", 2); obs.obs_data_set_int(ts, "color", 0)
    local src = obs.obs_get_source_by_name(t[1])
    local yeni = src == nil
    if yeni then src = obs.obs_source_create("color_source", t[1], ts, nil) print("created: " .. t[1]) end
    obs.obs_data_release(ts)
    ekle(sahne_ad, src, cw + 60 + i * 10, 220, yeni and false or nil)
    obs.obs_source_release(src)
  end
  if not obs.obs_frontend_virtualcam_active() then obs.obs_frontend_start_virtualcam() end
  ayar_yaz(ayarlar)
  print("KAFLX MOSH: set up on scene '" .. sahne_ad .. "'")
  return true
end

local function websocket_ac()
  local ok = pcall(function()
    local cfg = obs.obs_frontend_get_user_config and obs.obs_frontend_get_user_config() or obs.obs_frontend_get_global_config()
    obs.config_set_bool(cfg, "OBSWebSocket", "ServerEnabled", true)
    obs.config_save(cfg)
  end)
  print(ok and "WebSocket server enabled in OBS settings. Restart OBS. (If it still shows as off: Tools > WebSocket Server Settings > Enable WebSocket server.)"
           or "Could not change the setting. Open Tools > WebSocket Server Settings and tick 'Enable WebSocket server'.")
end

-- ============================ OBS script API ============================
function script_description()
  return [[<b>KAFLX MOSH</b> ]] .. VERSION .. [[ · real-time datamosh &amp; glitch effects<br>
1) Pick your <b>effect scene</b> below and press <b>Set up / repair</b>.<br>
2) Virtual Camera settings (gear icon next to <i>Start Virtual Camera</i>): <b>Output Type = Scene</b>, choose the same effect scene.<br>
3) Bind effects in <b>Settings &gt; Hotkeys</b> (search "KAFLX") or use Stream Deck's <i>Source Visibility</i> action on the "MOSH ..." sources.<br>
While an effect is on, the Virtual Camera can't be used by other apps (Discord, Zoom...).]]
end

function script_defaults(s)
  for k, v in pairs(SABLONLAR.Balanced) do deger_koy(s, k, v, true) end
  obs.obs_data_set_default_string(s, "scene", "Scene")
  obs.obs_data_set_default_string(s, "reward_title", "Crash the stream")
  obs.obs_data_set_default_int(s, "reward_seconds", 12)
end

function script_update(s)
  ayarlar = s
  ayar_yaz(s)
end

local function hk_yukle(s, anahtar, id)
  local a = obs.obs_data_get_array(s, anahtar)
  if a ~= nil then obs.obs_hotkey_load(id, a); obs.obs_data_array_release(a) end   -- no default keys: the user picks them
end

function script_load(s)
  ayarlar = s
  ayar_yaz(s)
  motoru_baslat()
  for i, t in ipairs(TETIKLER) do
    local ad, tur = t[1], t[3]
    local anahtar = "hk_" .. ad:gsub(" ", "_"):lower()
    local cb
    if tur == "hold" then cb = function(basili) goster(ad, basili, false) end
    else cb = function(basili) if basili then goster(ad, nil, true) end end end
    hotkeys[i] = {anahtar, obs.obs_hotkey_register_frontend("kaflx_" .. anahtar, "KAFLX Mosh: " .. t[2], cb)}
    hk_yukle(s, anahtar, hotkeys[i][2])
  end
end

function script_save(s)
  for _, h in ipairs(hotkeys) do
    local a = obs.obs_hotkey_save(h[2]); obs.obs_data_set_array(s, h[1], a); obs.obs_data_array_release(a)
  end
end

function script_unload()
  motoru_durdur(false)             -- OBS is closing or the script was removed: stop the engine too
end

function script_properties()
  local p = obs.obs_properties_create()

  -- status
  local g0 = obs.obs_properties_create()
  obs.obs_properties_add_text(g0, "durum", durum_metni(), obs.OBS_TEXT_INFO)
  obs.obs_properties_add_button(g0, "yenile", "↻ Refresh status", function(props, prop)
    local d = obs.obs_properties_get(props, "durum")
    if d ~= nil then obs.obs_property_set_description(d, durum_metni()) end
    return true
  end)
  obs.obs_properties_add_button(g0, "baslat", "Start effect engine", function() motoru_baslat() return false end)
  obs.obs_properties_add_button(g0, "vcam", "Start Virtual Camera", function() obs.obs_frontend_start_virtualcam() return false end)
  obs.obs_properties_add_button(g0, "ws", "Enable WebSocket server", function() websocket_ac() return false end)
  obs.obs_properties_add_button(g0, "dsk", "Get Downstream Keyer (download page)", function() ac(DSK_URL) return false end)
  obs.obs_properties_add_button(g0, "log", "Open log file", function() ac(win(klasor()) .. "kaflx_mosh_log.txt") return false end)
  obs.obs_properties_add_group(p, "g_durum", "Status", obs.OBS_GROUP_NORMAL, g0)

  -- setup
  local g1 = obs.obs_properties_create()
  local liste = obs.obs_properties_add_list(g1, "scene", "Effect scene", obs.OBS_COMBO_TYPE_LIST, obs.OBS_COMBO_FORMAT_STRING)
  local sahneler = obs.obs_frontend_get_scene_names()
  if sahneler ~= nil then
    for _, ad in ipairs(sahneler) do
      if ad ~= KATMAN_SAHNE then obs.obs_property_list_add_string(liste, ad, ad) end
    end
  end
  obs.obs_properties_add_button(g1, "kur", "Set up / repair", function() kur() return true end)
  obs.obs_properties_add_group(p, "g_kurulum", "Setup", obs.OBS_GROUP_NORMAL, g1)

  -- try effects
  local g2 = obs.obs_properties_create()
  for _, t in ipairs(TETIKLER) do
    local ad = t[1]
    if t[3] ~= "hold" then
      local etiket = (ad == "MOSH CRASH") and "Fake stream crash / recover" or (t[2] .. " on / off")
      obs.obs_properties_add_button(g2, "dene_" .. ad, etiket, function() goster(ad, nil, true) return false end)
    end
  end
  obs.obs_properties_add_group(p, "g_dene", "Try effects (bind keys in Settings > Hotkeys)", obs.OBS_GROUP_NORMAL, g2)

  -- music
  local g3 = obs.obs_properties_create()
  for _, ad in ipairs(SABLON_SIRA) do
    obs.obs_properties_add_button(g3, "sablon_" .. ad, "Preset: " .. SABLON_ETIKET[ad], function(props, prop)
      for k, v in pairs(SABLONLAR[ad]) do deger_koy(ayarlar, k, v, false) end
      ayar_yaz(ayarlar)
      return true
    end)
  end
  for _, a in ipairs(ALANLAR) do
    if a[3] == "b" then obs.obs_properties_add_bool(g3, a[1], a[2])
    elseif a[3] == "i" then obs.obs_properties_add_int_slider(g3, a[1], a[2], a[4], a[5], a[6])
    else obs.obs_properties_add_float_slider(g3, a[1], a[2], a[4], a[5], a[6]) end
  end
  obs.obs_properties_add_group(p, "g_muzik", "Music mosh settings (changes apply live)", obs.OBS_GROUP_NORMAL, g3)

  -- kick
  local g4 = obs.obs_properties_create()
  obs.obs_properties_add_text(g4, "kick_channel", "Kick channel name (optional)", obs.OBS_TEXT_DEFAULT)
  obs.obs_properties_add_text(g4, "kick_chatroom", "Chatroom ID (only if the name lookup fails)", obs.OBS_TEXT_DEFAULT)
  obs.obs_properties_add_text(g4, "reward_title", "Reward title that crashes the stream", obs.OBS_TEXT_DEFAULT)
  obs.obs_properties_add_int_slider(g4, "reward_seconds", "Crash length for rewards (seconds)", 3, 60, 1)
  obs.obs_properties_add_group(p, "g_kick", "Kick channel-point reward (optional)", obs.OBS_GROUP_NORMAL, g4)
  return p
end
