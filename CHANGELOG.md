# Journal des versions

## 0.102.0

- **Sell in Technas Chat (chat.technas.fr), in CFA francs and euros.** The packs of your credits, `Pack(100, cfa=500, eur=0.99)`,
  and your digital products, `Product("exam", "Exam", cfa=500, eur=0.99)`, are paid from the « Top up » button of the
  private conversation with your bot. Credits are added once the payment is confirmed, once per payment, and a full refund
  takes them back.
- `@bot.on_paid` receives these sales too: `sale.amount` and `sale.currency` say the price. `sale.stars` is 0 for them.
- **`ctx.sales.test`** is true when what this person buys there is a test: no money moves.
- **Real payments are not open yet**, and the button is on the web only. Until then your testers alone see it, and a bot open
  to everyone receives nothing for a test, so a test never gives real credits. Cards are not open to outside developers there:
  give each pack a `cfa` price.
- The buyer stays anonymous to you: a buyer reference, no name and no e-mail.
- Nothing changes for a bot that is not on Technas Chat. technas-node 0.84.0 has the same.

## 0.101.0

- **Your bot knows what happens to the live stream of a call.** `@bot.on_call_stream` receives a `CallStreamChange`:
  `change.state` is a `CallStreamState` (`CONNECTED`, `DISCONNECTED`, `REFUSED`, `STOPPED`), with `change.reason`
  (`CallStreamEnd`), `change.duration` and `change.resumed`. What your code answers is said after the sentence of Technas.
- `call.stream.close()`, `turn.stream.close()` and `change.stream.close()` end the stream without ending the call.
- **One client per call.** The first one that shows the secret keeps the place; any other gets `StreamTaken`. After a cut,
  call `connect(url, secret)` again from the same process: it resumes by itself. When a person or your bot stops the
  stream, the reader gets `StreamStopped`, for the rest of the call.
- **Update the SDK of the server that reads the calls.** The secret opens the stream once: a server on an older version
  that loses its connection cannot come back.
- **Technas alone tells the caller.** When your server connects, a short sound then a sentence of Technas are heard, and no
  byte leaves before their end. `bot.call_stream(announce=…)` is obsolete: accepted with a warning, no longer sent nor
  said. Your bot can speak in its greeting.
- To try it: `technas run my_bot --call-stream-state connected`, `bot.test_call_stream(…)`.
- Said in the docs: no camera leaves a group call, and its stream carries the sound of the admin who invited the bot only.
- technas-node 0.83.0 has the same (`bot.onCallStream`).

## 0.100.0

- `Limit.GROUP_TAPS_PER_PERSON_HOUR` (`group_taps_per_person_hour`, 60) and `Limit.GROUP_TAPS_PER_DAY`
  (`group_taps_per_day`, 20,000 for your account, fewer if the code of your bot is slow): the limits of the silent
  buttons in the groups of Technas Chat. They do not count as messages.
- technas-node 0.82.0 has the same names.

## 0.99.0

- **The bot stays silent when the owner of the account answers themselves.** `t.functions.channels.link("accueil",
  Channel.INSTAGRAM, return_url="…", quiet_after_team_reply=timedelta(minutes=60))`, or `--quiet-after-team-reply 60`:
  the account is connected with it. 0 to 24 hours, counted to the minute; `ConnectedAccount.quiet_after_team_reply_min`
  reads it. Left out, nothing changes: 0 for a new account, its own for an account connected again.
- `t.functions.channels.set_quiet_after_team_reply(name, channel, account, timedelta(…))` for an account already connected
  to this bot: returns the `ConnectedAccount`. Instagram and Messenger.
- technas-node 0.81.0 has the same (`quietAfterTeamReply: Duration.minutes(60)`, `setQuietAfterTeamReply`).

## 0.98.0

- **One bot answers for many Instagram accounts and Facebook pages, one per customer of yours.**
  `t.functions.channels.link("accueil", Channel.INSTAGRAM, return_url="…", reference="pro-42")`, or `--reference pro-42`.
  Every message then says which account received it: `message.receiver` (a `Receiver`: `id`, `reference`), `None` on the
  other channels. The same reference is in `ChannelConnected.reference` and in `ConnectedAccount.reference`. Memory and
  the silence after a reply of the team are kept per account.
- `t.functions.channels.disconnect(name, channel, account)`, or `technas channels disconnect`: `True` when it was
  connected to this bot. An account connected with another reference is refused (`ChannelLinkResult.TAKEN`) until then.
- `Reply.silence()`: say nothing, on purpose. Nothing is sent, not even the `fallback`, and in a private conversation the
  message is not counted in your envelope (the compute is). `reply.says_nothing`. Returning `None` is still an error.
- In a test: `bot.test_message(…, receiver=Receiver("17841400000000001", reference="pro-42"))` and
  `bot.test_channel_connected(…, reference="pro-42")`.
- technas-node 0.80.0 has the same names.

## 0.97.0

- **In a group of Technas Chat, a bot answers one person IN the group, and nobody else receives it.**
  `reply.only_to_sender(notice="…")` shows what the reply holds so far at its place in the conversation of the group,
  to the person who just wrote, marked « Visible par toi seul ». Technas filters, not the app: the other members
  receive nothing. What is chained after it goes to the group. The code says WHERE, Technas knows WHO: no method
  takes a person. Its buttons are silent, it sends no notification, and it cannot be kept to be replaced.
- `Audience.SENDER` in `reply.audiences`, and `turn.reply.to_sender` in a try.
- `message.group.can_show_to_sender`: `True`, `False` (not for this person), or `None` (this Technas does not do it
  yet). Where it cannot be shown, the message leaves in private as with `.privately()`, never to the group: `notice`
  is the sentence the group reads in that case only. Outside a group nothing changes.
- technas-node 0.79.0 has the same names (`reply.onlyToSender({ notice })`, `Audience.SENDER`, `turn.reply.toSender`,
  `message.group.canShowToSender`).

## 0.96.0

- **A customer connects their own WhatsApp number with a link.** `t.functions.channels.link("accueil",
  Channel.WHATSAPP, return_url="…")`, or `technas channels connect accueil whatsapp --return-url …`, as for Instagram
  and Messenger. The number and the card are theirs: Meta bills them, and these messages count neither in your credits
  nor in your envelope. One number per app. `t.functions.channels.list(…)` shows it and `@bot.on_channel_connected`
  hears it.
- `ChannelLinkResult` has three more: `CHOOSE_ONE_NUMBER`, `ALREADY_HAS_NUMBER`, `TWO_STEP_PIN`. `LINK_CHANNELS` has
  `"whatsapp"`.
- Not open yet: until then the call raises `FunctionsError` `channel_link_unavailable`.
- technas-node 0.78.0 has the same names.

## 0.95.0

- **A bot can be invited to the CALL of a group, on Technas Chat.** `bot.group_calls()` once (with
  `bot.group_chats()` and `@bot.on_call_speech`): an admin of the group may then invite the bot to the call of the
  group. Each call event says `group` (a `CallGroup`: `id`, `name`, `size`) and `participants` (a tuple of
  `Participant`: `id`, `name`, `camera`); `CallTurn` and `CallKeys` say `speaker`, who just spoke or typed. Technas
  says it, the code never does. The bot hears one person at a time: `Say(…).listen_to(participant)` gives the turn
  to someone, `turn.next_participant()` goes round the group, `Say(…).listen_to_nobody()` hears nobody while the
  keys of everyone still reach `@bot.on_call_keys`. `CallEnd.participants` carries the `turns` of each person.
  In a call with one person and on every other channel: `group` is `None`, `participants` is empty, `speaker` is
  `None`, and `.listen_to(…)` is ignored. Manifest: `EventType.TECHNAS_CHAT_GROUP_CALLS`. Not open on every
  Technas yet: where it is not, the deploy is refused.
- technas-node 0.77.0 has the same names (`bot.groupCalls()`, `turn.speaker`, `turn.nextParticipant()`,
  `say.listenTo(participant)`, `say.listenToNobody()`).

## 0.94.0

- **In a group of Technas Chat, a bot answers one person in private.** `reply.privately(notice="…")` sends what
  the reply holds so far to the person who just wrote, in their private conversation with the bot, and to them
  only; what is chained after it goes to the group. `notice` (200 characters, `MAX_NOTICE`) is the sentence the
  group reads in its place; without it Technas writes a short one. The code says WHERE, Technas knows WHO: no
  method takes a person, a number or a group. `reply.audiences` holds one `Audience.GROUP` or `Audience.PRIVATE`
  per part; `reply.private` and `reply.group` give the two parts as replies of their own (`turn.reply.private`,
  `turn.reply.group` in a try).
- `message.group.sender_is_admin` and `message.group.can_reach_privately`: said by Technas, `False` when it says
  nothing. `GroupChat(…, sender_is_admin=True, can_reach_privately=True)` plays them in `bot.test_message(group=…)`.
- **A silent button**: `Reply.choices("…", a="A", b="B", silent=True)`. In a group a tap reaches the bot and
  writes nothing in the group (`reply.silent`).
- **The group closed, then opened again**: `Reply.close_group()` and `Reply.open_group()`, alone or chained
  (`reply.closes_group`, `reply.opens_group`). Only in a turn of a group whose author is an admin; elsewhere
  nothing is closed, the rest of the reply leaves and `technas logs` says so.
- **A message replaced**: `reply.keep(Handle("question-3"))` names the first message of a reply, and
  `ctx.update(Handle("question-3"), Reply.text("…"))` replaces it in a later turn with one text or one question
  (`MAX_UPDATES`, 5 per turn; `turn.updates` in a try). An update may be the whole answer: the handler then returns
  `None`. `ctx.can_update` is `True` on Technas Chat only. Elsewhere, `ctx.update` is refused in a try with a
  sentence that says what to write; in service nothing is sent, one line is logged and the turn goes on.
- **The same code on every channel.** In a private conversation, on WhatsApp, Telegram, Instagram and Messenger,
  `.privately()` changes nothing, a silent button is an ordinary one, nothing is closed and nothing is kept: no
  exception, and the answer sent is the one of 0.92.0.
- `Limit.GROUP_TURNS_PER_HOUR` (`group_turns_per_hour`): the turns a hosted bot answers in one group, 30 per hour.
- Fixed: `t.functions.add_testers(…)` and `technas tracks <name> --add …` refused a person of Technas Chat
  (`tc-` then a UUID), who has no phone number. They take that id as well as a number.
- technas-node 0.76.0 has the same names (`reply.privately({ notice })`, `closeGroup()`, `ctx.update`, `ctx.canUpdate`).

## 0.93.0

- **The canvas: the screen of a video call, drawn from your code.** New module `technas.canvas`. In place of an
  address, `Say("…").show(canvas)`: the bot describes the screen in typed objects and Technas draws it. No
  picture to make, no font to carry, no server. It needs `bot.call_show()`, and works where `can_show` is true.
- `Canvas(width=720, height=720, background="#000000", items=[…])` holds `Text`, `Box`, `Circle`, `Image`,
  `Clock` and `Bar`. Sides even, from `MIN_CANVAS_SIDE` (240) to `MAX_CANVAS_SIDE` (720); `MIN_CANVAS_ITEMS` (1) to
  `MAX_CANVAS_ITEMS` (80) objects (for a plain screen, one `Box` of the size of the canvas), a circle of radius
  `MIN_CIRCLE_RADIUS` (1) to `MAX_RADIUS` (360), `MAX_CANVAS_IMAGES` (4) images, `MAX_CANVAS_MOVING` (6) clocks and bars, `MAX_CANVAS_BYTES` (16,000)
  bytes once written, `MAX_CANVAS_TEXT` (300) signs per text. Everything is checked on your machine, when the
  object is built, with a `ReplyError` that says what to write.
- A clock and a bar MOVE by themselves: `Clock.remaining(seconds, …)` counts down, `Clock.elapsed(start=…)`
  counts up, `Bar.remaining(seconds, …)` empties, `Bar.elapsed(seconds, …)` fills. Nothing to send again each
  second. `ClockFormat.MINUTES` writes `00:05`, `ClockFormat.SECONDS` writes `5 s` (Technas draws the unit next
  to the number), `ClockFormat.NUMBER` writes `5` alone. `alert_below=7, alert_color="#F26D5B"` changes the
  color under 7 seconds.
- `Text(text, x=, y=, size=32, color="#FFFFFF", weight=Weight.SEMIBOLD, align=Align.LEFT, width=None,
  max_lines=1, min_size=None)`: a text that may be long takes its `width`, `max_lines` and `min_size`. Technas
  wraps it, shrinks it down to `min_size`, then cuts it with an ellipsis. Two texts are never placed side by
  side by a guessed width.
- Objects and constants only: `Align`, `Weight`, `Fit`, `ClockFormat`, `Shown`. A dict or a free string is
  refused.
- Two screens already laid out: `ExamQuestion(number=, total=, text=, choices=, shown=Shown.TEXT, seconds=None,
  elapsed=None, picture=None, write_choices=False, style=ExamStyle(), labels=ExamLabels.FRENCH)` and
  `ExamPanel(title, lines)`. `Shown.LISTEN` writes nothing of the question nor of the answers: only the keys.
  `Shown.PICTURE` needs `picture=`. `ExamLabels.FRENCH`, `ExamLabels.ENGLISH` or your own words; `.canvas()`
  gives the `Canvas` of a template.
- `Say.show(…)` and `Show` take a canvas: `say.shown.canvas` is the `Canvas` (`say.shown.url` is then `None`).
  The wire of an address did not change: `montrer: {"url": …, "secondes": …}`. A canvas travels as
  `montrer: {"canevas": {…}, "secondes": …}`, never with `url`.
- A bot that imports `technas.canvas` carries the module in its archive, as `technas.listing`. `technas run`
  prints the size of a canvas and how many objects it holds, never its texts nor its addresses.
- `tests/canvas_cases.json` is the same file, byte for byte, as in technas-node 0.75.0: both SDKs write the same
  wire for the same objects.
- Not open on every Technas yet.

## 0.92.0

- **One balance for the channels a person linked.** With `bot.link_accounts()` and `bot.credits(…)`, a person who
  linked WhatsApp, Telegram, Technas Chat… now has ONE balance of credits on all of them. Nothing to change in
  your code. Before, each channel kept its own.
- For 24 hours after a channel joined an account (the time Technas leaves to say « it wasn't me »), it keeps its
  own balance. Then it pours it into the account and reads the account's: `ctx.db`, collection
  `credits_accounts`, one document per account. Every spend and purchase is an atomic difference: two channels
  spending at the same time do not erase each other.
- A channel that leaves the account starts again from zero: what it poured stays with the account. When the
  database does not answer, nothing is lost: what could not be written waits in the profile and leaves on a later
  turn. Free uses, the ledger and payment links stay those of each channel.
- `ctx.credits.shared` (this balance is the account's), `ctx.credits.shared_from` (when it will be), and
  `ctx.credits.balance_text()` tells the person, in French, English, Spanish and German.
  `ctx.credits.account_changed(change)` in `@bot.on_account_change` starts the 24 hours when the channel joined
  rather than at its next message (optional).
- Two turns of the same person played at the same instant: only one pours the balance of the channel into the
  account (a 60-second lock in `ctx.db.cache`), the other writes only what it spent or earned.
- `Credits(shared=False)` keeps one balance per channel, as before.
- `technas.credits.AccountBalance`: the same piece for a bot that keeps its own balance (`follow`, `gather`,
  `settle`, `stored`), with its own collection and delay.

- **Referral follows the linked account** (Technas side, nothing to change): `ctx.referral.link()` is also given on
  Telegram, Technas Chat… once a WhatsApp number is linked (it is that number's link); a friend who reaches the
  milestone on another of their linked channels still rewards both; two channels of one account never refer each
  other.

## 0.91.0

- A hosted bot answers in the GROUPS of Technas Chat. `bot.group_chats()` once: off without it. The manifest then
  lists `technas_chat.groups` (`EventType.TECHNAS_CHAT_GROUPS`, `functions.GROUPS_EVENT`), which needs
  `Channel.TECHNAS_CHAT` in `channels` and a handler of messages.
- In a group the bot receives only what is written to it, and `message.group` says where and how: a `GroupChat`
  (`.id`, `tcg-` then a UUID; `.name`; `.size`, the people in the group, the bot aside; `.addressed`), `None` in a
  private conversation. `Addressed.MENTION` (the message names the bot), `Addressed.REPLY` (an answer to one of
  its messages), `Addressed.CHOICE` (a tap on one of its buttons).
- `message.sender` and `message.name` are the person who wrote. The answer goes to the group, quoting their
  message; `ctx.state` is the state of the group, the profile and the limits those of the person who wrote.
- Try it without deploying: `bot.test_message("@dodokpo défi", channel=Channel.TECHNAS_CHAT,
  group=GroupChat(name="Classe B1", size=12))`. A bot without `bot.group_chats()`, another channel or a dict in
  place of the `GroupChat` is refused with a sentence that says what to write.
- On Technas Chat only: no other channel offers groups to bots. Not open on every Technas yet: where it is not,
  a bot that declares it is refused at deploy.

## 0.90.0

- A hosted bot shows an image in the video of a call, without a server and without a stream. `bot.call_show()`
  once, then `Say("…").show(url)` on any answer of a call but `@bot.on_call_end`: Technas fetches the image and
  shows it in place of the face of the assistant. The image STAYS until another `.show(url)` replaces it,
  `.show(None)` takes it away (the face comes back) or the call ends.
- `.show(url, seconds=20)`: the image goes away by itself after 20 seconds, a whole number from
  `MIN_SHOW_SECONDS` (1) to `MAX_SHOW_SECONDS` (600). A new `.show` before that cancels the count. There is no
  pile: to bring an image back, show it again.
- `Say.show(url)` alone shows the image and says nothing (the same as `Say.silence().show(url)`). It is also
  accepted where `Say.silence()` is not: after an image of the camera, a change of camera or of microphone, an
  interruption, and for a reminder played in the call.
- Each event of a call says `can_show`: `call.can_show`, `turn.can_show`, `entry.can_show`, and on `CallVideo`,
  `CallCamera`, `CallMicrophone`, `CallInterrupted`, `Due` and `CallbackResult`. `True` in a video call on Technas
  Chat; `False` in an audio call, on WhatsApp and on a phone number, where `.show(…)` is ignored without an error
  and the log of the bot says so. An older Technas says nothing: `False`.
- `url`: a public `https://` address, a domain name (JPEG, PNG, WebP or GIF, 10 MB at most, `MAX_SHOW_URL`
  characters). The link `ctx.media.put` returns works. No redirect is followed; an address Technas cannot read
  shows nothing and the call goes on. The address is never written in a log, and `technas run` prints it without
  its query.
- The manifest lists `call.show` (never received as an event, as `call.stream`); the answer carries
  `montrer: {"url": …, "secondes": …}` or `montrer: false`. `.show(…)` without `bot.call_show()` raises a
  `ReplyError` that says what to write; `bot.call_show()` without a call handler is refused, on the machine and
  by `technas check` in a manifest written by hand. `EventType.CALL_SHOW`, `SHOW_EVENT`, `Show`.
- Try it: `bot.test_call_speech("…", can_show=True).say.shown` is the `Show` (`url`, `seconds`), `False` after
  `.show(None)`, `None` when nothing changes; `can_show=` on every `bot.test_call_…`, on `bot.test_due` and
  `bot.test_callback`; `call_speech_event("…", can_show=True)` and the other call events;
  `technas run . --call-speech "…" --can-show`, `technas invoke NAME --call-speech "…" --can-show`, and `can_show`
  in the MCP tools.
- A bot whose server also sends images (`bot.call_stream(send_video=True)`): the images of the server come first
  while they arrive.
- Not open on every Technas yet: where it is not, a bot that declares `call.show` is refused at deploy.
  technas-node 0.72.0 has `bot.callShow()`, `Say.show(url, { seconds })` and `canShow` too.

## 0.89.0

- The live stream of a call now says when the caller cuts the assistant off: `Interrupted(at_ms)` (`from
  technas.stream import Interrupted`), a frame of type 6 (`FRAME_INTERRUPTED`) with no payload. One frame each
  time the caller cuts off the voice of the assistant, a sentence of the bot or the sound your server sends, by
  speaking over it or with a key; whether the stream carries the sound of the caller or not; never during the
  announcement. It is a moment, not a state: it is not said again to a reader that connects later. When it
  arrives, Technas has already dropped the sound your server sent that was not played yet: stop sending the rest
  of your sentence. `decode` and `encode` read and write it; a payload a newer Technas would add is ignored.
- `bot.call_stream(..., interruptible=True)`. With `send_audio=True, interruptible=False`, the caller speaking no
  longer drops the sound your server sent: it keeps playing, the `Interrupted` frame still comes, and
  `stream.flush()` still drops it. The manifest then carries `flux.entrant.coupure: false`; with `True`, or
  nothing, the manifest is the one of 0.88.0, byte for byte. `interruptible=False` without `send_audio=True` is
  refused on the machine, and by `technas check` in a manifest written by hand.
- `@bot.on_call_interrupted`, for a bot without a server: your code is told when the caller cuts the assistant
  off. It receives a `CallInterrupted` (`.at`, `.id`, `.turn`, `.elapsed`) and returns `None`, a `Say` or
  `Say("…").hangup()`, as `@bot.on_call_microphone` does. It is not a turn of the conversation. The manifest
  lists `call.interrupted` and nothing else; it needs `@bot.on_call_speech` or `calls=Calls.AI`, and neither the
  camera nor `bot.call_stream`.
- Try it: `bot.test_call_interrupted(at=12.5)`, `call_interrupted_event(at=12.5)`,
  `technas run . --call-interrupted [--interrupted-at 12.5]`, `technas invoke NAME --call-interrupted`, and
  `call_interrupted` / `interrupted_at` in the MCP tools. `EventType.CALL_INTERRUPTED` is `"call.interrupted"`.
- `replay(..., interrupted_at=2.5)` (or several: `interrupted_at=(1, 2.5)`): an `Interrupted` frame is sent at
  that instant, with or without sound.
- A reader of 0.88.0 or before skips a frame of type 6 and goes on: nothing breaks, it only is not told.
- Not open on every Technas yet: where it is not, no `call.interrupted` comes and no frame of type 6 is sent.
  technas-node has `bot.onCallInterrupted`, `testCallInterrupted` and the `Interrupted` frame too.

## 0.88.1

- Hosted bots are open to every account: nothing to ask Technas before `technas deploy`. The help, the guide,
  the README and `AGENTS.md` no longer speak of a pilot that opens on request. `unavailable` now means that
  hosting is stopped for the moment at Technas (or, with `status` 0, that Technas could not be reached).
  The JSON API (`technas.web`) still opens account by account.
- The menu bot that `technas init --menu` writes, and the last examples of the README that had none, name the type of
  each argument (`pick: Pick, ctx: Context`).

## 0.88.0

- `@bot.on_call_microphone`: your code is told when the caller mutes the microphone, or opens it again, during a
  call. It receives a `CallMicrophone` (`.on`: `False` muted, `True` open again; `.at`, `.id`, `.turn`,
  `.elapsed`) and returns `None`, a `Say` or `Say("…").hangup()`, as `@bot.on_call_camera` does. Unlike the
  camera, it comes in an audio call as in a video call and needs nothing of the camera: the manifest lists
  `call.microphone` and nothing else. It needs `@bot.on_call_speech` or `calls=Calls.AI`.
- Try it: `bot.test_call_microphone(on=False, at=12.5)`, `call_microphone_event(False)`,
  `technas run . --call-microphone off [--microphone-at 12.5]`, `technas invoke NAME --call-microphone off`, and
  `call_microphone` / `microphone_at` in the MCP tools. `EventType.CALL_MICROPHONE` is `"call.microphone"`.
- The live stream of a call says the microphone too: `Microphone(on, at_ms)` (`from technas.stream import
  Microphone`), a frame of type 5 (`FRAME_MICROPHONE`) with one byte, 1 open or 0 muted, exactly as `Camera`.
  Technas says the current state to each reader that connects, then sends one frame for each change. While the
  microphone is muted Technas sends no sound at all: no `Audio` frame arrives until `Microphone(on=True)`. That
  silence is the caller's, not a stream that broke. `decode` and `encode` read and write it; a frame of
  microphone that is not one byte 0 or 1 is refused (`invalid_frame`).
- `replay(..., microphone_off=(2, 3))`: the caller mutes the microphone at 2 s and opens it again at 3 s, and no
  sound is sent in between, as at Technas. It goes with `audio=…`.
- A reader of 0.87.0 or before skips a frame of type 5 and goes on: nothing breaks, it only cannot tell a muted
  microphone from a silence.
- Not open on every Technas yet: where it is not, no `call.microphone` comes and no frame of type 5 is sent.
  technas-node 0.70.0 has `bot.onCallMicrophone`, `testCallMicrophone` and the `Microphone` frame too.

## 0.87.0

- Your server may now SEND into a call, on the stream it already reads.
  `bot.call_stream(..., send_audio=False, send_video=False)`: with `send_audio=True` the sound your server sends is
  played as the voice of the assistant; with `send_video=True` its images are shown as the video of the assistant,
  in a video call on Technas Chat only. The manifest carries `flux.entrant: {audio, video}` only when one of the
  two is true: nothing changes for a bot that only listens.
- `audio` is still `True` when you leave it out, with `send_audio` too: the bot then listens and the caller hears
  the announcement. A bot whose server only talks writes `audio=False` in full,
  `bot.call_stream(audio=False, send_audio=True)`: nothing is listened to, nothing is announced, and `call.stream`
  is `None` on a call where nothing is granted. `bot.call_stream(audio=False)` alone is refused, as before.
- `call.stream.send` (a `CallStreamSend`: `.audio`, `.video`) says what Technas grants for each call; both are
  `False` when the event says nothing. `stream.format.send` (`SendFormat`: `.audio`, `.video`, `None` for what is
  not taken) says it again on the connection.
- On the connection: `await stream.send_audio(pcm)`, `await stream.send_video(jpeg)`, `await stream.flush()`.
  `send_audio` takes 16-bit PCM, mono, 16,000 Hz, 640 bytes (20 ms) at least and an even number of bytes; a longer
  buffer is cut in frames of 20 ms (the last one carries what is left) and sent at the pace of a call, one second
  ahead at most (`SEND_AUDIO_AHEAD`), because Technas drops without a word what comes faster than 1.5 times the
  pace of a call with 3 seconds ahead. `send_video` takes one JPEG (it starts with `FF D8`) of 300,000 bytes at
  most. `flush` (a frame of type 4, `Flush`, `FRAME_FLUSH`) drops the sound not played yet and stops a `send_audio`
  in progress.
- Refused on your server before anything is sent, with a `StreamError`: `not_granted` (a new code: the stream does
  not take it for this call), `invalid_frame` (half a sample, less than 20 ms, not a JPEG, an image too big),
  `closed`, `invalid_request` (the stream is not open yet).
- What you cannot count on when you send: the very first frames can be lost (nothing is kept before the voice of
  the call is there, nor while a new connection replaces yours); sound sent right before a `flush` may never be
  played; sound sent while the assistant says something else waits for the end of its sentence, 3 seconds at
  most; the sound stops when the caller cuts in.
- Try it without a call: `replay(send_audio=True, send_video=True)` takes what a reader sends with the bounds of
  Technas and counts it (`played.received_audio_frames`, `played.received_audio_seconds`, `played.received_images`,
  `played.received_flushes`, `played.received_ignored`, `played.received_dropped`); a message past the bound closes
  the connection with 1009 (1 KB for a text and for a stream that takes nothing, 5 + 3,200 bytes with the sound,
  5 + 300,000 with the images). `replay(audio=False, send_audio=True)` is a stream your server only talks on.
  `technas run . --call-stream` does the same for a bot that declares it, and prints what it received;
  `technas check` says what your server may send.
- A Python without certificates (the one of python.org on macOS) made `connect` fail with `unavailable` and "The
  stream could not be reached (SSLCertVerificationError)", as if Technas were down. `connect` now also checks the
  address with the certificates of `certifi` when it is installed, and `pip install "technas[stream]"` installs it.
  When the certificate still cannot be checked, the `StreamError` has the new code `certificates` and its message
  says what to do.
- Not in this version: the addresses a stream may be read from (`allow`). Technas does not take them yet.
- Sending is not open on every Technas yet: where it is not, `call.stream.send` is `False` and `False`, and
  `send_audio` raises `not_granted`. technas-node 0.69.0 has `sendAudio`, `sendVideo` and `flush` too.

## 0.86.0

- `Bubbles.PER_TEXT`: each text of a reply leaves as its own WhatsApp message, in the order written, then the
  links, files and question. `Reply.text("Here is your link.").text("Forward this message: …")
  .with_bubbles(Bubbles.PER_TEXT)` is two messages, the second one ready to forward as it is. For the whole bot
  (`Bot(…, bubbles=Bubbles.PER_TEXT)`), one run (`ctx.bubbles`) or one reply (`reply.with_bubbles(…)`). Each message
  is billed by Meta and counts in the account's envelope; a hand-off stays one message. `turn.bubbles_sent` and
  `bubbles_sent(wire)` count them.
- Nothing changes without it, and the documentation now says what happens: the texts of a reply reach the person in
  ONE message, a blank line between them. The guide (`technas guide`), the README and the model of
  `technas init --more` said that each `.text(…)` was a separate message; it never was. The model now asks for
  `Bubbles.PER_TEXT` where it wants two messages.

## 0.85.0

- `technas login <code>`: connect your machine with one line copied from the Console (Developers › Keys). The
  page shows `technas login 4821-7391-0264`; its code changes every 30 seconds, works once, and is never your
  secret. The command exchanges it for a NEW key, named after the machine (`--device NAME` to choose the name),
  kept in `~/.technas/credentials.json`, readable by you alone (mode 600, folder at 700). You see that key in
  the Console, with the name of the machine.
- Every command (`deploy`, `logs`, `secrets`, `settings`, `invoke`, `phone`…) and every client (`Technas()`,
  `Functions()`, `Llm()`…) reads the secret in this order: `secret=` in your code, `TECHNAS_SECRET` (a CI, a
  server: it always wins), then the key of `technas login`. `export TECHNAS_SECRET=…` still works as before.
- `technas logout` revokes the key of this machine at Technas and forgets it. When a hosted bot may run with it
  (a bot with `sdk=True` keeps `TECHNAS_SECRET`), the key is only forgotten here and the command names the bots;
  `--revoke` revokes it anyway, `--keep-key` never calls Technas.
- From your code: `technas.login.Session` (`Session.open(code)`, `Session.current()`, `Session.close()`,
  `session.app`, `session.test_mode`, `session.device`), `resolve_secret()`, `secret_source()` (a
  `SecretSource`), and `LoginError` (`invalid_code`, `rate_limited`, `unreachable`, `key_unrestricted`).
- Neither the code nor the key is printed, logged or put in an address: the code travels in the body of one
  POST, and what is not twelve digits never leaves the machine (a secret pasted by mistake is not echoed).
- `TECHNAS_CONFIG_DIR` moves `~/.technas` elsewhere (a container, a test).
- `technas guide`, `technas --help` and the `invalid_secret` error now teach `technas login` first; the
  variable stays described for a CI.

## 0.84.0

- `bot.call_stream(audio=True, video=False, fps=5, announce=None)`: the live stream of each call, read by YOUR
  server while the call is on. The sound of the caller (16-bit PCM, mono, 16,000 Hz, 20 ms a frame) and, in a
  video call on Technas Chat whose caller agreed that the bot sees the camera, the images (JPEG, `fps` a second,
  1 to 15). At least one of `audio` and `video`. The manifest lists `call.stream` (`EventType.CALL_STREAM`) and
  carries `flux: {audio, video, images_par_s, annonce?}`.
- The caller is always told: when the sound is streamed, the first words of the call say that the call is listened
  to. Technas says them itself. `announce="…"` only changes the words (10 to 300 characters): an empty one is
  refused, the announcement is mandatory.
- `@bot.on_call_start` receives `call.stream` (a `CallStream`: `url`, `secret`, `audio`, `video`, `fps`; `None`
  for a bot without `bot.call_stream`). The bot gives `url` and `secret` to its server. The secret is never
  shown: `repr`, `str` and `ctx.log` write `***`, `technas run` hides it, and a `CallStream` is neither JSON nor
  pickled.
- `technas.stream`, for your server (`pip install "technas[stream]"`, the `websockets` package): `async with
  connect(url, secret) as stream:` then `async for frame in stream:` yields `Audio(pcm, at_ms)`, `Video(jpeg,
  at_ms)` and `Camera(on, at_ms)` until the call ends; `stream.format` is the first message of the stream. The
  secret goes in `Authorization: Bearer`, never in the address (an address that holds it is refused, as is one
  that is not `wss://`); a redirection is never followed. `StreamRefused`: unknown or finished stream, wrong
  secret. `decode(frame)` and `encode(frame)` read and write one frame with no network.
- On a real call: `call.stream` can be `None` even for a bot that declares a stream; the sound starts after the
  announcement (its first instant is above 0); a `Camera` frame says the current state, said again to each new
  reader; one reader at a time, the replaced one is closed with 4000; a close 1000 with no end frame is the end
  of the call too; nothing is kept for a reader that connects late.
- Try it without a call: `technas run . --call-stream [--stream-audio hello.wav] [--stream-video face.jpg]
  [--stream-seconds 10] [--stream-port 8788]` plays `@bot.on_call_start` with a stream served on this machine, in
  the very format of Technas; `technas.stream.replay(…)` does it in a test; `bot.test_call_start()` and
  `technas run . --call-start` offer an address that nothing serves; `call_start_event(stream=…)`; the MCP tool
  `technas_run` takes `call_stream`. `technas check` says that your server reads the stream.
- Not open on every Technas yet: where it is not, a bot that declares a stream is refused at deploy. Nothing
  changes for a bot without `bot.call_stream`. The `test` extra now installs `websockets`. technas-node has
  `bot.callStream` and `technas/stream` too (`capabilities.json`).

## 0.83.0

- A line of a list can be described, and the bot names the button that opens its list:
  `Reply.choices("Pour aller vite :", Choice("solde", "Mon solde", "Messages et date de fin"), …,
  list_button="Voir les raccourcis")`. `Choice(id, title, description)`: a grey line under the title,
  `MAX_LIST_DESCRIPTION` (72) UTF-16 units at most. `list_button`: `MAX_LIST_BUTTON` (20) at most; without it the button
  says « Choisir » in the language of the bot.
- Only a list shows a description: as soon as one choice has one, the choices are sent as a list, even 3 or fewer, and
  their titles follow the rule of a list (`MAX_LIST_ROW`, 24 units). A list refused by the channel leaves as text,
  each line with its description. Without a description nor `list_button`, nothing changes.
- On the wire: `"description"` on an option, `"bouton"` on the action `choix`. `technas dev` shows both.

## 0.82.0

- `@bot.on_call_camera`: during a VIDEO call, the bot is told when the caller turns the camera off, or back on.
  `def camera_changed(camera: CallCamera, ctx) -> Optional[Say]`, with `camera.on` (`False`: turned off; `True`: back on)
  and `camera.at` (seconds since the call started). A bot can ask a candidate to turn the camera back on during a test.
- It is not a turn of the conversation. The handler returns `None`, a `Say` or a `str` (the voice says it), or
  `Say("…").hangup()`. A hand-off, a menu, a live talk, a file, a silence or a written message is refused there, as for
  `@bot.on_call_video`. Needs `@bot.on_call_speech`, or `calls=Calls.AI`; it does not need `@bot.on_call_video`.
- The manifest lists `call.camera` (`EventType.CALL_CAMERA`) and carries nothing else for it: Technas sends the event only
  to a bot that declares it.
- Try it: `bot.test_call_camera(on=False, at=12.5)` returns a `Watched`; `technas run . --call-camera off --camera-at 12.5`
  (and `technas invoke`); `call_camera_event(False)`. `technas check` says that the code follows the camera.
- Nothing changes for a bot without `@bot.on_call_camera`. technas-node has `onCallVideo` and `onCallCamera` too
  (`capabilities.json`).
## 0.81.0

- `ctx.history` (`technas.db`: `History`, `Entry`, `Author`, `NoConversation`): the conversation of one person with the
  bot, kept by Technas. `ctx.history.add(Entry.user(message.text), Entry.assistant(answer))`, `ctx.history.read(limit=20)`
  (the oldest first), `.last(Author.ASSISTANT)`, `.replace([...])`, `.clear()`, `if not ctx.history:`. For a bot that talks
  to its own model, or that needs what was said before. Another bot cannot read it; a bot cannot read another person's.
- A sliding window: the 50 last entries (`keep`: 200 at most), 7 days after the last write (`ttl`: 30 days at most);
  16,000 characters an entry, 50 entries a call. Past a bound the call is refused, nothing is cut. A turn nobody wrote
  has no history (`NoConversation`).
- `ctx.db.cache.acquire(key, ttl=)` returns a `Lock` only its owner releases (`lock.acquired`, `lock.release()`,
  `lock.keep()`, usable in `with`): a turn that ran past `ttl` no longer frees the lock another turn took. `lock` and
  `unlock` by name are unchanged.
- `ctx.db.cache.incr(key, ttl=, renew=True)`: the life of the counter starts again at each call.
  `ctx.db.cache.scoped(prefix)`: the same cache, every key under a prefix.
- Try it: `bot.test_db.history_of("22890000000")`; `technas run` and `technas chat` keep the history in `.technas/db.json`.
- A bot deployed before 0.81.0 is deployed again to use `ctx.history`. technas-node 0.63.0 does the same.

## 0.80.0

- Phone calls are a channel: a bot picks up on a real phone number, and the call reaches the same `@bot.on_call_start`,
  `@bot.on_call_speech`, `@bot.on_call_keys` and `@bot.on_call_end`. `Channel.PHONE` is new, and `channel` is new on
  `CallStart`, `CallTurn`, `CallKeys` and `CallEnd`: `Channel.PHONE`, `Channel.TECHNAS_CHAT`, or `Channel.WHATSAPP` (also
  when an older Technas does not say it).
- Nothing to declare: `Bot(channels=[Channel.PHONE])` is refused, and says why. During a phone call nothing can be written
  to the person; `call.sender` is the number in digits, or `tel-anonyme-…` when it is hidden.
- `t.phone.numbers.list()` (`technas.phone`: `Phone`, `Numbers`, `Number`, `NumberMode.SHARED`, `NumberMode.OWN`,
  `PhoneError`) reads the numbers of the account, and `technas phone` prints them. Technas gives a number to an account
  for now: there is no call to ask for one.
- Try it: `bot.test_call_start(channel=Channel.PHONE)` (and `test_call_speech`, `test_call_keys`, `test_call_end`),
  `call_start_event(channel=Channel.PHONE)`. The four `call_*_event` now write `channel` (`whatsapp` by default).
- Nothing changes for WhatsApp calls. technas-node 0.62.0 does the same.

## 0.79.0

- `@bot.on_call_video`: during a VIDEO call, the bot receives an image of the camera of the caller at a regular interval.
  `def watch(image: CallVideo, ctx) -> Optional[Say]`, with `image.data` (the bytes of a JPEG), `image.width`, `image.height`
  and `image.at` (seconds since the call started). A bot can check that a candidate stays in front of the screen during a test.
- `@bot.on_call_video(every=5)`: seconds between two images, from 1 to 60 (5 when you set nothing); a value outside is refused
  when the bot is declared. The manifest lists `call.video`, and carries `camera: {"intervalle_s": n}` only when `every` is set.
- It comes in a video call only, on a channel that carries the camera (Technas Chat today), when the person agreed before the
  call that the bot sees their camera. One image at a time: the next one is skipped while the handler has not returned.
- The handler returns `None` (the usual case), a `Say` or a `str` (the voice says it), or `Say("…").hangup()`. A hand-off, a
  menu, a live talk, a file, a silence or a written message is refused there. Needs `@bot.on_call_speech`, or `calls=Calls.AI`.
- The image is personal data: `repr(image)` never shows it, and `technas run` prints its size and its time, never the image.
- Try it: `bot.test_call_video(jpeg, at=12.5)` returns a `Watched`; `technas run . --call-video face.jpg --video-at 12.5`;
  `call_video_event(jpeg)`; `EventType.CALL_VIDEO`. `technas check` says how often the code sees the camera.
- Nothing changes for a bot without `@bot.on_call_video`. technas-node does not have it yet (`planned` in `capabilities.json`).

## 0.78.1

- `technas handback tc-…` (and `instagram-…`, `messenger-…`, `telegram-…`) gives the conversation back: the command put a
  `+` in front of the id of a person of another channel, and refused it. A phone number is still shown with its `+`.

## 0.78.0

- Technas Chat is a channel: `Channel.TECHNAS_CHAT` in `Bot(…, channels=[…])`, the event `EventType.TECHNAS_CHAT_MESSAGE`
  (`technas_chat.message`). The same `@bot.on_message`, `@bot.on_media`, `@bot.on_choice` and `Reply` answer there.
- A person of Technas Chat is their account: `message.sender` is `tc-` then a UUID, never a phone number, and `message.country`
  is `None`. `technas handback`, `technas profile` and the calls that take a number take this id.
- `technas.channels.SHEETS["technas_chat"]`, the sheet Technas sends with: 4,000 characters a text, 10 buttons, a list of 30,
  a caption of 1,000, no 24-hour window, no status, no calls. `turn.fallbacks` says what a reply loses there.
- Try it: `bot.test_message("menu", channel=Channel.TECHNAS_CHAT)`, `technas run . --message menu --channel technas_chat`,
  `message_event("menu", channel=Channel.TECHNAS_CHAT)`.
- Nothing changes for the other channels. technas-node 0.61.0 does the same.

## 0.77.0

- `Model.CLAUDE_HAIKU_5_5` (the fewest credits) and `Model.CLAUDE_SONNET_5_6`: one exact model by its name, like the others. They think
  before they answer: Technas adds room for it, up to 1,536 tokens on top of `max_tokens`, charged only when used. They ignore `temperature`.
- The other models and their prices do not change. technas-node 0.60.0 does the same.

## 0.76.0

- A constant for every closed list of the SDK, with the same name in technas-node 0.59.0. New ones: `ResponseFormat`, `Role`, `FinishReason`,
  `AudioFormat`, `ErrorCode` (`technas`); `CallEndReason`, `UnknownReason`, `Speaker`, `DecisionKind`, `CardModel`, `CardStyle`, `CardFormat`,
  `CardFamily` (`technas.bot`); `EventType`, `FunctionOutcome`, `Runtime`, `SettingType`, `StarSaleStatus`, `StarSaleHolder`, `ListingSource`,
  `AlertSource` (`technas.functions`); `PaymentStatus` (`technas.pay`); `ActionType` (`technas.whatsapp`); `Direction` (`technas.db`).
- Nothing breaks: a constant is its text, the strings of today are still accepted, and a value this version does not know stays a text.
- Fixed: `str()` of a constant gives its text for all of them. `t.functions.message_price(country=Country.TG)` asked for "Country.TG"; it now asks
  for "TG". `category` also takes its text.
- `Language.FR_MA`. A hosted bot may import `technas.names`.
- The guide, the examples and `technas init` write the constants.

## 0.75.0

- One exact AI model by its name: `Model.CLAUDE_HAIKU_4_5`, `Model.CLAUDE_SONNET_4_6`, `Model.CLAUDE_OPUS_4_7`. It goes through Technas like the
  others, without a provider's key. This model answers, or `AIError` `model_unavailable` (nothing is charged): never another one in its place.
- `Bot(…, sdk=True, model=Model.CLAUDE_SONNET_4_6)`: the model of every `ctx.technas.llm.chat` and `stream` of the bot; `model=` on one call wins. Give a
  `Setting` instead of a name to change it from the Console, without deploying. `ctx.model` reads it. Outside a bot: `Technas(model=…)`.
- `Model.FAST` (still the default), `Model.BALANCED` and `Model.EXPERT` do not change, nor do their prices.

## 0.74.0

- `Say(…).live(instructions, max_seconds=120, goodbye="…")`: the longest a live part of a call lasts. The voice counts from the start of the live
  part (15 to 3600 seconds), says `goodbye` if you give one, then hangs up by itself, without asking your code. Another `.live(…)` or `.end_live()`
  cancels the count. Before, only a reminder could end it: late or lost, the conversation went on.
- `Say(…).hangup()` returned from `@bot.on_due` ends a live part that already used all its tool calls (corrected by Technas, no redeploy).

## 0.73.0

- Account linking, the new rules of Technas, played the same by `bot.test_linking()`: every channel of the account hears that another one joined; a
  channel linked less than 24 hours ago can only remove itself (`LinkAnswer.TOO_RECENT`); « it wasn't me » also removes what came in through
  the channel it cancels, and gives its account back to who had left (`not_me(joined=…)` picks which one).
- A new code also ends the question asked with the previous one; a right code no longer gives the tries back; ordinary messages that look
  like a code no longer use them; a code reads inside a short sentence.
- After 90 days without a word from a channel, its link sleeps: a new code brings it back.
- Nothing to change in a bot: `ctx.account` reads and asks as before.

## 0.72.0

- `technas init my_menu --menu`: a menu to start from, with a sub-menu, a number kept in `ctx.db` and its tests. `--runtime node` writes the same one.
  Alone in a terminal, `technas init` offers it as the third model.

## 0.71.0

- `Menu(…, say_labels=True)` and `CallSettings(spoken=True, say_labels=True)`: the menu of a call invites the caller to SAY the name of a choice
  (« Dites « le bilan », ou faites le 2. »). On the phone "un" is often misheard, a name rarely is. Off by default; the keys and the numbers are
  accepted as before. `MenuPhrases(say_option=…)` writes the invitation your way; ready in French, English, German and Spanish.
- `words` of a choice: « les deux » for the choice 3 no longer collides with the number 2 (corrected by Technas, no redeploy).
- `ctx.db` works in `technas run` and `technas chat`: a database of this machine, kept in `.technas/` from one run to the next
  (`rm .technas/db.*` starts over). Before, a bot that used it crashed there. technas-node shares the same files.
- `technas check` no longer warns about `technas.menus`, `technas.limits`, `technas.credits` and `technas.referral`: they do travel with the bot.
- A `MenuTree` whose `options=…` returns nothing now says what to return.

## 0.70.0

- Account linking, all of it. `ctx.account.manage()` opens the screen of Technas in one line: the linked channels, link another, unlink each.
- `ctx.account.unlink(Channel.TELEGRAM)` removes ANOTHER channel (a lost phone) and `ctx.account.unlink_all()` all the others. Technas asks to confirm, tells the
  channel that left when it still may write there, and the channel where the person writes keeps the account. `unlink()` is unchanged.
- `@bot.on_account_change` hears each conversation that joined or left an account (linked, unlinked, cancelled by « it wasn't me »): update
  your database there. Nothing is sent. `bot.test_account_change(…)` plays one.
- `test_linking` plays it all: `link_another`, `unlink`, `unlink_all`, `step.changes`, `step.channels`. The same 40 cases as technas-node 0.53.0, every direction between
  WhatsApp, Instagram, Messenger and Telegram included.

## 0.69.0

- Take a payment in a bot, the same way on every channel (`technas.sales`). `bot.sell(Product(…))` says what is sold and whether it is digital;
  `ctx.sales.request("exam")` gives the payment allowed where the person writes, or a reason: digital in Telegram Stars on Telegram, refused on
  WhatsApp, Instagram and Messenger; an object or an appointment with Technas Pay everywhere. Technas checks again.
- `@bot.on_paid` runs once per payment in Stars, `@bot.on_refunded` when it is given back. `bot.test_paid` and `bot.test_refunded` play them without money.
- Credits: `Pack(100, cfa=500, stars=77)` sells the pack on Telegram, credited once, taken back once.
- `t.functions.sales`: `get`, `open`, `close`, `history`, `receipt`, `refund`. Off until Technas opens Stars for your account and you
  call `open`. Stars are never counted as euros. The same cases as technas-node 0.52.0.

## 0.68.0

- One person, one account on every channel. `bot.link_accounts()`, then `ctx.account.propose_link()` in an answer: Technas
  sends a code, the person writes it to the same bot on another channel and confirms there; the first channel can cancel for
  24 hours. `ctx.account.linked`, `ctx.account.id` (the same everywhere, a key for your database), `ctx.account.channels`,
  `ctx.account.unlink()`. Your code never sees the link code, nor the number or the id of the other channel.
- Technas opens it bot by bot: until then `ctx.account.available` is False and `propose_link()` answers False.
- Nothing is merged: `ctx.profile`, `ctx.state` and the credits stay those of each channel.
- `bot.test_linking()` plays the whole journey on your machine, refusals included (`technas.linking`), and
  `test_message(…, account=…)`, `Context.local(account=…)` play one turn. The same cases as technas-node 0.51.0.

## 0.67.0

- Nothing is sold on Telegram, which only allows its own Stars for digital goods and closes a bot that takes another
  payment. `bot.test_message(…, channel=Channel.TELEGRAM)` and `test_media` refuse a reply with a payment link (Technas
  Pay, Stripe, SasPay, PayPal.me) and say why. In production Technas hides the link, and `technas logs` says it.
- `ctx.credits` on Telegram: `packs()` is empty, so `packs_reply()` and the answer « not enough credits » offer nothing to
  buy, and `checkout` raises `CreditsError` before any payment is created. Nothing changes on the other channels.

## 0.66.0

- `technas deploy --note "Fixes the price on Mondays"`, `t.functions.deploy(note=…)` and `note` on the `technas_deploy`
  tool: what this version changes, 500 characters at most, for you and your team. `technas versions` and
  `FunctionVersion.note` show it, and so does the Console. A note that is too long is refused before anything is sent.
- Tests before production. `technas deploy --track internal` gives a version to you and your team, `--track external` to
  the people you invite with a link, and production does not move. `technas promote my_bot --from internal` moves the
  same version up, one step at a time. `technas tracks my_bot` shows each version, its testers, the link to share and
  what the testers wrote; `--add NUMBER` adds a tester. Technas opens it bot by bot: until then, `tracks_closed`.
- `ctx.track is Track.INTERNAL`: the code knows which version a person is on. `Context.local(track=…)` for your tests.
- A live Technas key is never given to the code of a test: set the secret `TECHNAS_SECRET_TEST` for `ctx.technas` there.
- `t.functions.tracks`, `promote`, `add_testers`, `deploy(track=…)`, `invoke(track=…)`, `Function.tracks`, and the
  `technas_tracks` and `technas_promote` tools.

## 0.65.1

- Fix: a person who writes on Instagram, Messenger or Telegram no longer gets an invented country. Their id
  (`telegram-22890…`) was read as a phone number. `ctx.user.country` and `Country.from_phone` are now `None` for them;
  `ctx.user.phone` holds the id, stable for this person, usable as a key.

## 0.65.0

- `Reply.sticker(url)`: send a sticker by its `https://` address, a WebP file of 512 × 512, 100 KB at most, 500 KB when it
  moves. No caption: `Reply.text("Bravo !").sticker(url)`. It counts as a file (3 at most in a reply) and leaves as an
  image on Instagram and Messenger (`turn.fallbacks` says so). Opened account by account: elsewhere the person reads the
  fallback of the bot, and `technas logs` says why.
- The channel sheets have a `stickers` line, the same file as technas-node 0.47.0.

## 0.64.0

- `technas.menus`: a menu with sub-menus, declared once, for writing and for calls. `bot.menu(MenuTree("…",
  Option("Nos horaires", hours), Option("Mes commandes", MenuTree("…", …))), calls=True)`: buttons or a list on every
  channel, keys on a call, the way back, the choice announced, a goodbye when nobody answers. An `Option` leads to a
  function of yours or to a sub-menu; `after_silence=4` makes it the choice when nobody answers.
- `CallSettings`: every rule of the call can be changed or turned off (`spoken`, `second_listen`, `silence`,
  `readings`, `repeat`, `back`, `phrases`, `recordings`, `sounds`, `voice_line`). Saying the choice is off by default.
- `technas menus record`: says each menu once in a voice, listens to the file again, and writes `menus.json`, read by
  `Recordings.load(…)`. A menu whose words changed is read by the voice until it is recorded again.
- `Menu(…, silence=20)`, `Menu(…, silence=4, default="1")`, `goodbye=…`, `max_readings=3`, and `CallKeys.silent`:
  counted by Technas from the end of the last reading.
- `MenuPhrases` has `goodbye`, `back` and `back_title`.

## 0.63.1

- Fix: `ctx.credits.checkout` draws a different payment reference for each purchase. Two people buying the same pack in
  the same second received the same payment link. A `reference=` you pass yourself is kept as is.

## 0.63.0

- `t.functions.hand_back`, `t.functions.profiles` and the commands `technas handback` and `technas profile` take the id of
  a person on another channel (`instagram-1784…`, `messenger-…`, `telegram-…`), as `technas handoffs` lists it.

## 0.62.0

- One sheet per channel. `technas.channels.SHEETS` is the file Technas reads when it sends (`channel_sheets.json`):
  the size of a text, buttons, lists, captions, quotes, documents, for WhatsApp, Instagram, Messenger and Telegram.
  `turn.fallbacks` is computed from it; its sentences for Instagram and Messenger do not change.
- `Channel.TELEGRAM`: the private messages of a Telegram bot reach the same `@bot.on_message`, `@bot.on_media` and
  `@bot.on_choice`. `bot.test_message("menu", channel=Channel.TELEGRAM)` and `technas run . --message menu --channel
  telegram` play it here. There: bold and italic are kept, up to 10 choices are buttons under the message, a caption
  stays under the file up to 1,024 characters, no 24-hour window, no `@bot.on_status`, no calls.
- Telegram is not open yet on Technas: a deploy that declares it is refused until it is. Node: planned
  (`bot.channels.telegram` in the capability contract).

## 0.61.0

- `t.social` reads TikTok too: `t.social.account("user-42", SocialProvider.TIKTOK)` has the same four gestures
  (`connect`, `status`, `profile`, `disconnect`). Any TikTok account works, professional or not. A post is a video:
  `post.cover_url` is its cover, `post.caption` its text; TikTok never gives the video file.
- A cover from TikTok expires within hours: copy the image as soon as the profile is read.
- Until TikTok has approved the connection, only the accounts that Technas has declared can connect.

## 0.60.0

- The free trial of a paid bot: `Free.first("message", 20)` makes the first 20 uses of an activity free for each
  person, for good; after them the price applies, and `charge.reply` offers the packs as usual. `Free.daily` and
  `Free.monthly` take `uses=` (`Free.daily("lesson", uses=3)`).
- `ctx.credits.free_left("message")` says how many free uses the person still has, so a bot can announce the end of
  the trial before it comes. `charge.refund()` gives back one free use, as it gives back credits.
- Profiles written before this version keep the free uses they already took.
- Python only: technas-node has no credits module yet.

## 0.59.0

- Connect an Instagram account or a Facebook page to a bot with a link. `t.functions.channels.link("accueil",
  Channel.INSTAGRAM, return_url="https://example.com/connected")` gives a `ChannelLink` (`url`, `expires_in`): the
  owner of the account opens it and accepts on the page of Meta. `t.functions.channels.list("accueil")` lists the
  accounts connected (`ConnectedAccount`). From a terminal: `technas channels connect` and `technas channels list`.
- The return page receives `?channel=…&result=…`: `parse_channel_return(url)` gives `(Channel, ChannelLinkResult)`
  (`CONNECTED`, `REFUSED`, `MISSING_PERMISSION`, `CHOOSE_ONE_PAGE`, `TAKEN`, `ERROR`) and raises on a value it does
  not know.
- Refused before any call: `Channel.WHATSAPP` and `Channel.CALL`, a `return_url` that is not `https://` (`http://`
  for localhost only) or that carries a query or a fragment, an `expires_in` out of 300 to 86,400 seconds. Two errors
  of the server say what to do: `return_url_not_allowed` (add the URL in the Technas Console) and
  `channel_link_unavailable` (not open yet for this channel).
- `@bot.on_channel_connected`: the bot hears that an account was just connected (`ChannelConnected`: `channel`,
  `account_id`, `account_name`). One per bot, it needs `Channel.INSTAGRAM` or `Channel.MESSENGER`, it returns `None`
  and nothing is sent to anyone. `bot.test_channel_connected(…)`, `channel_connected_event(…)` and `technas run .
  --channel-connected instagram` play it here.
- Connecting with a link opens account by account. Until Meta has approved it, only the accounts that
  have a role on the app can accept the link. Node: planned (`bot.channel_connect` in the capability contract).

## 0.58.0

- `t.social`: a person's own Instagram account, read with their agreement. `t.social.account("user-42")` has
  `connect(return_url=…)` (the link where the person agrees), `status()`, `profile(limit=…)` (name, bio, website and
  posts, as objects) and `disconnect()`. `SocialOutcome.of(query)` reads how the person came back; `NotLinked` asks to
  connect again. Read only, and the access token never leaves Technas.
- Switch the service on in the Technas Console (app, API access) and declare your return URL there first.
- On a par with technas-node 0.37.0.

## 0.57.0

- `Persona(…, manner="Icy and polite. A pause before each punchline.")`: the way of speaking on a call, in your own
  words (300 characters), in place of the ready sentence of `warmth`.
- `bot.personas(…, live=True)`: a pick made during a call changes the way of speaking at once. The voice and the
  pace stay those of the start of the call. Off by default: a pick counts from the next call.
- `bot.preload(Preload("memory", by="student"))`: Technas reads the documents of the caller as soon as it answers
  the call (5 at most, 8 KB per collection) and gives them to `@bot.on_call_speech` and `@bot.on_call_keys`.
  `ctx.preloaded("memory")` is the list of `Document`, or None: then read `ctx.db` as before.
- `Menu(…, second_listen=True)`: a short word that matched no choice is transcribed once more, in the language of
  the menu. One more transcription for those words only. Off by default.
- Node: planned.

## 0.56.0

- Instagram and Messenger, with the same code. `Bot("accueil", channels=[Channel.WHATSAPP, Channel.INSTAGRAM,
  Channel.MESSENGER])`: the direct messages of an Instagram account and of a Facebook page reach the same
  `@bot.on_message`, `@bot.on_media` and `@bot.on_choice`, and the same `Reply` answers them. Without `channels`:
  WhatsApp only, as before. Technas opens the two channels account by account.
- What a channel does not have is replaced, never dropped: a list becomes quick replies, a caption a message of its
  own, `*bold*` plain text, a long text several messages, a document Instagram does not take its address.
  `turn.fallbacks` lists what changes for one reply (`bot.test_message("menu", channel=Channel.INSTAGRAM)`), and so
  does `technas run . --message menu --channel instagram`.
- `message.sender` is an id there (`instagram-…`), never a phone number; `message.country` is `None`. No calls,
  no `@bot.on_status` (refused when the bot has no `Channel.WHATSAPP`), no referral link, no `technas handback` nor
  `technas profile` for one person.
- `message_event("menu", channel="instagram")`. Node: planned (`bot.channels` in the capability contract).

## 0.55.0

- Personas: the person picks who talks. `bot.personas(Persona("camille", "Camille", tone="Warm and patient.",
  voice=Voice.CEDAR, pace=0.8, warmth=Warmth.WARM), Persona("max", "Max", tone="Direct."), default="camille")`.
  Technas applies the persona of each person by itself: its tone is added after the instructions (in writing, on a
  call led by our AI, in `Say.live`), its voice, pace and warmth are the voice of the call, chosen when the call is
  answered. No AI call is added.
- `bot.persona_question("…")` offers one button per persona (`persona_<id>`); `ctx.choose_persona(message.choice)`
  keeps the pick in the profile (key `_persona`). On a call: `bot.persona_menu("…").say()` and
  `bot.persona_for_key(entry.keys)`. `ctx.persona` is the id of the person's persona, `bot.persona_of(ctx)` the
  `Persona`; `ctx.persona = None` forgets the pick.
- Node: planned (`bot.personas` in the capability contract).

## 0.54.0

- The sounds of a call, chosen by the bot. `Say("Bonjour, ici Dodokpo.").without_sounds()`, returned by
  `@bot.on_call_start`: this call has no opening jingle and no waiting music, it starts with your sentence, about
  1.5 seconds sooner. Without it, nothing changes.
- A key is confirmed at once: as soon as a key is taken, Technas plays a short sound, before your code is called.
  `Keypad(max_keys=1, sound=KeySound.SOFT)` chooses it: `KeySound.CLICK` (the default), `KeySound.SOFT`,
  `KeySound.RISING`, `KeySound.NONE` (no sound). `Clavier(touches_max=1, son=…)` in French.
- A `Say` keeps every choice along a chain (`.text(…)`, `.play(…)`, `.hangup()`…): each call copies the whole `Say`.
- The menu of a call, as an object: `Menu("Bienvenue.", MenuChoice("1", "le test de niveau"), MenuChoice("3",
  "la conversation en direct", words=("conversation",)), repeat="9", language=Language.FR)`. `MENU.say()` is the
  `Say` that reads it and carries it; `MENU.choice(entry)` gives the choice in `@bot.on_call_keys`.
- While the menu is the last thing the bot said, Technas guarantees every step: the reading stops as soon as a
  choice arrives, the key sound plays, the choice is announced at once ("Choix 3 : la conversation en direct.")
  while your code works, a waiting sentence follows if your code is still working, and a key that is no choice
  reads the menu again without calling your code.
- The caller may SAY the choice: its number ("trois", "three", "drei", "tres", "le trois"), its label or one of
  its `words`. It reaches `@bot.on_call_keys` like the key, with `entry.spoken` true. Anything else said during
  the reading is ignored and the reading goes on. It uses the transcription the call already makes: no cost is
  added. `Menu(…, voice=False)` keeps keys only.
- Ready sentences in French, English, German and Spanish; `phrases=MenuPhrases(option="Pour {label}, fais le
  {key}.")` changes them. `bot.test_call_keys("3", end=KeysEnd.MAX, spoken=True)` plays a choice said aloud.
- `CallUsage`: what the voice of a call has used SO FAR, in `CallTurn.usage`, `CallKeys.usage` (voice 0.3.13 and
  later) and `CallEnd.usage`: `usage.tokens` by kind, `usage.total`, `usage.model`. The difference between two
  events is what the part of the call between them cost (reading a menu, an activity).
- `Voice.CALL` (`Voice.MARIN`), and `Voice.CEDAR`: the voice of the calls, for `t.speech.synthesize`, to record a
  call menu that sounds like the rest of the call.
- A recorded menu: `Menu(…, audio="https://…/menu_fr.mp3")` plays the file instead of having the voice read the
  menu (no AI spent on it). It is played again on each reading, and a key or a choice said aloud stops it. After
  a choice, the waiting sentence comes 0.7 seconds after the announcement if your code is still working.

## 0.53.0

- A conversation report says more about the person, never about the questions: a skill may carry a short comment
  (`skills=[("Grammaire", "A2", "The simple present is still to settle.")]`), `improve="…"` is the area to work on
  and `tips=["…"]` one or two tips. The page that confirms the report keeps none of them.

## 0.52.0

- A CONVERSATION report in PDF: `Reply.report(…, questions=[], conversation=ConversationReport(topic="Restaurant",
  skills=[("Vocabulaire", "B1")], errors=[ConversationError("I am liking the sun", "I like the sun", "A
  preference")], strong_point="Vocabulaire", sentences=21, seconds=600))`. Page 1 is the result card, the next pages
  the topic, the skills and their estimated level, the strong point, the sentences and the length, then each error
  with its better form and why; the end has the same signature, identity line and QR code as a test report. The page
  that confirms it keeps the topic, the skills and the number of errors, never what the person said.

## 0.51.0

- `RecordedPart(wav)` (or `RecordedPart.from_file(path)`) among the `SpokenPart` of `t.speech.synthesize`: a fixed
  recording put in the note as it is, for a proper name the voice cannot say. WAV, mono, 16-bit, 24 kHz, 6 s at most,
  checked before any call (`AIError`). The service brings it to the loudness of the voice around it, with a short
  pause on each side, and does not charge for it. A list of parts holds at least one `SpokenPart`.

## 0.50.0

- What each paid call was for, on the movements of the AI credits in the Console (instead of "AI by the API"):
  `t.llm.chat(..., label="answer correction")`, `t.llm.stream(..., label=…)`, or a block
  `with technas.labelled("oral review", person=…, exchange=…):` that labels every paid call inside it (AI, speech,
  images). Sent in `X-Technas-*` headers, never to the model. A bot run (`Bot.handle`) labels its calls by itself
  with the bot, the person (name, else number, masked by Technas before it is written) and the message; a web app
  with the app and the request.

## 0.49.0

- `t.speech.synthesize(..., language="fr")`: the text is said with that language's accent, and a CEFR level such
  as « B1 » is read as a letter and a number, without a pause.
- A text that mixes languages: `t.speech.synthesize([SpokenPart("Tu as dit :", "fr"), SpokenPart("I went.", "en")])`
  (`from technas.speech import SpokenPart`). The same voice says each part in its own language, and the parts come
  back as ONE audio (mp3, wav or pcm; 40 parts, 4,000 characters in all), charged once per thousand characters.
  Checked before any call (`AIError`). A plain text without `language` is sent as before.

## 0.48.0

- A report line can carry its topic: `ReportQuestion(1, "Écoute", True, 41, topic="Logement")`, in the reader's
  language, 40 characters at most. The report and the verification page show it in a « Thème » column. A topic,
  never the question. Without `topic`, nothing changes on the wire.

## 0.47.0

- The listing of a bot (`technas.listing`): what a bot store shows of it. `bot.listing(Listing(slug=, name=, icon=,
  tagline=Texts(…), description=Texts(…), category=Category.…, publisher=Publisher(…), screenshots=, prices=[Price(…)],
  countries=))`, checked when built (`ListingError`, with `field`), the six languages required. `technas deploy` sends
  it (`fiche` in the manifest); `technas list` shows the `wa.me` link and the QR code of each bot that has one
  (`Function.listing`, `qr_text`). `t.functions.listing.get|put|remove` writes it without deploying. A listing is
  born a draft; nothing in the SDK publishes it. The rules are held equal to the server and to the Node SDK by
  `tests/listing_cases.json`. Without `bot.listing`, nothing changes on the wire.

## 0.46.0

- The test run joined to a card or a report: `Reply.card(..., run=TestRun(...))` and `Reply.report(..., run=...)`
  write `deroule`. `TestRun(mode, questions, total_seconds=None, skills=(), read_receipts=None)`, with
  `TestMode` (`WRITTEN`, `CALL`, `LISTENING`) and `SkillScore(name, correct, asked)`, checked when built
  (`ReplyError`). The verification page shows the mode, the number of questions, the total time, the score per
  skill and whether WhatsApp read receipts were on (time counted from reading when they are, from sending
  otherwise). Never a question or an answer. Without `run`, nothing changes on the wire.

## 0.45.0

- `t.identity`: Technas Identity checks that a name matches an ID document. `t.identity.start(person=,
  declared_name=, return_url=, country=)` returns an `IdentityVerification` (`.url` to send to the person,
  `.expires_at`); `t.identity.status(person=)` an `IdentityStatus` (`.verified`, `.state` as `IdentityState`,
  `.name` read on the document, `.since`, `.document`). Errors: `IdentityNotAvailable`, `NoCreditsForIdentity`,
  `IdentityUnavailable`, `IdentityError`.
- `ctx.identity` in a hosted bot: `start(declared_name)` and `status()` for the person of the turn (Technas knows
  who writes; the code cannot ask about someone else). In tests, `bot.test_identity` (`MemoryIdentity`).
- Verifiable documents: `Reply.card(..., verifiable=True, ui_language=)` adds a QR code to a public page that
  confirms what the card says; the « identity verified » seal and the name read on the document are written by
  Technas, only when Technas Identity verified the person.
- `Reply.report(...)`: a level report as a PDF drawn by Technas. Page 1 the result, then one line per question
  (`ReportQuestion(number, skill, correct, seconds)`: never the question, options, answer or correction), then
  the signature, the identity line and the QR code.

## 0.44.0

- `technas.json` accepts `delai_hors_appel_s` (1 to 30 s): the time of a turn where nobody waits on the line (a
  reminder sent on WhatsApp, a callback, a message). A bot that answers calls keeps `delai_s` (6 s at most) for its
  call turns, its AI steps and the reminders played during a call.

## 0.43.0

- `ctx.db.graph`: a graph per bot, in the same PostgreSQL as `ctx.db.sql`, under the bot's own role (nothing else
  can read it). `merge_node(label, key, **props, inc=)`, `merge_edge(source, type, target, **props, inc=)` (nodes
  created if missing), `delete_node`, `delete_edge`, `node`, `nodes(label, where)`, `neighbors(node, type,
  direction=, depth=, label=)` (nearest first, each `Node` carries its `depth`), `shortest_path(source, target,
  type, max_hops=)` (a `Path` of nodes, `.edges` the link types), `count()`. Depth 6 at most, 1,000 nodes returned,
  100,000 nodes and 500,000 links per bot. In tests, `bot.test_db.graph` runs in memory with the same bounds.

## 0.42.0

- `technas.credits`: credits your bot sells and spends, in a few lines (extracted from Dodokpo). Declare them once,
  `bot.credits(Credits(prices={"lesson": 5, "exam": 60}, packs=[Pack(100, cfa=500, eur=0.99)],
  free=[Free.daily("lesson")], messages={"exam": 84}))`, then in a handler `charge = ctx.credits.charge("exam")`
  BEFORE the activity: a free use if one is left, else the price taken now; not enough credits, `charge.reply` is
  the answer to send (price, balance, "Buy credits" button). `charge.refund()` gives back once.
- Prices change without deploying (setting `credits_prix`: `"lesson=5 exam=60"`). With `messages=…` (the bubbles an
  activity sends), the price is raised in the person's country to cover them at Technas's rate card (Meta × 2);
  `pays=non` turns it off; 0 stays free. `Free.once` (optionally `per=` a key), `Free.daily`, `Free.monthly`.
- Packs: CFA francs in the CFA zone, euros elsewhere; `ctx.credits.packs_reply()`, `checkout(pack, pay=…,
  customer=…)` (a Technas Pay link), `settle(reference, status, amount, currency)` credits ONCE at the amount asked.
  `grant(credits, reason, reference)` once per reference. A validity (365 days after the last purchase by default).
  Sentences in French, English, Spanish and German. The balance lives in the profile (key `_cr`).
- `technas/credits.py` travels with the bot only when its code imports `technas.credits`.
- `ctx.db` has three kinds, one token per run: `ctx.db.document` (the documents of before; `ctx.db.collection(…)`
  still works), `ctx.db.cache` (`Cache`: fast key → value, everything expires: `get`, `set(…, ttl=, only_if_absent=)`,
  `delete`, `incr`, `lock`, `unlock`, `ttl`; 64 KB a value, 10,000 live keys, 30 days at most) and `ctx.db.sql`
  (`Sql`: PostgreSQL of the bot, its own schema and role: `query(sql, **params)` returns `Rows` (dicts, `.columns`,
  `.truncated`, `.first()`, `.scalar()`), `execute(…)` returns the rows changed, `transaction()` (`Transaction`, all
  or nothing, 50 statements), `tables()`; values in parameters `:name`, one statement per call, 2 s and 1,000 rows at
  most, space and queries per day counted on the account and shown in the Console). Opened account by account.
  In tests, `bot.test_db.cache` and `bot.test_db.sql` (SQLite) follow the same limits; their code stays out of the
  deployed archive.
- `ctx.db` and bot files send a `User-Agent` (the edge refused calls without one).

## 0.41.0

- `t.images`: generate images, paid in the same AI credits as `t.llm`. `t.images.generate(prompt, width=, height=,
  steps=, seed=)` returns an `Image` (`url` that expires within minutes, `save(path)`, `download()`,
  `credits_charged`); `t.images.providers()` says which providers your environment may use. Today the only one is
  `ImageProvider.FLUX` (FLUX.1 [schnell], on Technas' own graphics card), open by default; other providers will be
  added to the same list, off until the environment opens them in the Technas Console. Describe what you want to
  see: a negative instruction makes the thing appear, and FLUX renders text and hands poorly.
- `Limit.IMAGES_PER_DAY` and `Limit.IMAGES_CONCURRENT`, raised as `LimitReached`.

## 0.40.0

- `Bubbles.JOINED`: the texts of a reply go INSIDE the bubble of the buttons (or of the link) that follows, instead of
  a bubble of their own. Meta bills every bubble: `Reply.text("Bravo !").choices("Question 2 ?", a="A", b="B")` is
  two bubbles with `Bubbles.SEPARATE` (the default, as before) and one with `Bubbles.JOINED`, with the same words.
  Choose it once for the bot (`Bot(…, bubbles=Bubbles.JOINED)`), for one run (`ctx.bubbles = …`, e.g. from a
  setting, to change it without redeploying) or for one reply (`reply.with_bubbles(…)`): the reply wins over the
  run, the run over the bot. Never lost: when the whole does not fit in one bubble (1,000 characters), or before an
  audio, a card or a file that already has a caption, Technas sends separate bubbles and its log says so. An image,
  a video or a document without a caption takes the texts as its caption.
- `turn.bubbles_sent` and `technas.bot.bubbles_sent(wire)`: how many bubbles an answer makes, counted the way
  Technas sends it (all the texts of a reply already go in ONE bubble), to compare both ways in your tests.

## 0.39.0

- `Say("…").live(instructions, tools=[…])`: from this turn on, the voice leads the call ON ITS OWN, a real-time
  conversation without the wait of a code turn (measured: an answer in about half a second, 5 to 12 seconds
  before). Returned from `@bot.on_call_speech` or `@bot.on_call_keys`, during a call that started with your code.
  `instructions` (4,000 characters at most) are added to the rules of Technas; `tools` are the `@bot.tool`
  functions the voice may call to read your data (all of them when left out). `Say("…").end_live()` gives the
  call back to your code; the keypad always reaches `@bot.on_call_keys`. When the account cannot pay for the
  voice, the request is ignored and `@bot.on_call_speech` is called as before.

## 0.38.1

- `PerUser(messages=…, per=…, adjustable=False)` (`ParPersonne(…, reglable=False)`): a limit of messages fixed in
  the code, without a setting. It takes none of the 20 settings of the bot, so a bot that already declares 20 can
  still declare its limits of the day and of the month.

## 0.38.0

- Limits of calls, as for messages: `bot.limits(PerUser(calls=3, per=Period.DAY), PerUser(call_minutes=60, per=Period.MONTH),
  PerBot(call_minutes=2000, per=Period.MONTH), MaxCallDuration(minutes=10), call_alerts=[LimitAlert.percent(80)],
  call_message=LimitMessage("… {reprise}"))`. You lower the caps of Technas (`technas.limits.MAX_CALLS`), never raise them.
  In French: `ParPersonne`, `ParBot`, `Periode`, `DureeMaxDAppel`, `AlerteDeLimite`, `bot.limites(…, alertes_d_appel=, message_d_appel=)`.
- A text per language of the person at a limit: `LimitMessage.per_language({Language.FR: "…", Language.EN: "…"},
  default=None, times=1)` (`MessageDeLimite.par_langue({Langue.FR: "…"}, defaut=None, fois=1)`), for `message=` and
  `call_message=` only (`abuse_message=` and the message of a refused country refuse it). Keys: `Language.FR`, `EN`,
  `DE`, `ES`, `PT`, `IT`. `LimitMessage("…")` is unchanged: it is said as written to everyone, only `{reprise}` is
  translated. `message.text_for(Language.DE)` reads the text of a language; `Langue` is `Language` in French.
- `@bot.on_limit` also receives a call refused: `hit.channel` (`Channel.CALL`), `hit.scope` (`LimitScope.USER` / `BOT`,
  `Portee`), `hit.calls`, `hit.call_minutes`, `hit.messages`, `hit.call_id`. Nothing changes for messages.
- `@bot.on_limit_near` (`@bot.on_limite_proche`) receives a `LimitNear` at each alert (`limit`, `percent`, `used`,
  `remaining`, `resets_at`, `channel`, `scope`); it needs at least one alert.
- `ctx.limits.grant(person, calls=…)`, `call_minutes=…`, `unlimited_calls=…`, `revoke_calls=True` (`ctx.limits.revoke_calls`).
- `bot.countries(MaxPricePerMinute(eur=0.08))` (`PrixMaxParMinute(euros=…)`): the calls of a country whose minute costs more are refused.
- Tests on your machine: `bot.test_call_limit(…)` and `bot.test_limit_near(…)`.
- `technas check` and `technas deploy` accept the `limites_d_appel` key and the `limit.near` event.

## 0.37.2

- `technas check` and `technas deploy` accept every key `manifest()` writes: `parrainage` (0.37.0), `mot_anti_abus`,
  `pays` and `regroupement` were written, then refused. A test now reads the manifest code and fails on an unknown key.

## 0.37.1

- `technas check` and `technas deploy` accept the `clavier` key that `bot.keypad(Keypad(max_keys=1))` writes in the
  manifest (0.35.0 wrote it, then refused it: a bot with a keypad could not be deployed).

## 0.37.0

- `bot.referral(Referral(reward="one free lesson", when=Milestone("test_done"), cap=PerMonth(5)))`
  (`bot.parrainage(Parrainage(...))`, `Jalon`, `ParMois`, `@bot.on_recompense_de_parrainage`): each person has their
  own link, `ctx.referral.link()` (the code rides in the pre-filled WhatsApp text, the friend types nothing). When the
  friend reaches the milestone (`ctx.referral.reach(...)`), `@bot.on_referral_reward` runs once for each of them with a
  `ReferralReward` (`role`, `capped`, `can_reply`) and its reply is their message. No self-referral, no loop between
  two people; over the cap of the month only the friend is rewarded. Packed with the bot as `technas/referral.py`.

## 0.36.0

- `Country.from_phone("+22890000000")` is `Country.TG` (`Pays.depuis_le_numero`), read with the table of the prices;
  `Country.BR.name_in(Language.FR)` (`nom_en`), `.timezones` (`fuseaux`, `Timezone` constants), `.calling_code` (`indicatif`).
  `+1` numbers are read by area code: Canada, the Dominican Republic, Jamaica, Puerto Rico, else the United States.
- `ctx.user` (`ctx.utilisateur`): `User(phone, country)` of the person who wrote, `None` when nobody did.
- A refused country gets an apology naming it in the person's language, once a day, at the price of that country:
  `bot.countries(…, refusal_message=CountryMessage("…{country}…", times=1))`, `CountryMessage.silent()`;
  `bot.pays(…, message_de_refus=MessageDePays("…{pays}…"))`, `MessageDePays.silence()`; also `t.functions.set_countries`.

## 0.35.0

- `bot.keypad(Keypad(max_keys=1))` (`bot.clavier(Clavier(touches_max=1))`): during a call, a keypad entry reaches
  `@bot.on_call_keys` as soon as that many keys are typed, without 3 seconds of silence or `#`. A menu or a quiz
  answered with one key: the answer counts at once. From 1 to 32; without the call, nothing changes.

## 0.34.0

- Bursts grouped by Technas: three bubbles or five forwarded photos reach `@bot.on_message` once, after 2.5 s of calm.
  `Message.texts` (every text, in order) and `Message.medias` (every file); a message alone is unchanged.
  `bot.group_bursts(BurstGrouping(wait_s=3))` (`bot.regrouper(Regroupement(attente_s=3))`), 0 to 5 seconds.
- The anti-abuse cap of Technas only stops robots now (more than 30 messages in 10 seconds).

## 0.33.0

- `bot.countries(Allowed(...) | Blocked(...), MaxPricePerMessage(eur=...), message=LimitMessage(...))` (`bot.pays`, `Autorises`, `Interdits`, `PrixMaxParMessage`), `Country` / `Pays`; `t.functions.set_countries` and `t.functions.countries` (`CountryRules`).
- `bot.limits(abuse_message=LimitMessage("..."))` (`message_anti_abus=`): your text at the anti-abuse cap, once a day.
- `{reprise}` in a text: the local time the conversation starts again; `PersonLimitReached.reprise_locale()` / `local_resume()`.

## 0.32.0

- L'enveloppe passe au prix PAR PAYS : 20 messages par mois inclus, plafond du jour 20 (réglable) ; au-delà, chaque
  message débite les crédits du compte au tarif Meta du pays du destinataire × 2, selon sa catégorie.
  `t.functions.message_price(country="TG")` (ou `number=`, `category=MessageCategory.…`) rend un `MessagePrice` ;
  `message_prices()` la grille entière (`RateCard`). Les zones et les paquets sont retirés (`buy_pack` lève `gone`).
- Seuils d'alerte typés : `@bot.on_envelope(Threshold.percent(20), Threshold.messages(100))` reçoit un
  `EnvelopeAlert`, une fois par seuil et par mois (et de nouveau après une recharge) ; `t.functions.set_alerts(…)`
  pour ceux de la Console. En français : `Seuil.pourcentage(20)`.
- Recharge automatique : `t.functions.set_auto_top_up(AutoTopUp(threshold=…, amount_eur=…, monthly_cap_eur=…))`
  (`RechargeAuto(seuil=…, montant=…, plafond_par_mois=…)`), plafond du mois obligatoire, carte gardée par Stripe ou
  demande à valider en mobile money.
- Texte de limite sans fonction : `bot.limits(PerUser(…), message=LimitMessage("…", times=1))`
  (`MessageDeLimite("…", fois=1)`) ; `@bot.on_limit` passe en premier.
- Numéro propre : `envelope().own_number` (5 € par mois + 0,50 € les 1 000 messages).

## 0.31.0

- L'enveloppe passe à 500 messages par mois inclus (plafond du jour : 50, un dixième, réglable).
- Paquets de 10 000 par zone de destinataires, comme Meta (`Zone.AFRICA`, `NIGERIA`, `EUROPE`, `OTHER`, `OWN_NUMBER`) :
  `t.functions.buy_pack(zone, reference)` les paie avec les crédits du compte ; `envelope().packs.by_zone` et
  `.price_eur` donnent le solde et le prix de chaque zone (66,03 €, 112,03 €, 496,03 €, 128,03 €, 0,034 € à ce jour).

## 0.30.0

- L'enveloppe de messages du compte : 5 000 messages par mois inclus, puis le solde des paquets de 10 000 achetés
  dans la Console ; un plafond du jour (un dixième du mois par défaut) pour qu'un bot piraté ne vide pas tout en une
  nuit. `t.functions.envelope()` rend une `Envelope` (`.day`, `.month` : `used`, `cap`, `remaining` ; `.included`,
  `.from_packs`, `.packs.balance`) ; `t.functions.set_daily_cap(n)` règle le plafond du jour (`None` : le défaut).
  Enveloppe vide : les bots ne sont pas appelés, chaque personne reçoit une phrase courte une fois, avis à 80 % et
  100 % (e-mail, Console, WhatsApp) ; `technas logs` l'écrit (`limit.reached`, issue `enveloppe_du_compte`).

## 0.29.1

- `technas check`, `technas run` et `technas deploy` acceptent un bot à tâches planifiées : la lecture locale du
  manifeste connaît `schedule.run` et `planifiees` (elle les refusait en 0.29.0). `technas run --schedule <tâche>`
  joue une tâche ici.

## 0.29.0

- Tâches planifiées : `@bot.on_schedule(Schedule.daily(at=time(8), timezone=Timezone.AFRICA_LOME))` au-dessus d'une
  fonction qui reçoit un `ScheduledRun` (`.name`, `.scheduled`, `.late`, `.retry`, `.id`). Plannings :
  `Schedule.daily`, `.weekly(Weekday.MONDAY, …)`, `.monthly`, `.hourly`, `.cron("0 8 * * 1-5")`. Technas joue chaque
  exécution une fois, la rejoue deux fois après un échec, et l'écrit dans `technas logs`.
- `ctx.send(numero, reply)` dans une tâche planifiée : ne part que vers une personne dont la fenêtre de 24 h de
  WhatsApp est ouverte avec ce compte (50 personnes par exécution). `Limit.SCHEDULED_SENDS_PER_RUN`.
- `bot.test_schedule(…)`, `technas invoke <bot> --schedule <tâche>`.

## 0.28.0

- Vos limites de messages par personne, pour refacturer vos clients : `bot.limits(PerUser(messages=50, per=Period.DAY),
  PerUser(messages=1000, per=Period.MONTH))`. Chaque limite est un réglage (`messages_per_day`, `messages_per_month`),
  changé par `technas settings set` sans redéployer.
- `@bot.on_limit` reçoit un `PersonLimitReached` (un `technas.LimitReached` : `limit`, `value`, `period`, plus `count`,
  `resets_at`, `first`, `message`, `sender`) et rend un `Reply` (lien Technas Pay, boutons) ou `None`. Sans lui, une
  phrase par défaut traduite, une fois par période.
- `ctx.limits.grant(person, messages=…)`, `grant(person, unlimited=True)`, `revoke(person)` : lever la limite pour une
  personne. `ctx.limits.usage(Period.DAY)` rend un `Usage` (`used`, `limit`, `remaining`, `resets_at`).
  `bot.test_limit(…)` rend un `LimitTurn`.
- `Limit.ACCOUNT_MESSAGES_PER_DAY` / `_PER_MONTH` (l'enveloppe du compte, Console › Limites) et
  `Limit.BOT_MESSAGES_PER_USER_DAY` / `_MONTH`.
- `technas.limits` voyage avec le module léger du bot (`technas/limits.py` dans l'archive).

## 0.27.0

- Une limite atteinte est une erreur typée, quel que soit le produit : `technas.LimitReached`, avec `limit` (une
  constante `technas.Limit`, les codes de la Console › Développeurs › Limites, comme `Limit.SANDBOX_REQUESTS_PER_DAY`),
  `value`, `period` (`technas.Period`) et `retry_after` (secondes, lues dans `Retry-After` ou dans la réponse).
- C'est aussi l'erreur de son produit : `PayLimitReached` est une `TechnasPayError`, `WhatsAppLimitReached` une
  `WhatsAppError`, `FunctionsLimitReached` une `FunctionsError`, `AILimitReached` une `AIError` : le code qui les
  attrape déjà continue de marcher.

## 0.26.0

- `Team` prend deux contacts : `Team(email=…, whatsapp="+228…", notify=Notify.BOTH)`. Un seul suffit, au moins un est
  requis ; le numéro est vérifié à la construction (chiffres, 8 à 15, `+` facultatif). `Notify.BOTH` (par défaut :
  les deux moyens) ou `Notify.FIRST` (WhatsApp d'abord, sinon l'e-mail). WhatsApp ne part que si la fenêtre de 24 h
  est ouverte entre le numéro de l'équipe et la ligne du bot.
- `Team(…, silence=timedelta(minutes=30))` : la durée du silence du bot après un renvoi, un `datetime.timedelta` de 0
  à 24 h à la minute près (2 h par défaut ; `timedelta(0)` : jamais de silence). Juste après un renvoi, la personne
  reçoit un bouton « Continuer ici » qui rend la main au bot.
- Manifeste `equipe` : `{"email"?, "whatsapp"?, "avis"?, "silence_min"?}` ; l'ancienne forme `{"email"}` reste valable.
- Sans `team`, le titulaire du compte Console est prévenu par e-mail ; personne de joignable : pas de renvoi, le bot
  ne se tait pas. La ligne `team` de `check` et `deploy` le dit, avec WhatsApp, `both`/`first` et le silence.

## 0.25.1

- Choix tapé : « 2 » tapé seul (ou « style 2 », « le 2 ») vaut le SEUL titre qui s'ouvre par ce numéro exact
  (« 2 · Sobre noir », « 2) … », « 2 - … », « 2. … ») ; « 1 » ne vaut ni « 10 » ni « 12 », deux titres au même numéro
  ou une option de paiement ne valent rien. Chaque titre se lit seul : une liste peut finir par une option sans numéro.
  Le nom sans son numéro vaut aussi (« sobre noir »). Même règle que le hub.

## 0.25.0

- Un choix TAPÉ vaut le clic, comme sur WhatsApp : la personne écrit « changer langue » sous le bouton « Changer de
  langue » ; Technas le rapproche, sans IA, des derniers boutons ou de la dernière liste envoyés, et le bot reçoit le
  clic (même `message.choice`, `message.text` = le titre) avec ce qui a été écrit dans `message.choice_typed`
  (`None` pour un vrai clic et pour tout autre message). Jamais rapproché : un long texte, une négation, deux options
  aussi proches, un choix de paiement ou d'achat sauf titre écrit exactement.
- `Reply.choices(…, free_text=True)` : une question à réponse libre (conversation, dictée), rien de ce qui est écrit
  n'est pris pour un de ses boutons ; `reply.free_text` le relit. Sur le fil : `"libre": true` sur l'action `choix`.
- `technas chat` applique la même règle ; `bot.test_message(text, after=turn)` aussi ;
  `message_event(…, choice_typed=…)` pour `invoke`. La règle et sa table de cas sont celles du hub, recopiées
  (`technas/_typed_choice.py`, `tests/typed_choice_cases.json`).

## 0.23.0

- Page publique d'une carte partagée : `ctx.preuves.publier(carte, consentement=True) -> str` rend tout de suite
  l'adresse `https://bot.technas.fr/r/<jeton>` (jeton de 128 bits préparé par Technas dans l'événement, réclamé
  par la réponse : aucun appel réseau). `consentement` est obligatoire et doit valoir exactement `True`, sinon
  `ProofError` et rien n'est publié. Familles `niveau` et `resultat` seulement, deux pages au plus par réponse ; le
  prénom seul voyage (premier mot du nom), jamais la légende.
- `ctx.preuves.retirer(jeton)` (le jeton ou l'adresse entière) : `True` si la page de cette personne est retirée ou
  l'était déjà, `False` pour un jeton inconnu ou la page d'une autre personne.
- `ctx.preuves` est ABSENT là où Technas ne l'offre pas (compte non ouvert, pages éteintes, autre événement qu'un
  message écrit) : `getattr(ctx, "preuves", None)`. Essais : `bot.test_message(…, proofs=True)`,
  `Context.local(proofs=True)` ; ce qui est publié se lit dans `turn.wire["preuves"]`.
- Sur le fil : `proofs: {"offers": [{"token", "url"}], "mine": [jetons]}` dans l'événement ; `preuves: [{"jeton",
  "carte", "consentement": true}]` et `preuves_retirees: [jetons]` dans la réponse.

## 0.22.0

- Cartes à partager : la famille `resultat` (un quiz, une séance). Elle seule prend `overline` (30 signes, à la
  place de « RÉSULTAT »), `footer` (`None` : « niveau estimé » ; `""` : la date seule ; sinon 40 signes) et `note`
  (60 signes). Toute autre famille les refuse (`ReplyError`) : une carte de niveau garde « niveau estimé ».
- Aucun texte d'une carte, légende comprise, ne dit « certifié », « diplôme » ni « TOEIC » (sans casse ni accents).
- Sur le fil, l'action `carte` porte `surtitre`, `mention` et `note`.

## 0.21.0

- L'appel sans modèle de voix : `Say.silence()`, `Say.silence(wait=…)` (1 à 900 s, sans ligne) et `Say(…).without_voice_line()`.

## 0.20.0

- `ctx.db` : les documents d'un bot, tenus par Technas.
