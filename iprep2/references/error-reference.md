# Error reference

Every failure the instrument reports carries an `error_code`. This is what each
one means and what to do about it.

Every error response has the same shape, whatever the endpoint, the status or
the failure, including a path nothing is served at and a fault of the
instrument's own: `status` is `error`, and `data` holds the error, `code` its
HTTP status.

```json
{"status": "error", "data": {"code": 404, "message": "No endpoint is served at this path.", "error_code": "REQUEST.ROUTE_NOT_FOUND", "domain": "request"}}
```

The examples below show `data`.

Branch on `error_code`, or on one of the codes in `inherits` to handle a whole
family the same way. **Do not parse `message`** — it is written for a person
reading a log, and it changes.

```json
{
  "code": 422,
  "message": "Transfer aspiration volume 206 uL (200 uL liquid + 6 uL air gap) exceeds tip capacity 200 uL on channel 3.",
  "error_code": "CAPACITY.EXCEEDED",
  "domain": "capacity",
  "quantity": "volume_ul",
  "requested": 206.0,
  "available": 200.0,
  "channel": 3
}
```

Beyond `code`, `message`, `error_code` and `domain`, the fields depend on the
code. Tolerate fields you do not recognise, and tolerate codes you do not
recognise: new ones are added, and an unfamiliar code is not a reason to reject
a response.

**Errors report what happened, not what to do next.** There is no `retriable`
flag, because whether retrying is safe depends on what you were doing and what
else is on the deck — facts the instrument does not have. A tip lost during
pickup is the clearest case: the instrument knows the tip is not on the channel,
and cannot know whether it fell somewhere that now obstructs a move.

## Codes

### Your request

| Code | Status | What it means | What to do |
| --- | --- | --- | --- |
| `VALIDATION.*` | 400 | The request does not satisfy the schema. `field` names the first problem; `detail.errors` lists every one. | Fix the request. The same request will always be rejected the same way. |
| `REQUEST.ROUTE_NOT_FOUND` | 404 | No endpoint is served at the path, under any method: a misspelled path, or an endpoint this instrument's version does not have. | Check the path against the API reference for the instrument's `api_version` on `GET /system/info`. Distinct from `RESOURCE.NOT_FOUND`, where the endpoint exists and what it names does not. |
| `REQUEST.METHOD_NOT_ALLOWED` | 405 | The path is served, but not with this method. `allowed` lists the methods it takes, as the `Allow` header does. | Use one of `allowed`. |
| `REQUEST.API_VERSION_NOT_SUPPORTED` | 404 | The path names an API version, the `v2` of `/api/v2/...`, that this instrument does not serve. `supported` lists the ones it does. | Use a version in `supported`. |
| `REQUEST.BODY_TOO_LARGE` | 413 | The request body is larger than the endpoint accepts, and `limit_bytes` is the most it does: the instrument's limit for a JSON body, or, for an offline update artifact, the room it has for one, which `GET /updates/offline/preflight` reports as `max_upload_bytes`. Nothing was done. | Send a smaller body. For an artifact, free space first, or check that it is the right file. |

The specific codes, all prefixed `VALIDATION.`:

- **Shape** — `MISSING_FIELD`, `UNKNOWN_FIELD`, `TYPE_ERROR`, `NOT_ONE_OF`,
  `OUT_OF_RANGE`, `LENGTH_MISMATCH`, `EMPTY_LIST`, `EMPTY_MAPPING`,
  `NON_FINITE_NUMBER`, `MALFORMED`.
- **Combination** — `NOT_APPLICABLE`, for a value that is valid alone but not
  with the others sent. Also a liquid presence check or a pressure profile in
  a dry run: a dry run reads no sensors, so it has nothing to answer them
  with. That covers a presence check asked for by an aspirate, a transfer or a
  multidispense (`z_target` or `aspirate_z_target` with `type: presence`),
  which `field` names; a presence check or pressure profile called for itself
  has no `field`. Nothing has moved. A script can skip the step when
  `instrument.run.is_dry_run` is true.
- **Channels** — `INVALID_CHANNEL_NUMBER` (channel numbers are 1-based),
  `CHANNEL_NOT_ATTACHED` (a real number this instrument does not have),
  `DUPLICATE_CHANNEL`.
- **Motion** — `UNKNOWN_AXIS`, `SPEED_OUT_OF_RANGE`, `TARGET_OUT_OF_RANGE`,
  `STEP_EXCEEDS_MAX`, `MISSING_POSITION`.
- **Labware** — `COMPONENT_DEPTH_UNAVAILABLE`, when a component's definition
  gives neither `depth` nor `length`.

Match the `VALIDATION.` prefix if you treat them alike.

The `REQUEST.` codes are about the request as a whole rather than its fields,
and the instrument answers them before any endpoint sees the request. So any
request can be refused with them, and they are not listed against each
endpoint below. The one exception is `REQUEST.BODY_TOO_LARGE` from
`POST /updates/offline/artifacts`, whose limit is its own.

A WebSocket endpoint, `GET /ws/events` or `GET /ws/pressure`, asked with
anything but a WebSocket handshake is refused with `VALIDATION.MALFORMED`.

`UNKNOWN_FIELD` is worth handling deliberately: every request schema sets
`additionalProperties: false`, so a misspelled optional parameter is rejected
rather than ignored. That is intentional — a silently-dropped `voluem` would
have run the command on defaults. The exceptions are the few objects a schema
describes as free-form, such as a labware definition's `geometry` and `data`,
whose other fields are accepted and returned unchanged.

An operation that takes no body, such as `DELETE /deck/labware` or
`POST /runs/{run_id}/pause`, refuses one the same way: any field in it is
`UNKNOWN_FIELD`, and a body that is not a JSON object `MALFORMED`. No body, or
an empty object `{}`, is accepted. Send nothing rather than a field meant to
narrow the action; the operation never read one.

A protocol script is held to the same rule. A pipetting method refuses an
option dict — `aspirate_z_target`, `tracking`, `mix`, `dispense_touch_off` or
`touch_off` — with a key it does not take, with `field` naming the key, such as
`aspirate_z_target.max_travel`. Nothing has moved.

A liquid class holds only how its liquid is handled: rates, blowouts, the
travel air gap, the retract after aspirating, the settle delays after an
aspirate and a dispense, and whether it wants a touch-off or a tracked
aspirate. It refuses anything else as `UNKNOWN_FIELD`, over
`POST` and `PUT /liquid-classes` and in a script alike. That includes settings
a pipetting method does take: a volume, a Z target, a deadspace,
`to_safe_height`, a touch-off's side or offsets, a mix's volume or cycles, and
a tip or LLD policy. `field` names the key, such as
`parameters.dispense_z_target` over the API. Give those to the operation
instead.

A liquid-level detection profile of a liquid class is held the same way. It
takes the detection mode, the search speed, the timeout and the pressure
search's plunger velocity. `retry_count` is the operation's, given with its
own detection settings, and a profile that names it is refused as
`UNKNOWN_FIELD`, with `field` such as `lld_profiles.plld.retry_count`.

`POST /updates/offline/reboot` checks its body against the schema before it
looks at the confirmation, so a `confirm` that is not a string is
`VALIDATION.TYPE_ERROR` rather than a request to confirm. A confirmation that
is missing, from both the query and the body, is `VALIDATION.MISSING_FIELD`,
and one that is not `reboot` is `VALIDATION.NOT_ONE_OF`, each with `field`
`confirm`.

An offline update upload is checked the same way: a request that is not
`multipart/form-data`, or a `sha256` that is not 64 hexadecimal characters, is
`VALIDATION.MALFORMED`, and one with no `artifact` part is
`VALIDATION.MISSING_FIELD`. An install whose `update_id` is not one an upload
returned is `VALIDATION.MALFORMED`, with `field` `update_id`.

### Access keys

An instrument ships open and checks no key. Once a client has paired with it,
it is locked, and every request needs a paired key as `Authorization: Bearer
<key>`, except `GET /health`, `GET /access`, `POST /access/keys` and
`GET /system/identity`. Only the button on the instrument pairs a client. See
`GET /access`.

| Code | Status | What it means | What to do |
| --- | --- | --- | --- |
| `ACCESS.KEY_REQUIRED` | 401 | The instrument is locked and the request has no access key. | Pair with the instrument: hold its button for 3 s, then `POST /access/keys` within the window. Send the key on every request. |
| `ACCESS.KEY_NOT_RECOGNISED` | 401 | The request has an access key that is not paired with this instrument. Either it was revoked, or it belongs to another instrument. It does not say which, or whether the key was ever paired. | Pair again. If this client should not have been unpaired, another client holding a key revoked it: `GET /access/keys` lists the keys by label. |
| `ACCESS.PAIRING_CLOSED` | 409 | `POST /access/keys` was asked with no pairing window open. Either the button has not been held for 3 s, the 60 s window has run out, or another client was issued the one key the window allows. | Hold the button for 3 s and ask again. If another client took the window, pair, then revoke its key by label if it should not have one. |

### The instrument or the deck

| Code | Status | What it means | What to do |
| --- | --- | --- | --- |
| `INSTRUMENT.BUSY` | 409 | Another operation holds the instrument. `owner` says what, the same value `GET /system/readiness` reports: `run_script` for a script started through `POST /script/run`, `startup` while the instrument is still bringing its hardware up. | Wait and retry. Temporal, not a fault. Poll `GET /system/readiness` until `busy` is false rather than retrying blind. |
| `DECK.NOT_CONFIGURED` | 409 | The request is fine; the deck cannot serve it. A zone the deck does not have, a zone with no labware, a zone whose labware is not a tip rack when the request is about tips (`missing: tip_rack`), a component the labware does not define, geometry a liquid class or a mix dispense below the mix height needs and the definition omits, a tip with no length to pick up (`missing: geometry.length`), a tip with no usable capacity to pick up or to choose by volume (`missing: data.maxCapacity`; a pickup needs a finite number above 0), a tip with no `data.tipType` of `clear` or `conductive`, or no `data.filtered` of true or false, to pick up (`missing: data.tipType`, `missing: data.filtered`), since a tip's type is what its calibration is looked up by, or a tip being returned to the rack position it was picked up from when that position is no longer on the deck. `zone`, `component` and `missing` say which. | Check the zone name against the deck, assign the labware, or fix the definition. Retrying unchanged will fail identically. |
| `CALIBRATION.Z_HOME_DELTA_OUT_OF_RANGE` | 409 | A Z axis's home normalisation delta, measured for this instrument and applied after every home, is beyond the limit a home will apply. `PUT /calibration/z-home-normalisation` and `POST /calibration/z-home-normalisation/measure` return it, naming the axis, the value and the limit, before anything is written. A stored delta beyond the limit is found as the instrument starts instead: it reports `calibration` in `startup.failed` on `GET /system/readiness` and `GET /system/status` and `error` on `GET /health`, and does not home. A delta beyond the limit is never clamped or skipped. | From a measurement, check that every measured nozzle was on the same surface, and measure again. From a `PUT`, correct the value. Found at startup, nothing over the API clears it, since no calibration is written while the stored file is refused: have the stored delta corrected and restart. |
| `RESOURCE.NOT_FOUND` | 404 | A named protocol, protocol version, run, script, artifact, intervention, liquid class or offline update artifact does not exist. `resource` and `identifier` say which: a version the protocol does not have is `resource: protocol_version`, with the version as `identifier`. | Check the identifier. Distinct from a validation failure: the request was well formed. |
| `RESOURCE.WRONG_STATE` | 409 | The resource exists and is not in a state that allows this — pausing a finished run or script, pausing or resuming a run or script that is aborting, pausing or aborting a script that belongs to a run, deleting a run that has not finished, deleting a script that belongs to a run, deleting a protocol while a script of one of its runs is still finishing, or one something still references, or resolving an intervention on a run that is no longer waiting for one, or one already resolved, or replacing or deleting a liquid class that ships with the instrument (`state: built_in`), or assigning an identity or clearing factory data once the instrument has left factory setup (`resource: lifecycle`, `state` its lifecycle state), or leaving factory setup while access is not Open (`resource: access`, `state` `locked` or `pairing`, or null if the instrument cannot tell), or clearing factory data while the database reported a problem at startup (`resource: database`, `state: failed`). `resource: lifecycle` with `state` null means the lifecycle state could not be read at startup. `resource`, `identifier` and `state` say which, and what state it is in. | Look at the resource. Unlike `INSTRUMENT.BUSY`, retrying unchanged does not help until the resource itself changes: a run can be deleted once it has finished, and a run's scripts are paused, aborted and deleted with the run, not one by one. A built-in liquid class never changes through the API; create a user class under a new id instead. An identity is assigned, and factory data cleared, in the factory only. To leave factory setup, open a Locked instrument by holding its pairing button for 10 s, which removes every key, or wait for a pairing window to close. A lifecycle state that could not be read, or a database that reported a problem at startup, needs the instrument looked at: `GET /system/status` says why. |
| `LIFECYCLE.TRANSITION_NOT_ALLOWED` | 409 | A lifecycle move that is not one step forward: a skip, or a move backwards. The states go `factory_setup`, `user_setup`, `ready`, and no further. Inherits `RESOURCE.WRONG_STATE`, with `resource` `lifecycle` and `state` the state the instrument is in. `to` is the state asked for, and `next` the states a move may go to now, empty in `ready`. Nothing was written or recorded. | Move to a state in `next`. A move to the state the instrument is already in is not refused: it succeeds and changes nothing. |
| `RESOURCE.ALREADY_EXISTS` | 409 | A resource the client names itself already exists under that name: a liquid class id that a user class or a built-in one already has, or a version a protocol already has (`resource: protocol_version`). A stored protocol version is never replaced. `resource` and `identifier` say which. Nothing was created. | Choose another id. To change a user class, replace it with `PUT` instead. To change a protocol, store it under a new version, or under `auto` for the next one. |
| `STORAGE.INSUFFICIENT` | 507 | Too little free storage to start a run or script. `free_bytes` is what is free, `required_bytes` what a start needs. Refused before anything moves or is recorded, so there is no run to clean up. | Delete old runs or scripts, then start again. Waiting will not help: the instrument never deletes history on its own. |

`STORAGE.INSUFFICIENT` is the instrument refusing to begin work it may not be
able to record, rather than failing partway through a protocol with liquid in
the tips. Only a start is refused — `POST /protocols/{protocol_id}/runs` and
`POST /script/run` — and never a step of a run already going. Run history is
kept until you delete it, so free space by deleting what you no longer need:
a protocol run with `DELETE /runs/{run_id}`, an ad-hoc script with
`DELETE /script/{script_id}`. `required_bytes - free_bytes` is at least how
much has to go. To act before it comes to this, watch `storage.free_bytes` on
`GET /system/status`.

When the free space cannot be read at all, the start is allowed: an unknown
reading is not treated as a full one.

`INSTRUMENT.BUSY` carries `owner` and `request_id`: what holds the instrument
and the request that took it, the same pair `GET /system/readiness` reports.
Usually that is a run or a command. While a reboot is scheduled the owner is
`reboot`, while an offline update is installing it is `install_update`, and
while factory data is being cleared (`POST /system/factory-data/clear`) it is
`factory_data_clear`, until the reboot that follows takes over as `reboot`. In
each case a run, a script or a command is refused rather than started and
then cut off. A script started on its own through `POST /script/run` is
`run_script`, with a null `request_id`, and holds the instrument as a run does:
while it runs, pauses, is paused or is aborting, until it completes, fails or
an abort lands. A run likewise holds it until its status is terminal: an
`aborting` run is still finishing its step, and is refused like any other
holder until it says `aborted`. A command that moves the head, drives the pipette, or changes the deck,
the calibration or the serial port is refused for as long as either holds it,
so nothing is moved out from under a paused script. Reads are always answered,
with one exception: while the instrument is bringing its hardware up after it
starts, the owner is `startup` and the two reads that go to the hardware,
`GET /motors/position` and `GET /pipette/tip_presence`, are refused too, because
start-up is driving the same drives and channels. `GET /health` says `starting`
meanwhile, and `startup.complete` on `GET /system/readiness` turns true when it
is over. Wait for the instrument to be free, or for the reboot, then start
again.

### Physical limits

| Code | Status | What it means | What to do |
| --- | --- | --- | --- |
| `CAPACITY.EXCEEDED` | 422 | What was asked for does not fit — a volume larger than the tip, a volume that a liquid class's volume correction makes larger than the tip or that lies above the correction's last point (a corrected volume is refused, never reduced to fit), a height that would put the tip outside the well, the air a pressure liquid-level search draws when the plunger has too little travel left for it (`quantity: pressure_lld_search_air_ul`; shorten the search's `timeout_s` or slow its plunger velocity; liquid already aspirated from an earlier source is still in the tip), or more tips to return to a rack than it has positions of the kind the return asked for (`quantity: tip_positions`): consumed positions in the racks the tips came from with `return_target_mode: fill_consumed_ordered`, positions not marked consumed with `fill_unconsumed_ordered`. `requested` and `available` give both sides. | Compute a request that fits from `requested` and `available`, rather than bisecting towards one. |
| `BATCH.NOT_CO_EXECUTABLE` | 422 | These channels cannot be driven as one simultaneous batch: the instrument shares one Z move across a batch, so its members must agree on the geometry that move depends on. `differing` names the property. | Group the work so batched channels agree on `differing`. The planner splits where it can; this is what it reports when it cannot. |

### Tips

`TIP.*` codes are per-channel. `channels` reports **every** selected channel
keyed by its 1-based number, with an `outcome` of `ok`, `failed` or
`not_attempted` — so a partial failure is visible rather than inferred from
absence. Match `TIP.PICKUP_FAILED` in `inherits` to handle the family.

Each outcome means the same in every per-channel code (`TIP.*`, `LLD.*` and
`PIPETTE.COMMAND_FAILED`):

- `ok` — the operation ran on that channel and completed: a tip picked up, a
  stroke finished, a reading taken.
- `failed` — it was refused or went wrong on that channel; the rest of the
  entry says how.
- `not_attempted` — it never ran on that channel. That includes every channel
  that passed a check the instrument makes before moving it, when another
  channel failed that check: nothing ran on that channel, so nothing changed
  on it.

| Code | Status | What it means | What to do |
| --- | --- | --- | --- |
| `CHANNEL.FAILURE` | 422 | Root of every per-channel failure: tip, LLD and plunger alike. | Match this to handle anything reported per channel. |
| `TIP.PICKUP_FAILED` | 422 | Base for the pickup failures below. | Match this to treat them alike. |
| `TIP.ALREADY_PRESENT` | 422 | A channel already had a tip. The pickup checks every selected channel before anything moves, so the channels with a tip are `failed` and the rest of the selection is `not_attempted`. A pickup that takes more than one pass checks again before each later pass; refused there, a channel an earlier pass reached is reported by its latest attempt, `ok` with the tip it took. | Eject first, or select different channels. |
| `TIP.MISSING_AT_SOURCE` | 422 | The rack position was empty. Each selected channel is reported by its latest attempt. A channel that found its position empty is `failed`, with `fault: tip_not_detected`, the position's `zone` and `component`, and `attempts`; that includes a channel still waiting to be tried on another tip, which is not tried once the pickup stops. A channel this pass or an earlier one took a tip on is `ok`, with the position it took it from, and one no pass has reached is `not_attempted`. | Refill the rack, or reset the consumed-tip state. A channel reported `ok` carries its tip: use it, or eject it. |
| `TIP.PICKUP_RETENTION_FAILED` | 422 | The tip was picked up and then lost on the lift. That channel is `failed`, with `fault: tip_not_detected`, its position and `uncertain: [tip_location]`. The rest of the selection is reported as for `TIP.MISSING_AT_SOURCE`. | Check the deck before moving: the instrument knows the tip is gone and not where it went. A channel reported `ok` carries its tip. |
| `TIP.PICKUP_ACTUATION_FAILED` | 422 | The pickup motion did not complete. The channel whose motion failed is `failed`, with its position and a `reason`, one of `timed_out`, `not_confirmed`, `device_unavailable`, `rejected`, `unknown`. With `timed_out`, `not_confirmed` or `unknown` the engage may have seated the tip, so that channel also has `uncertain: [tip_location]`; with `device_unavailable` or `rejected` it never engaged. A channel engaged alongside it was never checked or lifted: it is `failed` with `reason: incomplete`, its position and `uncertain: [tip_location]`, since its tip may be on it or still in the rack. The rest of the selection is reported as for `TIP.MISSING_AT_SOURCE`. | Depends on `reason`; `not_confirmed` means the outcome is genuinely unknown. Find the tip of each channel with `uncertain: [tip_location]` before the next pickup. A channel reported `ok` carries its tip. |
| `TIP.SELECTION_FAILED` | 422 | No suitable tip could be selected for one or more channels: none is left, or none is large enough for a channel's target volume. Raised before the pass that would use the tip moves. Each such channel is `failed`, with `reason: selection_failed`. A channel an earlier pass took a tip on is `ok`, with the position it took it from, and the rest of the selection is `not_attempted`. | Check rack contents and the channels requested. A channel reported `ok` carries its tip. |
| `TIP.LENGTH_UNKNOWN` | 422 | A channel senses a tip the instrument has no recorded length for. Every move below the nozzle allows for the length of the tip, so without one the tip would be driven too deep. The instrument does not know why: a tip fitted by hand, one still on from before the instrument started, and one an eject did not release all look the same. A transfer, multidispense, `aspirate_from`, `dispense_to`, `mix_at` or liquid presence check makes this check before anything moves, and refuses with every such channel `failed`. A refused channel's entry carries no `fault`: the code is the reason. A selected channel with no tip is `failed` too, with `fault: tip_not_detected`, since the operation needs a tip there as well. A channel whose tip has a recorded length is `not_attempted`: it passed the check, and nothing ran on it. Not one of the pickup failures: no pickup was attempted. | Eject the tip with `POST /pipette/eject_tip`, and check it came off, then let the instrument pick up the next tip. |
| `TIP.SOURCE_UNKNOWN` | 422 | An eject returning tips to where they were picked up from found a selected channel whose tip has no recorded position. The instrument records it when it picks a tip up, so a tip fitted by hand, or one already on when the instrument started, has none. `POST /pipette/eject_tip` raises it with `mode: return_to_source` and `return_target_mode` `tracked_source` or `fill_consumed_ordered`. A transfer or multidispense raises it at the eject after a batch, with `tip_eject_mode: return_to_source`, which always returns each tip to where it was picked up and takes no `return_target_mode`; that happens when it used tips already on the channels rather than picking up its own, and by then the batch has aspirated and dispensed: only the eject did not run. The check comes before the eject moves anything: those channels are `failed`, and the rest of the eject's channels are `not_attempted`. Not one of the pickup failures: no pickup was attempted. | With `POST /pipette/eject_tip`: eject in place (`mode: in_place`), or return the tips to the first free rack positions with `return_target_mode: fill_unconsumed_ordered`, which needs no record. With a transfer or multidispense: the tips are still on the channels, so eject them yourself, then run it again with `tip_eject_mode: in_place`, or with no tips fitted so it picks up its own. |
| `TIP.NOT_ATTACHED` | 422 | A channel has no tip, and the step that needed one there did not run. `aspirate_from`, `dispense_to`, `mix_at` and a liquid presence check never pick up tips. They check every selected channel before anything moves, and refuse if any has none. A transfer or multidispense picks up its own tips when none of its channels has one, so before it starts it refuses only a selection where some have a tip and others do not. It runs the same check again before each aspirate, dispense and mix, so a tip lost part-way, for example removed by hand during a pause, refuses there: the head may have moved and aspirated, and `operation` names the step that refused (`dispense_to`, say), not `transfer`. In either case the channels with no tip are `failed`, with `fault: tip_not_detected`, and the rest of the step's channels are `not_attempted`: the step that refused did not run on them, though an earlier step may have. Over HTTP, a transfer or multidispense uses the channels in its `channels`, or every attached channel when it names none, and checks all of them, including any a short request leaves idle. A channel that does not answer the tip sensor is not this code but `PIPETTE.COMMAND_FAILED` with `fault: no_reply`. Not one of the pickup failures: no pickup was attempted. | Before a transfer or multidispense starts: fit tips on every channel it uses, or eject them all and let it pick up its own. Over HTTP, `channels` can name just the channels that have a tip. Otherwise, pick up tips on the channels named with `POST /pipette/pickup_next_tip`. A refusal part-way through a transfer can leave liquid in the tips that had one: check the deck before sending it again. |
| `TIP.NOT_COMPATIBLE` | 422 | A channel holds a tip that the liquid class given to the operation is not for. A liquid class is for a tip of one capacity (`tip_capacity_ul`), and may name the tip types it was validated with (`tip_types`); its settings were measured with that tip. A protocol script's `transfer()`, `distribute()`, `multidispense()`, `aspirate_from()` or `dispense_to()` given a class checks the tips already on the channels it uses, before anything moves, and in a dry run too. Each channel with another tip is `failed`, with a `reason`: `capacity_mismatch` for a tip of another capacity, `tip_type_not_accepted` for a tip whose capacity the class accepts and whose type it does not name, or `tip_unknown` for a tip the instrument has no capacity or type recorded for, which is refused, not assumed to fit. The entry carries the tip's `tip_capacity_ul` and `tip_type` (such as `clear-unfiltered-50ul`) where they are known. The rest of the selection is `not_attempted`. `required` gives what the class asks for, `tip_capacity_ul` and `tip_types`, each null when the class does not name it, and `liquid_class` its id, or null for a class built in the script. With `tip_policy="eject"` the check is made for each batch's channels before that batch picks up or moves; an operation that picks up its own tips takes only tips the class is for, so it does not refuse tips it chose itself. With `tip_policy="eject"`, a volume too large for the tips already on is reported first, as `CAPACITY.EXCEEDED`. No pipetting request over HTTP takes a liquid class, so only a script reports this code, though the table below lists it on the pipetting endpoints a script's operations share. Not one of the pickup failures: no pickup was attempted. | Fit the tips the class is for, or eject the tips so the operation picks up its own, or use a liquid class for the tips fitted. `GET /liquid-classes` lists each class with its `tip_capacity_ul` and `tip_types`. |
| `TIP.NOT_CONDUCTIVE` | 422 | A capacitive detection was asked of a channel holding a clear tip, which capacitive detection cannot see liquid through: capacitive liquid level detection, from `POST /pipette/detect_liquid_level` or an `aspirate_from`, transfer or multidispense LLD, or a liquid presence check. Refused before the step that would detect moves, and in a dry run too. Each channel with a clear tip is `failed` and names its `tip_type` (such as `clear-unfiltered-200ul`); the rest of the selection is `not_attempted`. A tip's type comes from its rack's definition when it is picked up, so a tip whose type is not known, such as one fitted by hand, is not refused. A transfer or multidispense makes the check before each batch's aspirate, after any tip pickup, so a batch that picks up clear tips refuses after earlier batches have run; tip selection by volume does not tell clear tips from conductive ones. Not one of the pickup failures: no pickup was attempted. | Use conductive tips for capacitive detection, or use pressure LLD, which works with any tip. Eject the clear tips first if the operation does not pick up its own. |

### Liquid level detection

| Code | Status | What it means | What to do |
| --- | --- | --- | --- |
| `LLD.DETECTION_FAILED` | 422 | Liquid was not found before an aspirate: level detection found no surface, or a presence check found no liquid. `channels` reports every channel aspirating in that operation, or, in a transfer or multidispense, in that aspirate step. A channel where liquid was not found is `failed`, with the source's `zone` and `component`, a `reason` and the diagnostic detail — baseline, threshold, trigger sample, stop position. `reason` is what detection reported, as `POST /pipette/detect_liquid_level` returns it in `outcome` (`max_travel_reached`, `timeout` and so on), or `liquid_not_present` from a presence check. A channel that had aspirated from all of its sources is `ok`. One whose part had begun and not finished is `failed` with `reason: incomplete`: a channel moving with the failed one whose own detection succeeded, which had been lowered and, with a `blowout`, had drawn its blowout air (detection that dispenses, `pressure` mode with a negative `pressure_plld_velocity_ul_s`, draws the blowout only once every surface is found, so there it holds none), and a channel given several sources that had aspirated from some of them, whose tip holds part of what was asked for. `completed` names, in order, the sources an `incomplete` channel had aspirated from, and is empty for one moving with the failed one; a failed channel that had aspirated from earlier sources carries it too. One the operation never reached is `not_attempted`: a later batch, or, in a transfer or multidispense, a channel waiting to reuse a surface that was never found. Detection that dispenses first draws air into each channel it searches with, and gives it back above the source before the error, whether that channel's surface was found or not, returning the plunger to where it stood so a channel keeps what earlier sources drew, with a `component_volume_dispensed` (`purpose: lld_prime`) for each `component_volume_aspirated` it sent; a retry draws it afresh. A channel whose plunger could not be returned has `uncertain: [liquid_volume]`, whether it is the `failed` channel or an `incomplete` one, and the operation stops without retrying. | Check the source has liquid, or widen `max_travel_mm`. `retry_count` retries only the failed channels. A channel with `completed` already holds liquid from those sources, and an `incomplete` one has a wet tip and holds any blowout air it drew, so running it again with the same tip draws that air a second time. A channel with `uncertain: [liquid_volume]` holds air it could not give back, so treat the volume in that tip as unknown; `GET /system/status` shows whether the channel answers. |

### Plunger commands

| Code | Status | What it means | What to do |
| --- | --- | --- | --- |
| `PIPETTE.COMMAND_FAILED` | 422 | A channel refused an aspirate, dispense, eject or other plunger command, or did not answer it. One error covers every channel that failed in the same step, and `channels` reports every selected channel: the ones that completed as `ok`, and the ones it never ran on as `not_attempted`. Liquid-level detection (`POST /pipette/detect_liquid_level`, or a script's `detect_liquid_levels`) is different, because its channels detect together: when one channel refuses or stops answering, each other channel is reported by where its own detection had got to, `ok` where it found the surface, `failed` with its detection result as `reason` (`max_travel_reached`, `unstable_pressure_baseline` and so on) where it finished without one, and `failed` with `reason: incomplete` where it had begun and not finished, including a channel whose start was answered. None is `not_attempted`. In an aspirate, the step is the whole `aspirate_from` call, or the batch of a transfer or multidispense, even when it runs as several moves: channels an earlier move aspirated are `ok`, and channels a later move never reached are `not_attempted`. A channel whose part had begun and not finished is `failed` with `reason: incomplete`: one moving with the failed channel that had not drawn its liquid, such as when a blowout preload is refused, with an empty `completed`, and one given several sources that aspirated from some of them before the stop, with `completed` naming those sources. A failed channel that had aspirated from an earlier source carries `completed` too. Each failed channel carries a `fault` — `tip_not_detected`, `tip_not_released`, `liquid_level_not_detected`, `out_of_range`, `rejected`, `busy`, `not_initialised`, `hardware_fault`, `no_reply` or `unknown` — and a `phase`: `on_command` when the channel refused the command outright, so its plunger did not move, or `during_move` when the move started, or may have, and then failed or went silent, so how far the plunger got is not known. A command that goes unanswered as it starts a move is `during_move`. A failed channel's own entry lists in `uncertain` what can no longer be vouched for on that channel: `liquid_volume` when its plunger may have moved, and `tip_location` as well when its tip may have. Channels that completed, or were refused before moving, carry no `uncertain`. A tip pickup, transfer, multidispense or other compound operation checks each channel's tip before anything moves, and a channel that does not answer that check is reported here with `no_reply` and `on_command`, not as a missing tip. Nothing has moved, so the channels that did answer are `not_attempted`. A command that selects a channel that failed to start, named in `startup.channels_failed` on `GET /system/status`, is refused here before anything is sent: that channel `not_initialised` and `on_command`, every other selected channel `not_attempted`. A script's `pipette.select(...)` naming one is refused the same way. A tip pickup that takes more than one pass checks again before each later pass; refused there, a channel an earlier pass reached is reported by its latest attempt, as below, and only the rest are `not_attempted`. A channel that stops answering part way through a tip pickup is reported here too, once the head is back at safe height, with `uncertain: [tip_location]`; it is not tried on another tip, and the pickup stops. Unless it answered no tip after the lift, it is then treated as carrying the tip it engaged, so every move allows for that tip's length until it is ejected. The other selected channels of that pickup are reported in the same error, each by its latest attempt, rather than as `TIP.MISSING_AT_SOURCE` or `TIP.PICKUP_RETENTION_FAILED`: a channel that found its rack position empty, including one still waiting to be tried on another tip, is `tip_not_detected` at that position; one that lost its tip on the lift is `tip_not_detected` with `uncertain: [tip_location]`; one never engaged is `not_attempted`. A dispense sent to a channel whose plunger is already empty is `out_of_range` and `on_command`: a series of dispenses used up what the aspirate took. The dispense before it stopped at empty and was reported `ok` with the volume asked for, so it may have delivered less. | Depends on `fault`. `out_of_range` on a dispense: the plunger was empty, so check the volume of the dispense before it, and aspirate air before the liquid, or more liquid than the dispenses need, next time. `tip_not_detected`: fit tips first; in a tip pickup it is an empty rack position instead, or, with `uncertain: [tip_location]`, a tip lost on the lift, so check the deck before moving. `no_reply`, `not_initialised` or `hardware_fault`: the channel needs attention before it is used again; `GET /system/status` shows which channels answer. A channel in `startup.channels_failed` stays refused until the instrument restarts; leave it out of the selection to use the rest. With `no_reply` and `uncertain: [tip_location]`, find that channel's tip before the next pickup: it may be on the channel, in the rack or on the deck. After `during_move`, treat the volume in that tip as unknown. |

### Serial

| Code | Status | What it means | What to do |
| --- | --- | --- | --- |
| `SERIAL.FAILED` | 409 | Base for the serial failures below. | Match this to treat them alike. |
| `SERIAL.PORT_NOT_OPEN` | 409 | The port is closed. | Open it, then repeat the call. |
| `SERIAL.BUSY` | 409 | Another serial operation holds the port. | Wait and retry. |
| `SERIAL.TIMEOUT` | 504 | No data arrived within the timeout. | The port was usable and the device did not answer. Check the device, not the request. |

### Offline updates

| Code | Status | What it means | What to do |
| --- | --- | --- | --- |
| `UPDATE.IN_PROGRESS` | 409 | Another offline update upload or install holds the update lock. Nothing was started. Also a reason in preflight's `blocking`. | Wait for it to finish: `GET /updates/offline/status` reports it. |
| `UPDATE.NOT_READY` | 409 | An upload was refused because the instrument cannot take an update now, for a reason other than another one holding the lock or updates not being supported. `blocking` is the list `GET /updates/offline/preflight` reports, each entry a `code` and a `message`: `UPDATE.PENDING_FINALISATION`, `UPDATE.STAGING_UNAVAILABLE` or `UPDATE.INSUFFICIENT_SPACE`. Some of those clear on their own, or after a reboot, and some need someone to act, so the status is not a signal to retry. Nothing was received. | Read `blocking` and resolve what it names, then upload again. Ask `GET /updates/offline/preflight` before uploading rather than sending the artifact to find out. |
| `UPDATE.PENDING_FINALISATION` | 409 | An update has been installed and is waiting for the reboot that finalises it, so another install is refused. Also a reason in preflight's `blocking`. | Reboot with `POST /updates/offline/reboot`, then install again if it is still needed. |
| `UPDATE.NOT_SUPPORTED` | 501 | This instrument cannot take or install an offline update. An upload and an install are both refused with it. It will not change while it runs. Also a reason in preflight's `blocking`. | Nothing a client can change. Update the instrument another way. |
| `UPDATE.CHECKSUM_MISMATCH` | 400 | The artifact received does not match the `sha256` sent with it, so it was discarded. | Upload it again. If it keeps happening, check the file and its checksum. |
| `UPDATE.INSTALL_NOT_STARTED` | 500 | The install of an uploaded artifact could not be started. Nothing was installed, the update lock was released, and the instrument is free. | Try the install again; if it persists, collect logs. |
| `UPDATE.INSTALL_FAILED` | 500 | An install that started did not complete. Never an answer to a request: it is how the install ended, reported as `error` by the `GET /updates/offline/status` that finds it, as `last_outcome.error` from then on until another install starts, and in the `update_state_changed` event with `state` `failed`. The instrument keeps the version it was running, and nothing is waiting for a reboot. | Install the artifact again. If it fails again, collect the diagnostics package and contact support. |
| `UPDATE.NOT_COMMITTED` | 500 | The new version started in its startup error state, so it was not committed. `failed` names the subsystems that failed, as `startup.failed` on `GET /system/status` does. Never an answer to a request: reported in `last_outcome` and the `update_state_changed` event with `state` `not_committed`. The new version runs until the next reboot, which returns the instrument to the previous version. | Collect the diagnostics package, then reboot with `POST /updates/offline/reboot` to return to the previous version. |
| `UPDATE.COMMIT_FAILED` | 500 | The new version started without a startup error, and committing it failed. Never an answer to a request: reported in `last_outcome` and the `update_state_changed` event with `state` `commit_failed`. The new version runs, uncommitted, until the next reboot, which returns the instrument to the previous version. | Collect the diagnostics package and contact support before rebooting. |
| `UPDATE.REBOOT_NOT_SCHEDULED` | 500 | The reboot could not be scheduled, so the instrument will not reboot, and it is free again. From `POST /system/factory-data/clear`, the factory data was cleared first, and only the reboot that finishes the clean is missing. | Try again; if it persists, collect logs. After a factory data clear, reboot with `POST /updates/offline/reboot` to finish it, rather than clearing again. |

`GET /updates/offline/preflight` reports what stops an upload as `blocking`,
in the same vocabulary. A reason that is also a refusal, an update in progress
or one waiting for its reboot, or offline update not being supported, is named
by that refusal's code. Two reasons only ever block an upload, and are reported
in `blocking` alone, under `UPDATE.NOT_READY`:

| Blocking reason | What it means | What to do |
| --- | --- | --- |
| `UPDATE.STAGING_UNAVAILABLE` | There is nowhere to stage an upload: the staging directory cannot be created or written. | Nothing a client can change; the instrument needs attention. |
| `UPDATE.INSUFFICIENT_SPACE` | There is too little free space to stage an upload. `max_upload_bytes` is 0. | Free space on the instrument, by deleting runs and scripts you no longer need, then ask again. |

### The instrument's identity and clock

| Code | Status | What it means | What to do |
| --- | --- | --- | --- |
| `IDENTITY.NOT_ASSIGNED` | 409 | The instrument has not been given its identity yet, so it has no name, model or serial to report or to rename, and its lifecycle state cannot be moved. A unit is given one during factory setup. An identity that is present but could not be read at startup is reported the same way, since the instrument has no identity either; the message says so. | In factory setup, assign one with `PUT /system/identity/assignment`. Otherwise the instrument needs its factory setup completed. |
| `TIME.NOT_SUPPORTED` | 501 | This instrument cannot read or set its clock. A simulator answers this. It will not change while it runs. | Nothing a client can change. |
| `TIME.FAILED` | 500 | Reading or setting the clock failed. `operation` says which: `read` or `set`. A set reads the clock back, and a set whose read-back fails reports `read`, after the clock was set. | Read the time to see where the clock is; if it persists, collect logs. |

### Diagnostics

| Code | Status | What it means | What to do |
| --- | --- | --- | --- |
| `DIAGNOSTICS.IN_PROGRESS` | 409 | Another diagnostics package is being downloaded, and the instrument builds one at a time. Nothing was started. | Wait for that download to finish, then ask again. |

### Backup

| Code | Status | What it means | What to do |
| --- | --- | --- | --- |
| `BACKUP.IN_PROGRESS` | 409 | Another backup is being downloaded, and the instrument builds one at a time. Nothing was started. | Wait for that download to finish, then ask again. |

### Motion and faults

| Code | Status | What it means | What to do |
| --- | --- | --- | --- |
| `MOTION.FAILED` | 500 | Base for the motion failures below. `axis` names the axis. | Match this to treat them alike. |
| `MOTION.STALLED` | 500 | An axis stalled. The commanded position is no longer trustworthy, so the axis now needs homing: it is listed in `axes_needing_home` on `GET /system/readiness`, and a move on it is refused with `MOTION.HOME_REQUIRED` until it has been homed. The other axes in the move were brought to a controlled stop and keep their positions. | Home the axis before anything else. Do not assume position. |
| `MOTION.STALL_WHILE_HOMING` | 500 | An axis stalled during homing. Its zero was not changed, and it still needs homing. `axis` names the first axis that stalled. | The axis needs attention; homing is the recovery that just failed. If it stalled because the drive still reports an earlier stall, reset the axis (`POST /motors/reset`) and home again. |
| `MOTION.STUCK_HOMING` | 500 | An axis reported itself homing unexpectedly. It now needs homing, as after a stall. | Home explicitly, then re-check. |
| `MOTION.HOME_REQUIRED` | 409 | A move was refused because an axis in it must be homed first: its position is not known, since start-up or since a stall or a home that did not finish, or a z axis's Z home normalisation delta was written since its last home, so its zero is not where the new delta puts it. Nothing moved. `POST /calibration/z-home-normalisation/measure` returns it too, for an axis it was asked to measure, since a position not counted from the axis's home cannot be measured from; nothing was written. `axis` names the first such axis and `axes` every one in the move; `GET /system/readiness` lists them all in `axes_needing_home`. A home of x or y that leaves out a z axis is refused the same way when that z axis is not homed, or is below the safe travel height (`deck.safe_travel_mm` on `GET /system/capabilities`: the current height, including one a script has set), since x and y move with z wherever it is. Nothing was homed. `axes` names the left-out z axes that are not homed, or, when every one is, those below the height, and then `uncertain` is empty. | Home the axes, then repeat the move. Only a successful home clears this. For a home of x or y, name the z axes in the same home, or home every axis. |
| `MOTION.SAFE_TRAVEL_TOO_LOW` | 409 | A move to labware was refused because the tips would have to lift higher than the safe travel height allows (`deck.safe_travel_mm` on `GET /system/capabilities`: the current height, including one a script has set). Before x and y move, each channel the move uses lifts only as high as the labware under its path needs: the highest point there, plus that labware's travel margin, less the channel's tip. The margin is the labware's own `offsets.zSafeTravel`, a distance above its top, or the instrument's margin when the labware has none. The safe travel height is the most any such lift goes, so a move that needs more, because the height was set lower or a labware's margin is large, is refused rather than made too low. A move whose path cannot be worked out, such as one between two zones or over an empty zone, may pass over any labware on the deck, so each channel it uses lifts as high as clearing every labware on the deck by its margin needs, and is refused the same way when that is above the safe travel height; with margins that differ, the labware that refuses it need not be the tallest, or near the move. Such a move lifts every z to the safe travel height instead while no labware is assigned, or any labware on the deck has no height to read, and is still refused when the tips would not clear the rest there. Nothing moved. `axes` names the z axes that would have to go higher; `required_mm` is the height the highest of them needs and `safe_travel_mm` the safe travel height, both z positions, which count down from 0 at the top of travel. Both are given to 0.001 mm, `required_mm` rounded towards more lift, so a safe travel height set to it clears the move. `labware_id` and `zone` name the labware that set the height, and `margin_mm` the margin it had to be cleared by. | Set the safe travel height back, or to a value no greater than `required_mm`; or, if that labware's margin is larger than it needs, lower its `offsets.zSafeTravel` and assign it again. Then repeat the move. If the labware is taller than its definition says, fix the definition rather than the height or the margin. |
| `MOTION.HOME_FAILED` | 500 | A home did not finish on an axis, other than by a stall: it was stopped part way, or it ended with the axis still needing a home. Its zero was not changed, and it still needs homing. | Home again. If it keeps failing, the axis needs attention. |
| `MOTION.TIMEOUT` | 500 | An axis did not finish in time. A move may take its planned duration plus the axis's allowance; a home may take the allowance. The move or home was stopped there. `axis` names the axis and `deadline_s` how long it was given. The axis now needs homing. | Home the axis before anything else. If it keeps happening, the axis needs attention. |
| `MOTION.STO_TRIPPED` | 500 | The STO line tripped while axes were moving or homing, or just as a move began, and removed their torque. The move or home stopped part way, or did not start. `axis` names the axis it was seen on. A move's axes keep a true position where they stopped, so `uncertain` is empty and nothing needs homing. A home never reached its datum, so its axes need homing and `uncertain` names `position`; so does the z axis of a tip pickup's engage move, which a trip leaves part-way through a program on the drive. Axes that were not moving keep their positions. The e-stop and the door share the line, and the error reports the line only, not which of them tripped it. | Clear the cause and close the door. The instrument may then bring the drives back by itself, shortly after the line clears; if `sto.axes_needing_recovery` on `GET /system/readiness` is still not empty, `POST /motors/recover`. Then home any axis listed in `axes_needing_home` (after a home, or a tip pickup's engage); otherwise no home is needed. A script can catch it (`StoTrippedError`), wait for an intervention, and try the step again once the drives are recovered; uncaught, the run is `failed`, with this as its `error`. |
| `MOTION.STO_ACTIVE` | 409 | Refused because the STO line is active, so the drives have no torque. Nothing was commanded, and nothing about the position changed. `sto.line` is `active` on `GET /system/readiness`. Homes are refused the same way, and so are resuming a pausing or paused run or script and resolving an intervention, which stay as they are. | Clear the cause and close the door. Once `sto.axes_needing_recovery` on `GET /system/readiness` is empty, repeat the request: the instrument may bring the drives back by itself shortly after the line clears, and `POST /motors/recover` does when it has not. |
| `MOTION.STO_RECOVERY_REQUIRED` | 409 | Refused because drives are still off since the STO line last tripped. The line has cleared, but a trip leaves the drives off until they are recovered, and a move on one would report success without moving. `axes` names every such drive; `GET /system/readiness` lists them in `sto.axes_needing_recovery`. Nothing was commanded. Homes, resuming a pausing or paused run or script, and resolving an intervention are refused the same way. `POST /motors/recover` reports this too, naming any drive it could not bring back. | If the line has only just cleared, the instrument may be bringing the drives back by itself: repeat the request after a second or two, or once `sto_changed` shows no drive needing recovery. If they are still listed, `POST /motors/recover`, which brings the drives back keeping every position, so no home is needed, then repeat the request. If a drive does not come back, it needs attention. |
| `MOTION.DRIVE_NOT_RESPONDING` | 500 | An axis's drive stopped answering while it was moving or homing. The other axes were stopped; the silent one could not be told to, so whether it is still moving is not known. `axis` names the axis, which now needs homing, as does any other axis of the move that could not be stopped. Reading the positions, switching the drives on or off, or resetting an axis reports a drive that does not answer the same way, naming the first such axis; nothing was set moving by it. Once a drive has not answered it is not read again until a home, so a missing drive does not slow every request: while another drive answers, reading the positions gives its axis at the last position read (with none answering, it reports this code), `GET /system/status` reports it as a fault needing a home, and `POST /motors/home` tries the drive again before homing anything. A device whose motors failed at startup (`motors` in `startup.failed` on `GET /system/status`) answers these with this code until it restarts. | Make sure the axis has stopped before going near the deck. The axis needs attention before it is used again; then home it. |
| `MOTION.TARGET_NOT_REACHED` | 500 | A move reported complete, but an axis ended it more than 0.5 mm from where it was sent: it did not move, or not all the way. A drive whose power stage is off does this, taking the move and reporting it complete at once without moving. A move stopped short by something in the way does too. `axis` names the first such axis. The position read back is where the axes are, so `uncertain` is empty and nothing needs homing; the move was stopped there. An axis that liquid-level detection or a tracked aspirate stops short on purpose is not checked. | Read the positions to see where the axes are. If the drives' power was switched off (`POST /motors/power`), switch it back on; if something is in the way, clear it. Then repeat the move. If it keeps happening, the axis needs attention. |
| `INTERNAL_ERROR` / `INTERNAL_SERVER_ERROR` | 500 | A fault with nothing more specific to say, from any endpoint. `message` is fixed wording, `Internal server error` in an answer unless the endpoint documents another and `Internal error` in a run's `error` or an event, and never the fault's own wording, which the instrument keeps in its own log. The one exception is a run whose protocol script raised an exception of its own: its `error` is `INTERNAL_ERROR` with that exception's type, message and script line in `message`, so the script can be fixed. `message` is for a person reading it; do not parse it. | Retry once; if it persists, collect logs. Not caused by your request. |

## Cancellation is not an error

Aborting a run is an expected outcome, not a failure, so it does not appear
here and carries no `error_code`. A run that was aborted ends with that status
rather than with an error, and so does one whose step under way failed after
the abort was accepted, an STO trip included: the run says `aborted`, and the
script's own record keeps the error.

## By endpoint

Each operation in [swagger.yaml](swagger.yaml) also carries this list
as `x-error-codes`. Both are derived from the code by
`scripts/error_inventory.py` and written by `scripts/publish_error_codes.py
--write`, and a test keeps them in step.

These are the codes an endpoint **can** report, not the ones it usually does: a
code appears if any path through the command can raise it. An endpoint absent
from this table reports no failure a caller can act on beyond the generic
status — mostly reads.

<!-- generated: scripts/publish_error_codes.py --write -->

| Endpoint | Codes |
| --- | --- |
| `DELETE /access/keys/{key_id}` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `RESOURCE.NOT_FOUND`, `VALIDATION.*` |
| `DELETE /calibration/pipette/lld/{mode}/tip-types/{tip_type}/channels/{channel_id}` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `INSTRUMENT.BUSY`, `VALIDATION.*` |
| `DELETE /calibration/pipette/volume/tip-types/{tip_type}/channels/{channel_id}` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `INSTRUMENT.BUSY`, `VALIDATION.*` |
| `DELETE /deck/labware` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `INSTRUMENT.BUSY`, `VALIDATION.*` |
| `DELETE /deck/{zone_id}/labware` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `DECK.NOT_CONFIGURED`, `INSTRUMENT.BUSY`, `VALIDATION.*` |
| `DELETE /liquid-classes/{liquid_class_id}` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `RESOURCE.NOT_FOUND`, `RESOURCE.WRONG_STATE`, `VALIDATION.*` |
| `DELETE /protocols/{protocol_id}` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `INSTRUMENT.BUSY`, `RESOURCE.NOT_FOUND`, `RESOURCE.WRONG_STATE`, `VALIDATION.*` |
| `DELETE /runs/{run_id}` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `RESOURCE.NOT_FOUND`, `RESOURCE.WRONG_STATE`, `VALIDATION.*` |
| `DELETE /script/history` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `VALIDATION.*` |
| `DELETE /script/{script_id}` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `RESOURCE.NOT_FOUND`, `RESOURCE.WRONG_STATE`, `VALIDATION.*` |
| `GET /access/keys` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED` |
| `GET /calibration/pipette/lld` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED` |
| `GET /calibration/pipette/volume` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED` |
| `GET /calibration/z-home-normalisation` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED` |
| `GET /calibration/zones` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED` |
| `GET /calibration/zones/{zone_id}` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `DECK.NOT_CONFIGURED`, `RESOURCE.NOT_FOUND`, `VALIDATION.*` |
| `GET /deck/state` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED` |
| `GET /deck/{zone_id}/labware` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `DECK.NOT_CONFIGURED`, `VALIDATION.*` |
| `GET /liquid-classes` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED` |
| `GET /liquid-classes/{liquid_class_id}` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `RESOURCE.NOT_FOUND` |
| `GET /motors/position` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `INSTRUMENT.BUSY`, `MOTION.DRIVE_NOT_RESPONDING` |
| `GET /pipette/tip_presence` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `INSTRUMENT.BUSY` |
| `GET /probe/serial/config` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `SERIAL.BUSY` |
| `GET /probe/serial/status` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `SERIAL.BUSY` |
| `GET /protocols` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED` |
| `GET /protocols/{protocol_id}` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `RESOURCE.NOT_FOUND`, `VALIDATION.*` |
| `GET /protocols/{protocol_id}/versions/{version}` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `RESOURCE.NOT_FOUND`, `VALIDATION.*` |
| `GET /provision/scan` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED` |
| `GET /runs` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `VALIDATION.*` |
| `GET /runs/{run_id}` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `RESOURCE.NOT_FOUND`, `VALIDATION.*` |
| `GET /runs/{run_id}/artifacts` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `RESOURCE.NOT_FOUND`, `VALIDATION.*` |
| `GET /runs/{run_id}/artifacts/{artifact_id}` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `RESOURCE.NOT_FOUND`, `VALIDATION.*` |
| `GET /runs/{run_id}/artifacts/{artifact_id}/content` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `RESOURCE.NOT_FOUND`, `VALIDATION.*` |
| `GET /runs/{run_id}/logs` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `RESOURCE.NOT_FOUND`, `VALIDATION.*` |
| `GET /runs/{run_id}/logs/content` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `RESOURCE.NOT_FOUND`, `VALIDATION.*` |
| `GET /script/ids` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `VALIDATION.*` |
| `GET /script/logs/{script_id}` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `RESOURCE.NOT_FOUND`, `VALIDATION.*` |
| `GET /script/logs/{script_id}/content` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `RESOURCE.NOT_FOUND` |
| `GET /script/status/{script_id}` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `RESOURCE.NOT_FOUND` |
| `GET /script/{script_id}` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `RESOURCE.NOT_FOUND` |
| `GET /system/backup` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `BACKUP.IN_PROGRESS`, `INSTRUMENT.BUSY`, `VALIDATION.*` |
| `GET /system/capabilities` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED` |
| `GET /system/diagnostics` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `DIAGNOSTICS.IN_PROGRESS` |
| `GET /system/down-light` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED` |
| `GET /system/identity` | `IDENTITY.NOT_ASSIGNED` |
| `GET /system/info` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `IDENTITY.NOT_ASSIGNED` |
| `GET /system/lifecycle` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED` |
| `GET /system/metrics` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED` |
| `GET /system/network` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED` |
| `GET /system/readiness` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED` |
| `GET /system/status` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED` |
| `GET /system/time` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `TIME.FAILED`, `TIME.NOT_SUPPORTED` |
| `GET /updates/offline/preflight` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED` |
| `GET /updates/offline/status` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED` |
| `GET /ws/events` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `VALIDATION.*` |
| `GET /ws/pressure` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `VALIDATION.*` |
| `PATCH /calibration/pipette/volume/tip-types/{tip_type}` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `INSTRUMENT.BUSY`, `VALIDATION.*` |
| `PATCH /calibration/pipette/volume/tip-types/{tip_type}/channels/{channel_id}` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `INSTRUMENT.BUSY`, `VALIDATION.*` |
| `PATCH /deck/{zone_id}/labware` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `DECK.NOT_CONFIGURED`, `INSTRUMENT.BUSY`, `VALIDATION.*` |
| `PATCH /system/identity` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `IDENTITY.NOT_ASSIGNED`, `VALIDATION.*` |
| `POST /access/keys` | `ACCESS.PAIRING_CLOSED`, `VALIDATION.*` |
| `POST /calibration/z-home-normalisation/measure` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `CALIBRATION.Z_HOME_DELTA_OUT_OF_RANGE`, `DECK.NOT_CONFIGURED`, `INSTRUMENT.BUSY`, `MOTION.DRIVE_NOT_RESPONDING`, `MOTION.HOME_REQUIRED`, `VALIDATION.*` |
| `POST /deck/{zone_id}/labware` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `DECK.NOT_CONFIGURED`, `INSTRUMENT.BUSY`, `VALIDATION.*` |
| `POST /liquid-classes` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `RESOURCE.ALREADY_EXISTS`, `VALIDATION.*` |
| `POST /motors/by` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `INSTRUMENT.BUSY`, `MOTION.DRIVE_NOT_RESPONDING`, `MOTION.HOME_REQUIRED`, `MOTION.STALLED`, `MOTION.STO_ACTIVE`, `MOTION.STO_RECOVERY_REQUIRED`, `MOTION.STO_TRIPPED`, `MOTION.STUCK_HOMING`, `MOTION.TARGET_NOT_REACHED`, `MOTION.TIMEOUT`, `VALIDATION.*` |
| `POST /motors/home` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `INSTRUMENT.BUSY`, `MOTION.DRIVE_NOT_RESPONDING`, `MOTION.HOME_FAILED`, `MOTION.HOME_REQUIRED`, `MOTION.STALLED`, `MOTION.STALL_WHILE_HOMING`, `MOTION.STO_ACTIVE`, `MOTION.STO_RECOVERY_REQUIRED`, `MOTION.STO_TRIPPED`, `MOTION.STUCK_HOMING`, `MOTION.TARGET_NOT_REACHED`, `MOTION.TIMEOUT`, `VALIDATION.*` |
| `POST /motors/move` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `INSTRUMENT.BUSY`, `MOTION.DRIVE_NOT_RESPONDING`, `MOTION.HOME_REQUIRED`, `MOTION.STALLED`, `MOTION.STO_ACTIVE`, `MOTION.STO_RECOVERY_REQUIRED`, `MOTION.STO_TRIPPED`, `MOTION.STUCK_HOMING`, `MOTION.TARGET_NOT_REACHED`, `MOTION.TIMEOUT`, `VALIDATION.*` |
| `POST /motors/move-to` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `BATCH.NOT_CO_EXECUTABLE`, `DECK.NOT_CONFIGURED`, `INSTRUMENT.BUSY`, `MOTION.DRIVE_NOT_RESPONDING`, `MOTION.HOME_REQUIRED`, `MOTION.SAFE_TRAVEL_TOO_LOW`, `MOTION.STALLED`, `MOTION.STO_ACTIVE`, `MOTION.STO_RECOVERY_REQUIRED`, `MOTION.STO_TRIPPED`, `MOTION.STUCK_HOMING`, `MOTION.TARGET_NOT_REACHED`, `MOTION.TIMEOUT`, `PIPETTE.COMMAND_FAILED`, `VALIDATION.*` |
| `POST /motors/power` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `INSTRUMENT.BUSY`, `MOTION.DRIVE_NOT_RESPONDING`, `VALIDATION.*` |
| `POST /motors/recover` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `INSTRUMENT.BUSY`, `MOTION.STO_ACTIVE`, `MOTION.STO_RECOVERY_REQUIRED`, `VALIDATION.*` |
| `POST /motors/reset` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `INSTRUMENT.BUSY`, `MOTION.DRIVE_NOT_RESPONDING`, `VALIDATION.*` |
| `POST /motors/to` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `INSTRUMENT.BUSY`, `MOTION.DRIVE_NOT_RESPONDING`, `MOTION.HOME_REQUIRED`, `MOTION.STALLED`, `MOTION.STO_ACTIVE`, `MOTION.STO_RECOVERY_REQUIRED`, `MOTION.STO_TRIPPED`, `MOTION.STUCK_HOMING`, `MOTION.TARGET_NOT_REACHED`, `MOTION.TIMEOUT`, `VALIDATION.*` |
| `POST /pipette/aspirate` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `INSTRUMENT.BUSY`, `PIPETTE.COMMAND_FAILED`, `VALIDATION.*` |
| `POST /pipette/aspirate_from` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `BATCH.NOT_CO_EXECUTABLE`, `CAPACITY.EXCEEDED`, `DECK.NOT_CONFIGURED`, `INSTRUMENT.BUSY`, `LLD.DETECTION_FAILED`, `MOTION.DRIVE_NOT_RESPONDING`, `MOTION.HOME_REQUIRED`, `MOTION.SAFE_TRAVEL_TOO_LOW`, `MOTION.STALLED`, `MOTION.STO_ACTIVE`, `MOTION.STO_RECOVERY_REQUIRED`, `MOTION.STO_TRIPPED`, `MOTION.STUCK_HOMING`, `MOTION.TARGET_NOT_REACHED`, `MOTION.TIMEOUT`, `PIPETTE.COMMAND_FAILED`, `TIP.LENGTH_UNKNOWN`, `TIP.NOT_ATTACHED`, `TIP.NOT_COMPATIBLE`, `TIP.NOT_CONDUCTIVE`, `VALIDATION.*` |
| `POST /pipette/detect_liquid_level` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `INSTRUMENT.BUSY`, `MOTION.DRIVE_NOT_RESPONDING`, `MOTION.HOME_REQUIRED`, `MOTION.STALLED`, `MOTION.STO_ACTIVE`, `MOTION.STO_RECOVERY_REQUIRED`, `MOTION.STO_TRIPPED`, `MOTION.STUCK_HOMING`, `MOTION.TARGET_NOT_REACHED`, `MOTION.TIMEOUT`, `PIPETTE.COMMAND_FAILED`, `TIP.NOT_CONDUCTIVE`, `VALIDATION.*` |
| `POST /pipette/dispense` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `INSTRUMENT.BUSY`, `PIPETTE.COMMAND_FAILED`, `VALIDATION.*` |
| `POST /pipette/dispense_to` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `BATCH.NOT_CO_EXECUTABLE`, `CAPACITY.EXCEEDED`, `DECK.NOT_CONFIGURED`, `INSTRUMENT.BUSY`, `MOTION.DRIVE_NOT_RESPONDING`, `MOTION.HOME_REQUIRED`, `MOTION.SAFE_TRAVEL_TOO_LOW`, `MOTION.STALLED`, `MOTION.STO_ACTIVE`, `MOTION.STO_RECOVERY_REQUIRED`, `MOTION.STO_TRIPPED`, `MOTION.STUCK_HOMING`, `MOTION.TARGET_NOT_REACHED`, `MOTION.TIMEOUT`, `PIPETTE.COMMAND_FAILED`, `TIP.LENGTH_UNKNOWN`, `TIP.NOT_ATTACHED`, `TIP.NOT_COMPATIBLE`, `VALIDATION.*` |
| `POST /pipette/eject_tip` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `BATCH.NOT_CO_EXECUTABLE`, `CAPACITY.EXCEEDED`, `DECK.NOT_CONFIGURED`, `INSTRUMENT.BUSY`, `MOTION.DRIVE_NOT_RESPONDING`, `MOTION.HOME_REQUIRED`, `MOTION.SAFE_TRAVEL_TOO_LOW`, `MOTION.STALLED`, `MOTION.STO_ACTIVE`, `MOTION.STO_RECOVERY_REQUIRED`, `MOTION.STO_TRIPPED`, `MOTION.STUCK_HOMING`, `MOTION.TARGET_NOT_REACHED`, `MOTION.TIMEOUT`, `PIPETTE.COMMAND_FAILED`, `TIP.SOURCE_UNKNOWN`, `VALIDATION.*` |
| `POST /pipette/mix` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `INSTRUMENT.BUSY`, `PIPETTE.COMMAND_FAILED`, `VALIDATION.*` |
| `POST /pipette/mix_at` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `BATCH.NOT_CO_EXECUTABLE`, `CAPACITY.EXCEEDED`, `DECK.NOT_CONFIGURED`, `INSTRUMENT.BUSY`, `MOTION.DRIVE_NOT_RESPONDING`, `MOTION.HOME_REQUIRED`, `MOTION.SAFE_TRAVEL_TOO_LOW`, `MOTION.STALLED`, `MOTION.STO_ACTIVE`, `MOTION.STO_RECOVERY_REQUIRED`, `MOTION.STO_TRIPPED`, `MOTION.STUCK_HOMING`, `MOTION.TARGET_NOT_REACHED`, `MOTION.TIMEOUT`, `PIPETTE.COMMAND_FAILED`, `TIP.LENGTH_UNKNOWN`, `TIP.NOT_ATTACHED`, `VALIDATION.*` |
| `POST /pipette/multidispense` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `BATCH.NOT_CO_EXECUTABLE`, `CAPACITY.EXCEEDED`, `DECK.NOT_CONFIGURED`, `INSTRUMENT.BUSY`, `LLD.DETECTION_FAILED`, `MOTION.DRIVE_NOT_RESPONDING`, `MOTION.HOME_REQUIRED`, `MOTION.SAFE_TRAVEL_TOO_LOW`, `MOTION.STALLED`, `MOTION.STO_ACTIVE`, `MOTION.STO_RECOVERY_REQUIRED`, `MOTION.STO_TRIPPED`, `MOTION.STUCK_HOMING`, `MOTION.TARGET_NOT_REACHED`, `MOTION.TIMEOUT`, `PIPETTE.COMMAND_FAILED`, `TIP.ALREADY_PRESENT`, `TIP.LENGTH_UNKNOWN`, `TIP.MISSING_AT_SOURCE`, `TIP.NOT_ATTACHED`, `TIP.NOT_COMPATIBLE`, `TIP.NOT_CONDUCTIVE`, `TIP.PICKUP_ACTUATION_FAILED`, `TIP.PICKUP_RETENTION_FAILED`, `TIP.SELECTION_FAILED`, `TIP.SOURCE_UNKNOWN`, `VALIDATION.*` |
| `POST /pipette/pickup_next_tip` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `BATCH.NOT_CO_EXECUTABLE`, `DECK.NOT_CONFIGURED`, `INSTRUMENT.BUSY`, `MOTION.DRIVE_NOT_RESPONDING`, `MOTION.HOME_REQUIRED`, `MOTION.SAFE_TRAVEL_TOO_LOW`, `MOTION.STALLED`, `MOTION.STO_ACTIVE`, `MOTION.STO_RECOVERY_REQUIRED`, `MOTION.STO_TRIPPED`, `MOTION.STUCK_HOMING`, `MOTION.TARGET_NOT_REACHED`, `MOTION.TIMEOUT`, `PIPETTE.COMMAND_FAILED`, `TIP.ALREADY_PRESENT`, `TIP.MISSING_AT_SOURCE`, `TIP.PICKUP_ACTUATION_FAILED`, `TIP.PICKUP_RETENTION_FAILED`, `TIP.SELECTION_FAILED`, `VALIDATION.*` |
| `POST /pipette/transfer` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `BATCH.NOT_CO_EXECUTABLE`, `CAPACITY.EXCEEDED`, `DECK.NOT_CONFIGURED`, `INSTRUMENT.BUSY`, `LLD.DETECTION_FAILED`, `MOTION.DRIVE_NOT_RESPONDING`, `MOTION.HOME_REQUIRED`, `MOTION.SAFE_TRAVEL_TOO_LOW`, `MOTION.STALLED`, `MOTION.STO_ACTIVE`, `MOTION.STO_RECOVERY_REQUIRED`, `MOTION.STO_TRIPPED`, `MOTION.STUCK_HOMING`, `MOTION.TARGET_NOT_REACHED`, `MOTION.TIMEOUT`, `PIPETTE.COMMAND_FAILED`, `TIP.ALREADY_PRESENT`, `TIP.LENGTH_UNKNOWN`, `TIP.MISSING_AT_SOURCE`, `TIP.NOT_ATTACHED`, `TIP.NOT_COMPATIBLE`, `TIP.NOT_CONDUCTIVE`, `TIP.PICKUP_ACTUATION_FAILED`, `TIP.PICKUP_RETENTION_FAILED`, `TIP.SELECTION_FAILED`, `TIP.SOURCE_UNKNOWN`, `VALIDATION.*` |
| `POST /probe/serial/close` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `INSTRUMENT.BUSY`, `SERIAL.BUSY`, `VALIDATION.*` |
| `POST /probe/serial/flush` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `INSTRUMENT.BUSY`, `SERIAL.BUSY`, `SERIAL.PORT_NOT_OPEN`, `VALIDATION.*` |
| `POST /probe/serial/open` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `INSTRUMENT.BUSY`, `SERIAL.BUSY`, `VALIDATION.*` |
| `POST /probe/serial/receive` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `INSTRUMENT.BUSY`, `SERIAL.BUSY`, `SERIAL.PORT_NOT_OPEN`, `SERIAL.TIMEOUT`, `VALIDATION.*` |
| `POST /probe/serial/send` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `INSTRUMENT.BUSY`, `SERIAL.BUSY`, `SERIAL.PORT_NOT_OPEN`, `VALIDATION.*` |
| `POST /probe/serial/transceive` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `INSTRUMENT.BUSY`, `SERIAL.BUSY`, `SERIAL.PORT_NOT_OPEN`, `SERIAL.TIMEOUT`, `VALIDATION.*` |
| `POST /protocols` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `VALIDATION.*` |
| `POST /protocols/{protocol_id}/runs` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `INSTRUMENT.BUSY`, `RESOURCE.NOT_FOUND`, `STORAGE.INSUFFICIENT`, `VALIDATION.*` |
| `POST /provision/connect` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `INSTRUMENT.BUSY`, `VALIDATION.*` |
| `POST /provision/ethernet` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `INSTRUMENT.BUSY`, `VALIDATION.*` |
| `POST /runs/{run_id}/abort` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `RESOURCE.NOT_FOUND`, `RESOURCE.WRONG_STATE`, `VALIDATION.*` |
| `POST /runs/{run_id}/interventions/{intervention_id}/resolve` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `MOTION.STO_ACTIVE`, `MOTION.STO_RECOVERY_REQUIRED`, `RESOURCE.NOT_FOUND`, `RESOURCE.WRONG_STATE`, `VALIDATION.*` |
| `POST /runs/{run_id}/pause` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `RESOURCE.NOT_FOUND`, `RESOURCE.WRONG_STATE`, `VALIDATION.*` |
| `POST /runs/{run_id}/resume` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `MOTION.STO_ACTIVE`, `MOTION.STO_RECOVERY_REQUIRED`, `RESOURCE.NOT_FOUND`, `RESOURCE.WRONG_STATE`, `VALIDATION.*` |
| `POST /script/run` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `INSTRUMENT.BUSY`, `STORAGE.INSUFFICIENT`, `VALIDATION.*` |
| `POST /script/{script_id}/abort` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `RESOURCE.NOT_FOUND`, `RESOURCE.WRONG_STATE`, `VALIDATION.*` |
| `POST /script/{script_id}/pause` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `RESOURCE.NOT_FOUND`, `RESOURCE.WRONG_STATE`, `VALIDATION.*` |
| `POST /script/{script_id}/resume` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `MOTION.STO_ACTIVE`, `MOTION.STO_RECOVERY_REQUIRED`, `RESOURCE.NOT_FOUND`, `RESOURCE.WRONG_STATE`, `VALIDATION.*` |
| `POST /system/factory-data/clear` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `INSTRUMENT.BUSY`, `RESOURCE.WRONG_STATE`, `UPDATE.REBOOT_NOT_SCHEDULED`, `VALIDATION.*` |
| `POST /system/lifecycle` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `IDENTITY.NOT_ASSIGNED`, `LIFECYCLE.TRANSITION_NOT_ALLOWED`, `RESOURCE.WRONG_STATE`, `VALIDATION.*` |
| `POST /system/metrics/reset` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `INSTRUMENT.BUSY`, `VALIDATION.*` |
| `POST /updates/offline/artifacts` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `REQUEST.BODY_TOO_LARGE`, `UPDATE.CHECKSUM_MISMATCH`, `UPDATE.IN_PROGRESS`, `UPDATE.NOT_READY`, `UPDATE.NOT_SUPPORTED`, `VALIDATION.*` |
| `POST /updates/offline/artifacts/{update_id}/install` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `INSTRUMENT.BUSY`, `RESOURCE.NOT_FOUND`, `UPDATE.INSTALL_NOT_STARTED`, `UPDATE.IN_PROGRESS`, `UPDATE.NOT_SUPPORTED`, `UPDATE.PENDING_FINALISATION`, `VALIDATION.*` |
| `POST /updates/offline/reboot` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `INSTRUMENT.BUSY`, `UPDATE.REBOOT_NOT_SCHEDULED`, `VALIDATION.*` |
| `PUT /calibration/pipette/lld/{mode}/tip-types/{tip_type}/channels/{channel_id}` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `INSTRUMENT.BUSY`, `VALIDATION.*` |
| `PUT /calibration/z-home-normalisation` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `CALIBRATION.Z_HOME_DELTA_OUT_OF_RANGE`, `DECK.NOT_CONFIGURED`, `INSTRUMENT.BUSY`, `VALIDATION.*` |
| `PUT /calibration/zones/{zone_id}` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `DECK.NOT_CONFIGURED`, `INSTRUMENT.BUSY`, `VALIDATION.*` |
| `PUT /liquid-classes/{liquid_class_id}` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `RESOURCE.NOT_FOUND`, `RESOURCE.WRONG_STATE`, `VALIDATION.*` |
| `PUT /probe/serial/config` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `INSTRUMENT.BUSY`, `SERIAL.BUSY`, `VALIDATION.*` |
| `PUT /protocols/{protocol_id}/versions/{version}` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `RESOURCE.ALREADY_EXISTS`, `RESOURCE.NOT_FOUND`, `VALIDATION.*` |
| `PUT /system/down-light` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `VALIDATION.*` |
| `PUT /system/identity/assignment` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `RESOURCE.WRONG_STATE`, `VALIDATION.*` |
| `PUT /system/time` | `ACCESS.KEY_NOT_RECOGNISED`, `ACCESS.KEY_REQUIRED`, `INSTRUMENT.BUSY`, `TIME.FAILED`, `TIME.NOT_SUPPORTED`, `VALIDATION.*` |

