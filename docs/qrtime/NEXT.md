# Where things stand (for the next session)

## Handover (2026-12-13) - start here in a new session
- Owner splits the work by session: Alexa / Home Assistant / smart home in one; QR TIME app work (Trakt sync, series...) in another.
- Home Assistant: a network secret for homeassistant.taileddb07.ts.net (Authorization: Bearer <HA long-lived token>)
  was added to the environment; the new session can call the HA REST API directly. Ask before changing devices.
- DONE 2026-12-13: TV IP 192.168.100.36 set in HA automation "QR TIME: Alexa" (variables.ip) and script qrtime_aviso (ip);
  rest_command.qrtime takes the URL from its caller, so configuration.yaml needed no change. Still open: DHCP reservation
  for the TV on the router (owner); check the webostv "QR TV" entry reconnects at .36 when the TV is on. HA's system log
  is not readable from the cloud session (REST /api/error_log is 404 on this HA, WebSocket refused by the proxy).
- DONE 2026-12-13 (not yet seen working): Dev Mode auto-extend in HA, automations "QR TIME: Dev Mode" + "reminder"
  (tools/qrtime/alexa/ha/automation-devmode*.yaml). TV on -> webostv.command system.launcher/launch com.palmdts.devmode
  {"extend":true} (at most every 6 days), then back to the previous source. No token: the web GET
  (developer.lge.com/secure/ResetDevModeSession.dev?sessionToken=) answered "success" without resetting the timer
  (webosbrew/dev-manager-desktop#256). Check after the next TV-on: Developer Mode app shows ~999 h left.
- Alexa device list (2026-12-13, DONE in HA): configuration.yaml has `alexa: !include qrtime_alexa.yaml`; the file
  (tools/qrtime/alexa/ha/qrtime_alexa.yaml) is fetched into /config by the Downloader integration
  (downloader.download_file, raw GitHub URL, overwrite) - to rename, edit the file, push, download again, Restart.
  HA now sends Alexa 22 endpoints. Placeholder names kept on purpose (Dimmer 6 = Entertainment room, 7 = Office room since 2026-12-15; Kitchen / Bedroom hallway /
  Dressing room = track / spotlight / lamp, named 2026-12-15): owner renames them when home. Dimmers (tgkg) have no backlight DP at all.
- Alexa: "turn off TV" goes through the LG ThinQ device (TV AI overlay). Owner should disable the LG ThinQ skill.
- Lambda current: 2026-11-29i+ (no SDK, watchdog, budget). Files: tools/qrtime/alexa/ (zip = lambda_function.py only).
- Pending, owner-picked: Trakt full episode watched sync (history limit 100 today -> sync/watched/shows full);
  Echo music (needs free domain
  + Cloudflare Tunnel; owner started DigitalPlat FreeDomain, Cloudflare "Free" plan step); remaining voice/house ideas below.
- In-app updater still works after the LG update (owner confirmed 2.1.100 installed from the app).

## Released to the TV
- 2.1.52: Music Assistant in Music (list design), phone setup page for its address + token.
- Alexa / Home Assistant: TV device (play titles, apps, volume, on/off), fixed link ports 8098/18098/28098/38098, profile picker skipped for voice requests, the account's own titles first.

## Released since (2.1.67 and later)
- 2.1.97: opens again after LG webOS 43.22.72 (appinfo without nativeLifeCycleInterfaceVersion; SDL_Init hung).
  Root lost with that update: Homebrew service down; install via webOS Dev Manager; Dev Mode must be extended by hand
  (TODO: Home Assistant weekly auto-extend with the session token; check cani.rootmy.tv for 43.22.72). TV IP now .36.
- BetterPosters (btttr.cc) as a poster provider.
- TODO: Echo music needs public HTTPS for Music Assistant's stream port (free domain + Cloudflare Tunnel) + "music assistant" bridge skill.
- Music Assistant home "option 3" released; Music IS Music Assistant once connected (all sections from it, Genres/Offline/Queue hidden);
  Magic Remote on its pages; rows glide; home rows load in parallel; a dropped first call is retried; volume keys -> speaker (if webOS hands them over).
- Arabic titles said in English (casaha_normalizar + q2) released.
- Magic Remote on Music's menu/lists/sheet/Now Playing, YouTube, Sport Center and Accounts.
- Alexa video control: seek N s, start over, next episode, rewind/fast-forward, speed (QR TIME voice keys nx/rs/s:/r:).
- What's this song: 40 s limit, "still listening", answers as notices.
- Alexa: a series resumes where the profile stopped (same episode, or the next when finished).
- Voice phase 1 started: skip the intro, sleep timer (nearest step), good night (QR skill intents EN + AR).
- Voice: add to my Trakt list, latest / random episode, live channels by name or number (Alexa ChannelController).
- Home Assistant notices on the TV (aviso route, script qrtime_aviso) + blueprints: doorbell, appliance done, cinema lights, energy guard.
- QR skill with Claude: what is it about, is it worth watching, surprise me.
- STILL TO DO: subtitles/audio by voice, sports score / play the match, house status strip, appliance notices need LG ThinQ entities,
  "what happened in the series" recap, "who is this actor", next-episode reminder, trailer.
- Alexa side (Lambda zip, not in the IPK): Home Assistant devices join the QR TIME skill (HA_TOKEN), QR Music plays
  films/series ("on TV" or Claude's reading), HA automation wakes an "unavailable" TV. LG's Alexa device renamed by the owner.

## Built, NOT released (waiting for the owner)
- Music Assistant home "option 3": now-playing card (cover, progress, controls, speaker) + rows of covers (recent, playlists, artists, albums, "See all"). Commit "design(music): Music Assistant home as option 3". Release = a commit with [ipk].
- Checked only against tests/qrtime_ma_mock.py (tests/qrtime_ma_ui.sh), not against the owner's real Music Assistant.

## Owner's to-do (outside the code)
- Music Assistant: create a long-lived token, enter it + http://192.168.100.104:8095 on the phone music setup page.
- Alexa "QR Music" skill: Claude key on the Lambda (ANTHROPIC_API_KEY), timeout 10 s, memory 512 MB, upload the latest zip (lambda_function.py + anthropic package), paste skill_music_model.json, new qrtime_music script and the 3 lines in the automation (tools/qrtime/alexa/ha/).

## Open questions
- The real Music Assistant's command names (search, library_items, play_media, players/all current_media) are from its source, not its docs: verify on first real use.
- Alexa+ sends "play X on <device>" to its own devices: music by voice only through the QR Music skill ("from QR Music" / "ask QR Music").
- YouTube playback inside QR TIME: owner has not chosen an option.

## Ideas the owner picked (Home Assistant + Alexa + QR TIME)
Phase 1 (voice control of QR TIME, all through the TV device / QR Music skill):
- DONE: 2 continue, 16 next episode / skip intro / rewind, 3 sleep timer, 27 goodnight.
- Left: 17 subtitles / audio track by voice.
Phase 2 (music):
- 7 move the music to another room, 21 "like this song" (YouTube Music favourite),
  23 lyrics of whatever plays (any speaker) on the TV, 20 the film's soundtrack after the film,
  22 party mode (all speakers + big now-playing with lyrics on the TV + guests' requests).
Phase 3 (home):
- 1 cinema mode (lights, TV, soundbar, QR TIME; lights up a little on pause; needs smart lights),
  10 doorbell on the TV (pause, door picture, Echo announces; EZVIZ), 26 small notices over the film
  (washer done, door...), 12 guest mode (guest profile + scene).
Phase 4 (smarter):
- 15 "recommend something" by voice, 18 "what should I watch" spoken summary,
  9 "what's this song" saved to YouTube Music, 19 move the film to another TV (needs a second TV).

Owner's devices for phase 3: doorbell EZVIZ (QR TIME already has ezviz.c alerts), lights Tuya (Smart Life):
add the Tuya integration to Home Assistant (Settings > Devices & services > Tuya, sign in with the Smart Life app's QR) before cinema mode.

More picked ideas: 29 "who is this actor?" (paused scene: cast on screen), 31 "what happened last episode?" (spoiler-free recap spoken),
32 "add X to my list" -> Trakt watchlist (trakt_watchlist(imdb, 1) exists in trakt.c; new TV-link route "lista" + Lambda phrase;
title resolved like casaha.c), 35 "play what I listened to yesterday" (Music Assistant recently played at that hour).
Also picked: 50 "who sings this?" (Music Assistant now-playing of any speaker spoken by Alexa; shown on the TV when it is on).
Also picked (all): 51 live channel by voice (Xtream), 52 latest episode, 53 random episode, 54 trailer,
55 search by actor / genre on screen, 56 something short (< 25 min), 57 "what is it about" (spoiler-free),
58 "is it worth watching" (IMDb / RT), 59 next season / episode date (Trakt), 60 YouTube by voice (official app, search / video).
Picked 2026-11-28 (Home Assistant is now the brain: Tuya, ConnectLife AC/appliances, Sensibo, Music Assistant;
Alexa gets Home Assistant's devices through the QR TIME skill, HA_TOKEN; HomeKit Bridge to pair at home):
- H1 house status strip in QR TIME (temperature, ACs on, lights on) controllable with the remote (HA REST/WebSocket on the LAN).
- H2 the AC follows the film (quiet mode during a long night film, back when the TV goes off).
- H3 "I'm leaving": everything off (TV, ACs, lights, music) and a spoken report of what was turned off.
- H4 appliance notices over the film (washer done, fridge door open, AC filter) from ConnectLife entities.
- H5 "what should I watch tonight" as a two-question voice chat with Claude, then plays it.
- H6 "what happened in the series" spoken spoiler-free recap of the last two episodes before resuming.
- H7 "who is this actor" spoken + shown on screen (same as 29, by voice while playing).
- H8 the music follows you ("move the music to the kitchen", Music Assistant transfer queue) (same as 7).
- H9 "remind me when the new episode is out" (Trakt calendar; notice on the TV / phone, OK plays it).
- H10 energy guard: ACs on and nobody home for an hour -> phone notice "turn them off?" (HA presence + ConnectLife/Sensibo).
- H11 "should I watch this?" on the focused title: rating, length, and how it compares with what was liked (Trakt history), spoken.
- H12 "surprise me": Claude picks a short unseen film/series of a liked genre and plays it.
- H13 "what's the score?" spoken from Sport Center for the owner's team while a match runs.
- H14 "play the Al-Hilal match on TV": opens the channel that shows it (Sport Center schedule + Xtream).
- H15 "last episode": finish this episode, then TV and lights off instead of the next one.
- H16 "what did I miss?": back to where the viewer left the room, or a short spoken recap.
- H17 "I can't hear them": soundbar voice / dialogue mode (Samsung Q990F) without raising the effects.
- H18 "movie night" scene: AC 22, lights dim, QR TIME open, Claude suggests a film.
- H19 "who's at the door?": EZVIZ picture on the TV by voice.
Not wanted: morning wake-up music, prayer/adhan pause, Ramadan mode, Quran by voice, goal light flash, kids mode by voice, weekly summary on the phone, watch party, leaving-soon list, coffee scene, series theme song, song from the film.

## QR-Yummy (cooking app) + Alexa
qmk7/QR-Yummy: PWA on Cloudflare Workers. Personal recipes live only on the phone; "family books" are on the server
(Durable Object FamilyBook, SQLite, /api/family/<secret id>), and the worker already calls Claude (/api/ask, recipe-ai.js).
Plan: an Alexa custom skill whose HTTPS endpoint is the Worker itself (/api/alexa, no Lambda), reading a family book:
"ask my kitchen how to make kabsa", "next step", timers, "what can I cook with...". Recipes to use by voice go in a family book.
Owner wants everything in the cloud, not only family books: QR-Yummy already has «مكتبة البيت» (Household Durable Object:
books, recipes, shopping list 'shop', week plan 'week'). Make the personal book live there too, and let Alexa ADD:
"add milk to my shopping list" (shop), "add kabsa to Thursday" (week), "save a recipe ..." (recipe, Claude structures it);
the app pulls the change on its next sync.
Owner chose: Alexa's own shopping list synced into QR-Yummy (skill with list permissions + AlexaHouseholdListEvent
ItemsCreated -> read the item via the List Management API -> add to the Household 'shop' list in Arabic (Claude translates)
-> delete it from Alexa's list). "add cucumber to my shopping list" works without the skill name. Verify list events under Alexa+ first.
Also keep "ask my kitchen ..." for recipes / week plan.
TV side (casaha q2 + normalizar) built but not released: ship with the next [ipk].
