"""QR TIME for Alexa: a private Smart Home skill (development stage, the
owner's Amazon account only) that shows the TV to Alexa as one device and
forwards what is asked to Home Assistant at home:

  "Alexa, play Inception on TV"        -> Alexa.RemoteVideoPlayer SearchAndPlay
  "Alexa, turn on / turn off the TV"   -> Alexa.PowerController
  "Alexa, pause / resume the TV"       -> Alexa.PlaybackController
  "Alexa, open YouTube on TV"          -> Alexa.Launcher (any app on the TV)
  "Alexa, volume up / mute the TV"     -> Alexa.StepSpeaker

MUSIC (optional, once Music Assistant runs in Home Assistant): each entry of
MUSIC_DEVICES ("Soundbar=soundbar,All speakers=casa") becomes one more Alexa
device; "Alexa, play Fairuz on Soundbar" posts {"acao": "musica",
"onde": "soundbar", "q": "Fairuz"} and Home Assistant plays it from YouTube
Music on the speakers it maps "soundbar" to.

Home Assistant (tools/qrtime/alexa/qrtime_alexa.yaml) wakes the TV
(Wake-on-LAN), opens QR TIME and asks it to play the title through the
settings page's fixed link (POST <link>/tocar). Nothing is stored here.

THE REST OF THE HOUSE (optional): with HA_TOKEN set and "alexa: smart_home:"
in Home Assistant, every light, switch, AC, fan, cover and scene Home Assistant
exposes joins this skill at discovery ("Alexa, turn off the kitchen light").

AWS Lambda, Python 3.12. Environment variables:
  HA_WEBHOOK_URL   https://<your-tailscale-funnel-name>/api/webhook/<webhook id>
  DEVICE_NAME      the name Alexa shows and you say ("TV" by default)
  HA_TOKEN         Home Assistant long-lived token (house devices; optional)
  HA_URL           Home Assistant address, by default the webhook's
Account linking uses Login with Amazon (see README.md): the token Alexa
sends is not used here; the webhook id is the shared secret.
"""
import json
import threading
import re
import os
import time
import urllib.error
import urllib.request
import uuid

ENDPOINT_ID = "qrtime-tv"


def _ha(payload):
    _passo("home assistant: send")
    url = os.environ.get("HA_WEBHOOK_URL", "")
    if not url.startswith("https://"):
        print("HA_WEBHOOK_URL missing or not https")
        return False
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), method="POST",
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=max(1.5, min(4.0, _resta() - 0.3))) as r:
            _passo("home assistant: %d" % r.status)
            return 200 <= r.status < 300
    except Exception as e:  # network or HA down: Alexa says the device is not responding
        print("home assistant: %s" % type(e).__name__)
        return False


# ---- the rest of the house: Home Assistant as the brain ----
# Home Assistant's own Alexa Smart Home endpoint (alexa: smart_home: in its
# configuration.yaml) turns every exposed light, switch, AC, fan, cover and
# scene into Alexa endpoints. This skill adds them to its own TV and speakers at
# discovery and forwards their directives as they are, so one skill runs the
# whole house. HA_TOKEN is a Home Assistant long-lived token; it only travels in
# the Authorization header and is never printed.
def _casa_url():
    base = os.environ.get("HA_URL", "")
    if not base:
        w = os.environ.get("HA_WEBHOOK_URL", "")
        i = w.find("/api/webhook/")
        base = w[:i] if i > 0 else ""
    base = base.rstrip("/")
    return base + "/api/alexa/smart_home" if base.startswith("https://") else ""


def _casa(event):
    """Home Assistant's answer to a Smart Home directive, None when not set up or down."""
    url, tok = _casa_url(), os.environ.get("HA_TOKEN", "")
    if not url or not tok:
        return None
    req = urllib.request.Request(url, data=json.dumps(event).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "Authorization": "Bearer " + tok})
    try:
        with urllib.request.urlopen(req, timeout=7) as r:
            return json.loads(r.read().decode())
    except Exception as e:
        print("home assistant devices: %s" % type(e).__name__)
        return None


def _nosso(ep):
    return ep == ENDPOINT_ID or ep.startswith(MUSICA)


def _juntar_casa(resp, event):
    """Discovery: this skill's endpoints plus Home Assistant's, never the same name twice."""
    casa = _casa(event)
    if not casa:
        return resp
    eps = resp["event"]["payload"]["endpoints"]
    nomes = {e.get("friendlyName", "").strip().lower() for e in eps}
    ids = {e.get("endpointId") for e in eps}
    novos = 0
    for e in (casa.get("event", {}).get("payload", {}).get("endpoints") or []):
        n = e.get("friendlyName", "").strip().lower()
        if not e.get("endpointId") or e["endpointId"] in ids or _nosso(e["endpointId"]) or n in nomes:
            continue
        if len(eps) >= 300:   # Alexa's limit per skill
            break
        eps.append(e)
        nomes.add(n)
        ids.add(e["endpointId"])
        novos += 1
    print("discovery: %d from Home Assistant" % novos)
    return resp


# Alexa gives up after 8 s, so one budget covers Claude and Home Assistant:
# each call gets what is left, and Claude is skipped when too little is left.
_T0 = [time.monotonic()]


def _resta():
    return 7.2 - (time.monotonic() - _T0[0])


def _hdr(namespace, name, correlation=None):
    h = {"namespace": namespace, "name": name, "payloadVersion": "3", "messageId": str(uuid.uuid4())}
    if correlation:
        h["correlationToken"] = correlation
    return h


def _now():
    return time.strftime("%Y-%m-%dT%H:%M:%S.00Z", time.gmtime())


def _ok(directive, props=None):
    return {
        "event": {
            "header": _hdr("Alexa", "Response", directive["header"].get("correlationToken")),
            "endpoint": {"endpointId": directive.get("endpoint", {}).get("endpointId", ENDPOINT_ID)},
            "payload": {},
        },
        "context": {"properties": props or []},
    }


def _erro(directive, tipo="ENDPOINT_UNREACHABLE", msg="Home Assistant did not answer"):
    return {
        "event": {
            "header": _hdr("Alexa", "ErrorResponse", directive["header"].get("correlationToken")),
            "endpoint": {"endpointId": directive.get("endpoint", {}).get("endpointId", ENDPOINT_ID)},
            "payload": {"type": tipo, "message": msg},
        }
    }


MUSICA = "qrtime-musica-"


def _musicas():
    """[(alexa name, key)] from MUSIC_DEVICES="Soundbar=soundbar,All speakers=casa"."""
    r = []
    for par in os.environ.get("MUSIC_DEVICES", "").split(","):
        nome, _, chave = par.partition("=")
        nome, chave = nome.strip(), "".join(c for c in chave.strip().lower() if c.isalnum())
        if nome and chave:
            r.append((nome, chave))
    return r


def _discovery(directive):
    nome = os.environ.get("DEVICE_NAME", "TV")
    cap = lambda iface, **kw: dict({"type": "AlexaInterface", "interface": iface, "version": "3"}, **kw)
    musica = [{
        "endpointId": MUSICA + chave,
        "manufacturerName": "QR TIME",
        "friendlyName": n,
        "description": "Music from YouTube Music through Home Assistant",
        "displayCategories": ["SPEAKER"],
        "capabilities": [
            cap("Alexa"),
            cap("Alexa.PowerController", properties={"supported": [{"name": "powerState"}], "retrievable": False}),
            cap("Alexa.RemoteVideoPlayer", configuration={"operations": ["SearchAndPlay"]}),
            cap("Alexa.PlaybackController", supportedOperations=["Play", "Pause", "Stop", "Next", "Previous"]),
            cap("Alexa.StepSpeaker"),
            cap("Alexa.EndpointHealth", properties={"supported": [{"name": "connectivity"}], "retrievable": False}),
        ],
    } for n, chave in _musicas()]
    return {
        "event": {
            "header": _hdr("Alexa.Discovery", "Discover.Response"),
            "payload": {"endpoints": musica + [{
                "endpointId": ENDPOINT_ID,
                "manufacturerName": "QR TIME",
                "friendlyName": nome,
                "description": "QR TIME on the LG TV",
                "displayCategories": ["TV"],
                "capabilities": [
                    cap("Alexa"),
                    cap("Alexa.PowerController", properties={"supported": [{"name": "powerState"}], "retrievable": False}),
                    cap("Alexa.RemoteVideoPlayer", configuration={"operations": ["SearchAndPlay"]}),
                    cap("Alexa.PlaybackController", supportedOperations=["Play", "Pause", "Stop", "StartOver", "Next", "Rewind", "FastForward"]),
                    cap("Alexa.SeekController"),
                    cap("Alexa.ChannelController"),
                    cap("Alexa.Launcher"),
                    cap("Alexa.StepSpeaker"),
                    cap("Alexa.EndpointHealth", properties={"supported": [{"name": "connectivity"}], "retrievable": False}),
                ],
            }]},
        }
    }


def _titulo(payload):
    """The title Alexa understood: the Video entity first, then any other."""
    ents = payload.get("entities") or []
    for tipo in ("Video", "Franchise", "Episode", "Season"):
        for e in ents:
            if e.get("type") == tipo and e.get("value"):
                return e["value"], tipo
    for e in ents:
        if e.get("value"):
            return e["value"], e.get("type", "")
    return "", ""


def _musica(d, ns, name, onde):
    """A music device: everything goes to Home Assistant with where to play."""
    pl = d.get("payload") or {}
    msg = None
    if ns == "Alexa.RemoteVideoPlayer":
        q, tipo = _titulo(pl)
        if not q:
            return _erro(d, "INVALID_VALUE", "No title")
        msg = {"acao": "musica", "onde": onde, "q": q}
    elif ns == "Alexa.PlaybackController":
        k = {"Play": "play", "Pause": "pause", "Stop": "stop", "Next": "next", "Previous": "previous"}.get(name)
        msg = k and {"acao": "musica_tecla", "onde": onde, "k": k}
    elif ns == "Alexa.StepSpeaker" and name == "AdjustVolume":
        msg = {"acao": "musica_volume", "onde": onde, "passos": int(pl.get("volumeSteps") or 0)}
    elif ns == "Alexa.StepSpeaker" and name == "SetMute":
        msg = {"acao": "musica_tecla", "onde": onde, "k": "pause" if pl.get("mute") else "play"}
    elif ns == "Alexa.PowerController":
        msg = {"acao": "musica_tecla", "onde": onde, "k": "play" if name == "TurnOn" else "stop"}
    elif ns == "Alexa" and name == "ReportState":
        r = _ok(d)
        r["event"]["header"]["name"] = "StateReport"
        return r
    if not msg:
        return _erro(d, "INVALID_DIRECTIVE", "Not supported")
    if not _ha(msg):
        return _erro(d)
    if ns == "Alexa.PowerController":
        return _ok(d, [{"namespace": "Alexa.PowerController", "name": "powerState", "value": "ON" if name == "TurnOn" else "OFF",
                        "timeOfSample": _now(), "uncertaintyInMilliseconds": 500}])
    return _ok(d)


# ---- the custom "YouTube Music" voice skill (same Lambda, second skill) ----
# "Alexa, ask YouTube Music to play Fairuz on the soundbar": a custom skill
# (interaction model: skill_music_model.json) whose intents name the speaker;
# the song goes to Home Assistant like the smart-home music devices do.
ONDE_POR_INTENT = {
    "TocarIntent": "soundbar",
    "TocarSoundbarIntent": "soundbar",
    "TocarGoogleIntent": "google",
    "TocarTodasIntent": "casa",
}
TECLA_POR_INTENT = {
    "AMAZON.PauseIntent": "pause", "AMAZON.StopIntent": "stop", "AMAZON.CancelIntent": "stop",
    "AMAZON.ResumeIntent": "play", "AMAZON.NextIntent": "next", "AMAZON.PreviousIntent": "previous",
}
FALA_ONDE = {"soundbar": "the soundbar", "kitchen": "the kitchen", "bedroom": "the bedroom", "google": "the Google speakers", "casa": "all speakers"}


# ---- understanding free speech with Claude (optional) ----
# With ANTHROPIC_API_KEY set on the Lambda (plain HTTPS to the Messages API: no
# SDK, which took longer to load than Alexa waits), whatever was said after "play" is read by Claude: what to
# search on YouTube Music, which speakers, radio or not, a volume. Without the
# key (or if Claude is slow or fails) the words go to Music Assistant as said.
MODELO = os.environ.get("CLAUDE_MODEL", "claude-haiku-5-5")  # fast: Alexa waits 8 s
ESQUEMA = {
    "type": "object",
    "properties": {
        "midia": {"type": "string", "enum": ["music", "video"], "description": "video only for a film or a TV series/show to watch; music otherwise or when unsure."},
        "busca": {"type": "string", "description": "What to search on YouTube Music: artist, song, album, playlist or a mood turned into a concrete search."},
        "tipo": {"type": "string", "enum": ["track", "artist", "album", "playlist", "any"]},
        "onde": {"type": "string", "description": "Where: the room or speaker name the person said (e.g. bedroom, kitchen, soundbar), 'all' for every speaker, '' when none was said."},
        "radio": {"type": "boolean", "description": "Keep playing similar music after it."},
        "volume": {"type": "integer", "description": "0-100 when a loudness was asked for, else -1."},
        "resposta": {"type": "string", "description": "A short spoken confirmation in the request's language (Gulf Arabic when the request is Arabic)."},
    },
    "required": ["midia", "busca", "tipo", "onde", "radio", "volume", "resposta"],
    "additionalProperties": False,
}
SISTEMA = (
    "You turn a music request spoken to Alexa into a YouTube Music search for Music Assistant. "
    "For 'onde' copy the room or speaker the person named, in English, lower case (\"in the bedroom\" -> bedroom, "
    "\"المطبخ\" -> kitchen, \"on the soundbar\" -> soundbar); 'all' for everywhere / whole house / all speakers / party; "
    "'' when no place was said. Home Assistant matches it to the speakers' current rooms and names. "
    "Turn moods and descriptions into a concrete search (\"something calm to sleep\" -> a calm sleep playlist; "
    "\"the song from Titanic\" -> My Heart Will Go On Celine Dion). Arabic artists keep their usual Latin spelling. "
    "midia: 'video' when the words name a film or a TV series/show to watch (MobLand, Friends, Inception, "
    "Bab Al-Hara) and no speaker or room was said, or when the TV was named; then busca is just the title. "
    "Songs, artists, albums, moods and anything that could be either (Titanic) are 'music'. "
    "radio is true only when a radio, a mix or 'similar music' / 'more like it' was asked for (it makes the start slow). volume: 'quiet/low' about 20, 'loud' about 70, else -1."
)


def _claude(system, user, max_tokens, schema=None, timeout=3.0):
    """Claude's text answer (Messages API over plain HTTPS: no SDK to load), None on any failure."""
    chave = os.environ.get("ANTHROPIC_API_KEY", "")
    if not chave or timeout < 0.8:
        return None
    oc = {"effort": "low"}
    if schema:
        oc["format"] = {"type": "json_schema", "schema": schema}
    corpo = {"model": MODELO, "max_tokens": max_tokens, "output_config": oc, "system": system,
             "messages": [{"role": "user", "content": user}]}
    req = urllib.request.Request("https://api.anthropic.com/v1/messages", data=json.dumps(corpo).encode(), method="POST",
                                 headers={"x-api-key": chave, "anthropic-version": "2023-06-01",
                                          "content-type": "application/json"})
    _passo("claude: ask")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            d = json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        print("claude: status %s" % e.code)
        return None
    except Exception as e:
        print("claude: %s" % type(e).__name__)
        return None
    _passo("claude: answered")
    if d.get("stop_reason") == "refusal":
        print("claude: refusal")
        return None
    return next((b.get("text", "") for b in d.get("content") or [] if b.get("type") == "text"), "") or None


def _entender(frase, onde_padrao):
    """Claude's reading of `frase`, or None (no key, slow, refused, unreadable)."""
    if _resta() < 4.0:
        return None
    texto = _claude(SISTEMA, "Default speakers: %s.\nRequest: %s" % (onde_padrao, frase), 1000, ESQUEMA,
                    timeout=min(3.5, _resta() - 2.5))
    try:
        d = json.loads(texto) if texto else None
    except ValueError:
        print("claude: unreadable answer")
        return None
    return d if d and d.get("busca") else None


TITULO_ESQUEMA = {
    "type": "object",
    "properties": {
        "titulo": {"type": "string", "description": "The title as listed on IMDb (its usual English / Latin name)."},
        "arabe": {"type": "string", "description": "The Arabic title when the work is Arabic, else ''."},
        "tipo": {"type": "string", "enum": ["filme", "serie", ""]},
    },
    "required": ["titulo", "arabe", "tipo"],
    "additionalProperties": False,
}


def _titulo_ia(frase):
    """The film / series Alexa heard, as IMDb lists it (Arabic names spelled any way in English). None without Claude."""
    if _resta() < 4.0:
        return None
    texto = _claude("Someone asked a TV to play a film or series by voice; speech recognition wrote what they said. "
                    "Give the title as IMDb lists it, its Arabic title if it is an Arabic work, and whether it is a film or a series "
                    "(empty when unsure). If you do not recognise it, return the words as they are.",
                    frase, 500, TITULO_ESQUEMA, timeout=min(3.0, _resta() - 2.5))
    try:
        return json.loads(texto) if texto else None
    except ValueError:
        return None


# ---- questions about the house: "Alexa, ask QR how long is the washer" ----
# Alexa's smart home API has no place for a washer's time left or an oven's
# state, so the custom skill answers any question with Home Assistant's live
# states (GET /api/states, HA_TOKEN) read by Claude. Only names, states and a
# few attributes leave Home Assistant; no tokens, no camera pictures.
MODO_POR_INTENT = {"ListaIntent": "lista", "UltimoIntent": "ultimo", "AleatorioIntent": "aleatorio", "TrailerIntent": "trailer"}
PERGUNTA_POR_INTENT = {
    "PerguntaQuantoIntent": "how much / how long / how many",
    "PerguntaEstadoIntent": "is / are",
    "PerguntaOQueIntent": "what / which / where / who",
    "PerguntaGeralIntent": "",
}
SEM_DOMINIO = ("update", "tts", "stt", "conversation", "zone", "sun", "event", "image", "wake_word",
               "assist_satellite", "ai_task", "notify", "persistent_notification", "automation", "script", "tag")
ATRIBUTOS = ("unit_of_measurement", "current_temperature", "temperature", "hvac_action", "fan_mode",
             "preset_mode", "media_title", "media_artist", "source", "brightness", "device_class", "current_position")


def _estados_casa():
    """Home Assistant's states as short lines ("Kitchen AC (climate): cool; current_temperature=24"), '' when unreachable."""
    url, tok = _casa_url(), os.environ.get("HA_TOKEN", "")
    if not url or not tok:
        return ""
    req = urllib.request.Request(url.replace("/api/alexa/smart_home", "/api/states"),
                                 headers={"Authorization": "Bearer " + tok})
    try:
        with urllib.request.urlopen(req, timeout=max(1.5, min(3.0, _resta() - 3.0))) as r:
            estados = json.loads(r.read().decode())
    except Exception as e:
        print("home assistant states: %s" % type(e).__name__)
        return ""
    linhas = []
    for e in estados:
        eid, st, at = e.get("entity_id", ""), e.get("state", ""), e.get("attributes") or {}
        dom = eid.split(".", 1)[0]
        if dom in SEM_DOMINIO or st in ("unavailable", "unknown", ""):
            continue
        extra = "; ".join("%s=%s" % (k, at[k]) for k in ATRIBUTOS if at.get(k) not in (None, ""))
        linhas.append("%s (%s): %s%s" % (at.get("friendly_name") or eid, dom, st, "; " + extra if extra else ""))
    return "\n".join(linhas)[:60000]


def _pergunta(prefixo, q, ar):
    """Claude's short spoken answer about the house, None when it cannot answer."""
    casa = _estados_casa()
    if not casa or _resta() < 2.0:
        return None
    texto = _claude("You answer a spoken question about a home from its Home Assistant states. Answer in one or two short "
                    "sentences meant to be spoken by Alexa, " + ("in Gulf Arabic" if ar else "in English") + ", with no lists, "
                    "markdown or entity ids. Times left: say them in minutes or hours. If the states do not say, say so briefly. "
                    "The time now (UTC) is " + time.strftime("%H:%M", time.gmtime()) + ".",
                    "Home states:\n" + casa + "\n\nQuestion (speech recognition; it began with '" + prefixo + "'): " + q,
                    300, timeout=_resta() - 0.5)
    return texto.strip() if texto else None


def _fala(texto, fim=True):
    return {"version": "1.0", "response": {
        "outputSpeech": {"type": "PlainText", "text": texto}, "shouldEndSession": fim}}


FALAS = {
    "o_que": ("What should I play?", "شو أشغّل لك؟"),
    "sem_ha": ("Home Assistant did not answer.", "ما ردّ هوم أسيستنت."),
    "ok": ("OK.", "تمام."),
    "sono": ("The TV will sleep in %d minutes.", "التلفزيون بينام بعد %d دقيقة."),
    "sono_off": ("Sleep timer off.", "طفيت مؤقت النوم."),
    "na_lista": ("Added %s to your list.", "أضفت %s لقائمتك."),
    "boa_noite": ("Good night.", "تصبح على خير."),
    "casa_nao": ("I couldn't read the house right now.", "ما قدرت أقرا حالة البيت الحين."),
    "tocando": ("Playing %s.", "أشغّل %s."),
    "ajuda": ("Say, play a song or an artist, in a room, or everywhere.", "قل: شغّل أغنية أو فنان، في غرفة، أو في كل البيت."),
    "nao": ("Sorry, I can't do that yet.", "آسف، ما أقدر أسوي هذا للحين."),
    "qual_lingua": ("Which language?", "أي لغة؟"),
    "elenco": ("Here is the cast, on the TV.", "هذولا الممثلين على الشاشة."),
    "buscando": ("Searching %s on the TV.", "أبحث عن %s في التلفزيون."),
    "fim": ("OK, the TV turns off after this one.", "تمام، التلفزيون بيطفي بعد هذي."),
}


# Subtitles / audio by voice (QR TIME idea 17): the LINGUA slot's id is the ISO code the TV matches
# ("ar" also takes "ara" and "ar-SA" there). A spoken value Alexa did not resolve still gets a try here.
LINGUAS = {"ar": ("arabic", "عربي", "العربي", "عربية", "العربية"), "en": ("english", "انجليزي", "الانجليزي", "إنجليزي", "الإنجليزية"),
           "fr": ("french", "فرنسي", "الفرنسي"), "es": ("spanish", "اسباني", "إسباني"), "de": ("german", "ألماني", "الماني"),
           "it": ("italian", "ايطالي", "إيطالي"), "pt": ("portuguese", "برتغالي"), "tr": ("turkish", "تركي"),
           "hi": ("hindi", "هندي"), "ja": ("japanese", "ياباني"), "ko": ("korean", "كوري"), "zh": ("chinese", "mandarin", "صيني"),
           "ru": ("russian", "روسي"), "fa": ("persian", "farsi", "فارسي"), "ur": ("urdu", "اردو", "أوردو")}


def _lingua(slot):
    """The ISO code of a LINGUA slot, or ''."""
    slot = slot or {}
    for a in ((slot.get("resolutions") or {}).get("resolutionsPerAuthority") or []):
        if (a.get("status") or {}).get("code") == "ER_SUCCESS_MATCH" and a.get("values"):
            return a["values"][0]["value"].get("id") or ""
    v = (slot.get("value") or "").strip().lower()
    v = v[2:] if v.startswith("ال") and v[2:] else v
    for c, nomes in LINGUAS.items():
        if v in nomes or ("ال" + v) in nomes:
            return c
    return ""


# "Alexa, play MobLand on TV from QR Music": Alexa+ keeps titles it knows from
# its own catalog and only turns the TV on, so the custom skill also takes
# "... on TV" and sends the title to QR TIME itself.
TV_FIM = re.compile(r"\s+(?:on|in)\s+(?:the\s+)?(?:tv|television|qr\s*time)\s*$|\s+(?:على|في|ع)\s*(?:ال)?(?:تلفزيون|تلفاز|شاشة|تي\s*في)\s*$", re.I)


VELOCIDADE = [
    (re.compile(r"\b(?:normal|regular)\s+speed\b|\bspeed\s+(?:1|one)(?![.\d])(?!\s+and)|السرعة\s+(?:العادية|الطبيعية)", re.I), 100),
    (re.compile(r"\b(?:much\s+faster|double\s+speed|speed\s+(?:2|two))\b|ضعف\s+السرعة", re.I), 200),
    (re.compile(r"\bspeed\s+(?:1\.5|one\s+and\s+a\s+half)\b", re.I), 150),
    (re.compile(r"\b(?:faster|speed\s+up)\b|أسرع|اسرع", re.I), 125),
    (re.compile(r"\b(?:slower|slow\s+down)\b|أبطأ|ابطأ|أبطئ", re.I), 75),
]


def _velocidade(q):
    """The speed % `q` asks for ("faster", "normal speed", "أسرع"), else 0."""
    for rx, v in VELOCIDADE:
        if rx.search(q or ""):
            return v
    return 0


def _tv(q):
    """The title when `q` asks for the TV, else ''."""
    m = TV_FIM.search(q or "")
    return q[:m.start()].strip() if m else ""


def _tocar_tv(q, ja_entendido=False):
    msg = {"acao": "tocar", "q": q, "tipo": ""}
    if ja_entendido:
        return msg
    ia = _titulo_ia(q)
    if ia and ia.get("titulo"):
        msg["q"], msg["q2"] = ia["titulo"], ia.get("arabe") or (q if ia["titulo"].lower() != q.lower() else "")
        msg["tipo"] = ia.get("tipo") or ""
    return msg


def _skill(event):
    req = event.get("request", {})
    tipo = req.get("type")
    ar = (req.get("locale") or "").startswith("ar")
    t = lambda k: FALAS[k][1 if ar else 0]
    print("skill %s %s" % (tipo, (req.get("intent") or {}).get("name", "")))
    if tipo == "LaunchRequest":
        return _fala(t("o_que"), fim=False)
    if tipo != "IntentRequest":
        return _fala("", fim=True)
    intent = req.get("intent") or {}
    nome = intent.get("name", "")
    if nome in ONDE_POR_INTENT:
        q = ((intent.get("slots") or {}).get("q") or {}).get("value") or ""
        if not q:
            return _fala(t("o_que"), fim=False)
        titulo = _tv(q)
        if titulo:
            msg = _tocar_tv(titulo)
            if not _ha(msg):
                return _fala(t("sem_ha"))
            return _fala(t("tocando") % msg["q"])
        vel = _velocidade(q)
        if vel and len(q.split()) <= 5:
            if not _ha({"acao": "tecla", "k": "r:%d" % vel}):
                return _fala(t("sem_ha"))
            return _fala(t("ok"))
        onde = ONDE_POR_INTENT[nome]
        d = _entender(q, onde)
        lugar = ((d or {}).get("onde") or "").strip().lower()
        if d and d.get("midia") == "video" and lugar in ("", "tv", "television", "qr time"):
            msg = _tocar_tv((d.get("busca") or q).strip(), ja_entendido=True)
            if not _ha(msg):
                return _fala(t("sem_ha"))
            return _fala(t("tocando") % msg["q"])
        if d:
            lugar = (d.get("onde") or "").strip().lower()
            d["onde"] = "casa" if lugar in ("all", "everywhere") else (lugar or onde)
            msg = {"acao": "musica", "onde": d["onde"], "q": d["busca"], "radio": d["radio"]}
            if d["tipo"] != "any":
                msg["tipo"] = d["tipo"]
            if 0 <= d["volume"] <= 100:
                msg["volume"] = d["volume"]
            fala = d.get("resposta") or t("tocando") % d["busca"]
        else:
            msg = {"acao": "musica", "onde": onde, "q": q}
            fala = t("tocando") % q
        if not _ha(msg):
            return _fala(t("sem_ha"))
        return _fala(fala)
    # Claude about films and series: spoiler-free plot, is it worth it, surprise me.
    if nome in ("SobreIntent", "ValeIntent"):
        q = ((intent.get("slots") or {}).get("q") or {}).get("value") or ""
        if not q:
            return _fala(t("o_que"), fim=False)
        pedido = ("In two or three short spoken sentences, without any spoiler, say what this film or series is about"
                  if nome == "SobreIntent" else
                  "In two short spoken sentences, say whether this film or series is worth watching: its general reputation "
                  "(critics and audiences, IMDb-style rating if you know it), who would enjoy it, and its length or number of seasons")
        texto = _claude(pedido + (", in Gulf Arabic." if ar else ", in English.") + " No lists or markdown. If you do not know the title, say so briefly.",
                        q, 300, timeout=_resta() - 0.5)
        return _fala(texto.strip() if texto else t("nao"))
    if nome in ("SurpresaIntent", "SurpresaGeneroIntent"):
        genero = ((intent.get("slots") or {}).get("q") or {}).get("value") or ""
        texto = _claude("Pick ONE well-liked film (or a short series) to watch tonight" + (" of this kind: " + genero if genero else "") +
                        ". Prefer acclaimed, widely available titles and vary your picks. Answer with the title as IMDb lists it.",
                        "Surprise me." + (" Something " + genero + "." if genero else ""), 200, TITULO_ESQUEMA, timeout=min(3.5, _resta() - 2.5))
        try:
            ia = json.loads(texto) if texto else None
        except ValueError:
            ia = None
        if not ia or not ia.get("titulo"):
            return _fala(t("nao"))
        msg = {"acao": "tocar", "q": ia["titulo"], "tipo": ia.get("tipo") or "", "q2": ia.get("arabe") or ""}
        if not _ha(msg):
            return _fala(t("sem_ha"))
        return _fala(t("tocando") % ia["titulo"])
    if nome == "BuscaIntent":  # idea 55: actor / genre / words on the TV's search screen
        q = ((intent.get("slots") or {}).get("q") or {}).get("value") or ""
        if not q:
            return _fala(t("o_que"), fim=False)
        return _fala(t("buscando") % q if _ha({"acao": "tocar", "q": q, "tipo": "", "modo": "busca"}) else t("sem_ha"))
    if nome == "CurtoIntent":  # idea 56: something short (episodes under 25 minutes)
        texto = _claude("Pick ONE well-liked series whose episodes run under 25 minutes (sitcom, short comedy or animation) "
                        "to watch now. Vary your picks. Answer with the title as IMDb lists it.",
                        "Something short.", 200, TITULO_ESQUEMA, timeout=min(3.5, _resta() - 2.5))
        try:
            ia = json.loads(texto) if texto else None
        except ValueError:
            ia = None
        if not ia or not ia.get("titulo"):
            return _fala(t("nao"))
        msg = {"acao": "tocar", "q": ia["titulo"], "tipo": "serie", "q2": ia.get("arabe") or ""}
        if not _ha(msg):
            return _fala(t("sem_ha"))
        return _fala(t("tocando") % ia["titulo"])
    if nome == "CanalIntent":
        q = ((intent.get("slots") or {}).get("q") or {}).get("value") or ""
        if not q:
            return _fala(t("o_que"), fim=False)
        return _fala(t("tocando") % q if _ha({"acao": "canal", "q": q}) else t("sem_ha"))
    # A title with a twist: to my Trakt list, its latest or a random episode.
    if nome in MODO_POR_INTENT:
        q = ((intent.get("slots") or {}).get("q") or {}).get("value") or ""
        if not q:
            return _fala(t("o_que"), fim=False)
        msg = _tocar_tv(q)
        msg["modo"] = MODO_POR_INTENT[nome]
        if nome not in ("ListaIntent", "TrailerIntent"):
            msg["tipo"] = "serie"
        if not _ha(msg):
            return _fala(t("sem_ha"))
        return _fala(t("na_lista") % msg["q"] if nome == "ListaIntent" else t("tocando") % msg["q"])
    # Phase 1 voice commands for QR TIME (fixed phrases; a routine can drop "ask QR").
    if nome == "IntroIntent":
        return _fala(t("ok") if _ha({"acao": "tecla", "k": "in"}) else t("sem_ha"))
    if nome == "FateiIntent":  # H16 "what did I miss?": back 30 seconds (the TV shows "- 30 s")
        return _fala(t("ok") if _ha({"acao": "tecla", "k": "s:-30"}) else t("sem_ha"))
    if nome == "ElencoIntent":  # 29 / H7: the scene pauses and the cast shows on the TV
        return _fala(t("elenco") if _ha({"acao": "tecla", "k": "el"}) else t("sem_ha"))
    if nome == "FimIntent":  # H15: the screen goes off at this episode's credits
        return _fala(t("fim") if _ha({"acao": "tecla", "k": "fe"}) else t("sem_ha"))
    if nome in ("LegendaIntent", "LegendaOffIntent", "AudioIntent", "AudioTrocarIntent"):
        if nome == "LegendaOffIntent":
            k = "l:off"
        elif nome == "AudioTrocarIntent":
            k = "a:nx"
        else:
            c = _lingua((intent.get("slots") or {}).get("lingua"))
            if not c:
                return _fala(t("qual_lingua"), fim=False)
            k = ("l:" if nome == "LegendaIntent" else "a:") + c
        return _fala(t("ok") if _ha({"acao": "tecla", "k": k}) else t("sem_ha"))
    if nome in ("SonoIntent", "SonoOffIntent"):
        try:
            m = 0 if nome == "SonoOffIntent" else int(((intent.get("slots") or {}).get("minutos") or {}).get("value") or 30)
        except ValueError:
            m = 30
        if m > 0:  # the TV's timer steps (ajustes_sono_definir): say the one it will use
            m = min((15, 30, 60, 90, 120), key=lambda v: abs(v - m))
        if not _ha({"acao": "tecla", "k": "z:%d" % m}):
            return _fala(t("sem_ha"))
        return _fala(t("sono_off") if not m else t("sono") % m)
    if nome == "BoaNoiteIntent":
        # Good night: music stops everywhere and the TV goes off.
        a = _ha({"acao": "musica_tecla", "onde": "casa", "k": "stop"})
        b = _ha({"acao": "desligar"})
        return _fala(t("boa_noite") if a or b else t("sem_ha"))
    if nome in PERGUNTA_POR_INTENT:
        q = ((intent.get("slots") or {}).get("q") or {}).get("value") or ""
        if not q:
            return _fala(t("o_que"), fim=False)
        return _fala(_pergunta(PERGUNTA_POR_INTENT[nome], q, ar) or t("casa_nao"))
    if nome in TECLA_POR_INTENT:
        _ha({"acao": "musica_tecla", "onde": "casa", "k": TECLA_POR_INTENT[nome]})
        return _fala(t("ok"))
    if nome == "AMAZON.HelpIntent":
        return _fala(t("ajuda"), fim=False)
    return _fala(t("nao"))


VERSAO = "2026-12-13a"


def _passo(t):
    """One timed log line per step (never a payload): shows where the time goes."""
    print("[%.2fs] %s" % (time.monotonic() - _T0[0], t), flush=True)


def lambda_handler(event, context):
    _T0[0] = time.monotonic()
    _passo("qrtime-alexa " + VERSAO)
    # A watchdog: Alexa must hear back before 8 s even if a call hangs where no
    # timeout reaches (a DNS lookup, an import). The work runs in a thread;
    # past 7.5 s Alexa gets a polite answer and the log says what was slow.
    saida = {}
    fio = threading.Thread(target=lambda: saida.setdefault("r", _tratar(event, context)), daemon=True)
    fio.start()
    fio.join(7.5)
    if "r" in saida:
        _passo("done")
        return saida["r"]
    _passo("watchdog: still waiting at 7.5 s")
    if "request" in event and "directive" not in event:
        ar = ((event.get("request") or {}).get("locale") or "").startswith("ar")
        return _fala(FALAS["sem_ha"][1 if ar else 0])
    return _erro(event.get("directive", {}))


def _tratar(event, context):
    if "request" in event and "directive" not in event:
        return _skill(event)
    d = event.get("directive", {})
    ns, name = d.get("header", {}).get("namespace"), d.get("header", {}).get("name")
    print("directive %s.%s" % (ns, name))  # never the payload: it may carry tokens
    if ns == "Alexa.Discovery":
        return _juntar_casa(_discovery(d), event)
    if ns == "Alexa.Authorization" and name == "AcceptGrant":
        return {"event": {"header": _hdr("Alexa.Authorization", "AcceptGrant.Response"), "payload": {}}}
    ep = d.get("endpoint", {}).get("endpointId", "")
    if ep and not _nosso(ep):   # a Home Assistant device: it answers for itself
        return _casa(event) or _erro(d)
    if ep.startswith(MUSICA):
        return _musica(d, ns, name, ep[len(MUSICA):])
    if ns == "Alexa.PowerController":
        on = name == "TurnOn"
        if not _ha({"acao": "ligar" if on else "desligar"}):
            return _erro(d)
        return _ok(d, [{"namespace": "Alexa.PowerController", "name": "powerState", "value": "ON" if on else "OFF",
                        "timeOfSample": _now(), "uncertaintyInMilliseconds": 500}])
    if ns == "Alexa.RemoteVideoPlayer":
        q, tipo = _titulo(d.get("payload", {}))
        if not q:
            return _erro(d, "INVALID_VALUE", "No title")
        msg = {"acao": "tocar", "q": q, "tipo": "serie" if tipo in ("Episode", "Season") else ""}
        ia = _titulo_ia(q)
        if ia and ia.get("titulo"):
            msg["q"], msg["q2"] = ia["titulo"], ia.get("arabe") or (q if ia["titulo"].lower() != q.lower() else "")
            if not msg["tipo"] and ia.get("tipo"):
                msg["tipo"] = ia["tipo"]
        if not _ha(msg):
            return _erro(d)
        return _ok(d)
    if ns == "Alexa.ChannelController" and name in ("ChangeChannel", "SkipChannels"):
        # "Alexa, change channel to MBC on TV" / "channel 5": QR TIME's live channels.
        pl = d.get("payload") or {}
        if name == "SkipChannels":
            n = int(pl.get("channelCount") or 0)
            ok = n and _ha({"acao": "tecla", "k": "up" if n < 0 else "down"})
        else:
            ch, meta = pl.get("channel") or {}, pl.get("channelMetadata") or {}
            q = (meta.get("name") or ch.get("callSign") or ch.get("affiliateCallSign") or str(ch.get("number") or "")).strip()
            ok = q and _ha({"acao": "canal", "q": q})
        return _ok(d) if ok else _erro(d)
    if ns == "Alexa.SeekController" and name == "AdjustSeekPosition":
        # "Alexa, rewind 30 seconds / skip ahead 2 minutes on TV"
        ms = int((d.get("payload") or {}).get("deltaPositionMilliseconds") or 0)
        seg = max(-3600, min(3600, int(round(ms / 1000.0))))
        if not seg or not _ha({"acao": "tecla", "k": "s:%d" % seg}):
            return _erro(d)
        r = _ok(d)
        r["event"]["header"]["namespace"], r["event"]["header"]["name"] = "Alexa.SeekController", "StateReport"
        r["event"]["payload"] = {"properties": [{"name": "positionMilliseconds", "value": 0}]}
        return r
    if ns == "Alexa.PlaybackController":
        tecla = {"Play": "play", "Pause": "pause", "Stop": "stop", "StartOver": "rs", "Next": "nx",
                 "Rewind": "s:-10", "FastForward": "s:30"}.get(name)
        if tecla and not _ha({"acao": "tecla", "k": tecla}):
            return _erro(d)
        return _ok(d)
    if ns == "Alexa.Launcher" and name == "LaunchTarget":
        app = (d.get("payload") or {}).get("name") or ""
        if not app:
            return _erro(d, "INVALID_VALUE", "No app")
        if not _ha({"acao": "abrir", "app": app}):
            return _erro(d)
        return _ok(d)
    if ns == "Alexa.StepSpeaker":
        pl = d.get("payload") or {}
        if name == "AdjustVolume":
            msg = {"acao": "volume", "passos": int(pl.get("volumeSteps") or 0)}
        elif name == "SetMute":
            msg = {"acao": "mudo", "mudo": bool(pl.get("mute"))}
        else:
            return _erro(d, "INVALID_DIRECTIVE", "Not supported")
        if not _ha(msg):
            return _erro(d)
        return _ok(d)
    if ns == "Alexa" and name == "ReportState":
        r = _ok(d)
        r["event"]["header"]["name"] = "StateReport"
        return r
    return _erro(d, "INVALID_DIRECTIVE", "Not supported")
