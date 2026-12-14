#!/usr/bin/env python3
"""Run i.prep 2 protocol scripts on an instrument, dry or for real.

Standard library only, Python 3.9 or later. Point it at an instrument with
--host or the IPREP_HOST environment variable (a hostname, host:port or URL;
the port defaults to 11011). If the instrument is locked, give the access key
paired with it with --key or the IPREP_KEY environment variable.

    iprep.py info                         versions, channels, liquid classes, readiness
    iprep.py deck                         what is assigned to each deck zone
    iprep.py dry-run --script protocol.py [options]
    iprep.py real-run --script protocol.py --confirm [--full-racks] [options]
    iprep.py status RUN_ID                a run's record
    iprep.py logs RUN_ID                  a run's log
    iprep.py pause | resume | abort RUN_ID

dry-run and real-run store the script as a protocol, as a new version of the
protocol with the same name if there is one, start a run of it, wait for the
run to finish, and print the run log and the outcome. They exit 0 only when
the run completed.

A dry run executes the script in full against the deck as it is set up, and
nothing moves, no tip is picked up and no liquid is handled. A real run moves
the instrument and handles liquid, so real-run refuses to start without
--confirm: pass it only once the person at the instrument has agreed to this
run, with the deck set up as the script expects. Assigning a tip rack
declares it full, so real-run also refuses to assign one over a rack with used
positions until --full-racks says a full rack is in its place.

Options for both:

    --protocol FILE      a whole protocol (labware, parameters, commands);
                         --script replaces its run_script commands
    --labware ZONE=ID    assign labware to a zone before the script runs. ID is
                         a definition from https://labware.veonscientific.com,
                         fetched by its id, or a path to a definition's .json
    --param NAME=VALUE   a parameter value; JSON where it parses, else a string.
                         One the protocol does not declare is declared, typed
                         from its value

Without --protocol or --labware, the script runs against whatever is on the
deck already.
"""

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

API = "/api/v1"
LABWARE_LIBRARY = "https://labware.veonscientific.com"
TERMINAL = {"completed", "failed", "aborted"}


class Instrument:
    def __init__(self, host: str, key: str = None):
        self.key = key
        parts = urllib.parse.urlsplit(host if "://" in host else f"http://{host}")
        hostname = f"[{parts.hostname}]" if ":" in (parts.hostname or "") else parts.hostname
        self.base = f"{parts.scheme}://{hostname}:{parts.port or 11011}"

    def call(self, method: str, path: str, body=None):
        """(HTTP status, parsed envelope). Status 0 means no answer."""
        data = json.dumps(body).encode() if body is not None else None
        request = urllib.request.Request(f"{self.base}{API}{path}", data=data, method=method)
        if data is not None:
            request.add_header("Content-Type", "application/json")
        if self.key:
            request.add_header("Authorization", f"Bearer {self.key}")
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return response.status, json.loads(response.read() or b"null")
        except urllib.error.HTTPError as e:
            try:
                return e.code, json.loads(e.read() or b"null")
            except ValueError:
                return e.code, None
        except (urllib.error.URLError, OSError) as e:
            raise SystemExit(f"no answer from {self.base}: {e}")

    def data(self, method: str, path: str, body=None):
        """The envelope's `data`, or exit with the instrument's error."""
        status, envelope = self.call(method, path, body)
        if (
            200 <= status < 300
            and isinstance(envelope, dict)
            and envelope.get("status") == "success"
        ):
            return envelope.get("data")
        raise SystemExit(f"{method} {path} failed (HTTP {status}):\n{_pretty(envelope)}")


def _pretty(value) -> str:
    return json.dumps(value, indent=2, sort_keys=True)


def _value(text: str):
    """A --param value: JSON when it parses (numbers, true, lists), else a string."""
    try:
        return json.loads(text)
    except ValueError:
        return text


def _type_of(value) -> str:
    """The protocol parameter type a --param value declares."""
    for kind, name in (
        (bool, "bool"),
        (int, "int"),
        (float, "float"),
        (list, "list"),
        (dict, "dict"),
    ):
        if isinstance(value, kind):
            return name
    return "str"


def info(inst: Instrument) -> int:
    system = inst.data("GET", "/system/info")
    capabilities = inst.data("GET", "/system/capabilities")
    readiness = inst.data("GET", "/system/readiness")
    print(_pretty({"info": system, "capabilities": capabilities, "readiness": readiness}))
    return 0


def deck(inst: Instrument) -> int:
    print(_pretty(inst.data("GET", "/deck/state")))
    return 0


def _wait_until_ready(inst: Instrument, timeout: float = 90.0) -> None:
    """Wait out start-up; refuse to queue behind anything else."""
    deadline = time.monotonic() + timeout
    while True:
        readiness = inst.data("GET", "/system/readiness")
        startup = readiness.get("startup") or {}
        if startup.get("complete"):
            if not startup.get("ok", True):
                print(f"warning: start-up reported problems: {_pretty(startup)}", file=sys.stderr)
            if readiness.get("busy"):
                raise SystemExit(
                    f"the instrument is busy (owner: {readiness.get('owner')}); "
                    "try again once it is free"
                )
            return
        if time.monotonic() > deadline:
            raise SystemExit("the instrument has not finished starting up")
        time.sleep(2)


def _read(path: str, what: str) -> str:
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except OSError as e:
        raise SystemExit(f"cannot read the {what} {path!r}: {e.strerror}")


def _json(path: str, what: str) -> dict:
    try:
        return json.loads(_read(path, what))
    except ValueError as e:
        raise SystemExit(f"the {what} {path!r} is not valid JSON: {e}")


def _definition(source: str) -> dict:
    """A labware definition from a .json file, or from the library by its id."""
    if source.endswith(".json") or os.path.exists(source):
        return _json(source, "labware definition")
    url = f"{LABWARE_LIBRARY}/download/{urllib.parse.quote(source)}"
    try:
        with urllib.request.urlopen(url, timeout=30) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as e:
        raise SystemExit(f"no labware {source!r} in the library ({url}: HTTP {e.code})")
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise SystemExit(f"could not fetch labware {source!r} from {url}: {e}")


def _assignments(items: list) -> tuple[dict, list]:
    """(labware definitions keyed by id, assign_labware commands) for --labware."""
    labware, commands = {}, []
    for item in items:
        if "=" not in item:
            raise SystemExit(f"--labware wants ZONE=ID, not {item!r}")
        zone, source = item.split("=", 1)
        definition = _definition(source)
        key = definition.get("labwareId") or os.path.splitext(os.path.basename(source))[0]
        labware[key] = definition
        commands.append(
            {
                "uuid": f"assign-{zone}",
                "commandType": "assign_labware",
                "data": {"zone": zone, "labware": key},
            }
        )
    return labware, commands


def _protocol(args) -> dict:
    script = _read(args.script, "script")
    step = {"uuid": "script", "commandType": "run_script", "data": {"script": script}}

    if args.protocol:
        protocol = _json(args.protocol, "protocol")
        commands = protocol.get("commands", [])
        first = next(
            (i for i, c in enumerate(commands) if _command_type(c) == "run_script"),
            len(commands),
        )
        kept = [c for c in commands if _command_type(c) != "run_script"]
        protocol["commands"] = kept[:first] + [step] + kept[first:]
    else:
        protocol = {"metadata": {}, "commands": [step]}

    if args.labware:
        labware, assigns = _assignments(args.labware)
        protocol.setdefault("labware", {}).update(labware)
        at = protocol["commands"].index(step)
        protocol["commands"][at:at] = assigns

    metadata = protocol.setdefault("metadata", {})
    metadata["name"] = args.name or metadata.get("name") or os.path.basename(args.script)
    return protocol


def _store(inst: Instrument, protocol: dict) -> tuple[str, str]:
    """Store as a new version of the same-named protocol, or as a new protocol.

    Returns the protocol id and the version stored, so the run is of that one.
    """
    name = protocol["metadata"]["name"]
    listed = inst.data("GET", "/protocols") or {}
    existing = next((p for p in listed.get("items", []) if p.get("name") == name), None)
    if existing:
        stored = inst.data("PUT", f"/protocols/{existing['protocolId']}/versions/auto", protocol)
        return existing["protocolId"], stored["version"]
    stored = inst.data("POST", "/protocols", protocol)
    return stored["protocolId"], stored["version"]


def _logs(inst: Instrument, run_id: str) -> list:
    entries, offset = [], 0
    while True:
        page = inst.data("GET", f"/runs/{run_id}/logs?limit=1000&offset={offset}")
        entries += page.get("logs", [])
        offset += len(page.get("logs", []))
        if not page.get("logs") or offset >= page.get("total", 0):
            return entries


def _print_logs(entries: list) -> None:
    for entry in entries:
        tag = f" [{entry['tag']}]" if entry.get("tag") else ""
        print(
            f"{entry.get('timestamp', '')} {entry.get('level', '').upper():7}{tag} {entry.get('message', '')}"
        )


def _readiness_note(readiness: dict) -> str:
    """What a real run will start from, for the person who confirmed it."""
    notes = []
    if readiness.get("tips_attached"):
        notes.append(f"tips already on channels {readiness['tips_attached']}")
    if readiness.get("axes_needing_home"):
        notes.append(f"axes needing a home: {readiness['axes_needing_home']}")
    if readiness.get("channels_unreachable"):
        notes.append(f"channels not answering: {readiness['channels_unreachable']}")
    return "; ".join(notes)


def _command_type(command: dict) -> str:
    """A command's type; the API takes either spelling of the key."""
    return command.get("commandType") or command.get("command_type") or ""


def _used_rack_note(inst: Instrument, protocol: dict) -> str:
    """Zones where this run would declare used tip positions full again.

    A position counts when the rack on the deck has it used and the tip rack
    being assigned does not say so itself.
    """
    labware = protocol.get("labware") or {}
    incoming = {}
    for command in protocol.get("commands", []):
        data = command.get("data") or {}
        definition = labware.get(data.get("labware")) or {}
        if (
            _command_type(command) == "assign_labware"
            and (definition.get("metadata") or {}).get("type") == "tips"
            and data.get("zone")
        ):
            incoming[data["zone"]] = definition.get("components") or {}
    if not incoming:
        return ""
    state = inst.data("GET", "/deck/state") or {}
    notes = []
    for zone in sorted(incoming):
        on_deck = (state.get(zone) or {}).get("components") or {}
        used = sum(
            1
            for position, component in on_deck.items()
            if (component or {}).get("consumed")
            and not (incoming[zone].get(position) or {}).get("consumed")
        )
        if used:
            notes.append(f"{zone} ({used} used positions)")
    return ", ".join(notes)


def start_run(inst: Instrument, args, dry: bool) -> int:
    protocol = _protocol(args)
    parameters = {}
    for item in args.param or []:
        if "=" not in item:
            raise SystemExit(f"--param wants name=value, not {item!r}")
        key, text = item.split("=", 1)
        parameters[key] = _value(text)

    # A run may only supply parameters its protocol declares. Declare any the
    # protocol does not, typed from the value given, so --param works alone.
    declared = protocol.setdefault("parameters", {})
    for key, value in parameters.items():
        if key not in declared:
            declared[key] = {"type": _type_of(value)}

    _wait_until_ready(inst)
    if not dry:
        note = _readiness_note(inst.data("GET", "/system/readiness"))
        if note:
            print(f"starting from: {note}", file=sys.stderr)
        used = "" if args.full_racks else _used_rack_note(inst, protocol)
        if used:
            print(
                f"not started: this run assigns a tip rack to {used}, which declares it "
                "full, so tips would be taken from its used positions again. Put a full "
                "rack there and add --full-racks, or leave that zone's --labware out to "
                "carry on from the tips that are left.",
                file=sys.stderr,
            )
            return 2
    protocol_id, version = _store(inst, protocol)
    started = inst.data(
        "POST",
        f"/protocols/{protocol_id}/runs",
        {"version": version, "parameters": parameters, "dryRun": dry},
    )
    run_id = started["runId"]
    kind = "dry run" if dry else "REAL RUN"
    print(f"{kind} {run_id} of protocol {protocol_id}", file=sys.stderr)

    deadline = time.monotonic() + args.timeout
    while True:
        record = inst.data("GET", f"/runs/{run_id}")
        if record.get("terminal") or record.get("status") in TERMINAL:
            break
        if record.get("status") == "waiting_for_intervention":
            print(
                "the script is waiting for an operator decision:\n"
                f"{_pretty(record.get('currentIntervention'))}\n"
                f"resolve it at the instrument, or stop the run with: iprep.py abort {run_id}",
                file=sys.stderr,
            )
            return 2
        if time.monotonic() > deadline:
            print(
                f"still {record.get('status')} after {args.timeout:.0f} s; "
                f"check it with: iprep.py status {run_id}",
                file=sys.stderr,
            )
            return 2
        time.sleep(1)

    _print_logs(_logs(inst, run_id))
    print(f"\nstatus: {record['status']}")
    if record.get("error"):
        print(f"error:\n{_pretty(record['error'])}")
    return 0 if record["status"] == "completed" else 1


#: How long a pause or abort waits for the run to come to rest. The step under
#: way finishes first, and a long move can take tens of seconds.
SETTLE_TIMEOUT_S = 120


def control(inst: Instrument, action: str, run_id: str) -> int:
    """Pause, resume or abort. Each takes effect at the run's next step.

    The run answers `pausing` or `aborting` while the step under way finishes,
    so a pause waits for `paused` and an abort for a terminal status: only then
    has the instrument stopped.
    """
    record = inst.data("POST", f"/runs/{run_id}/{action}")
    print(_pretty(record))
    if action == "resume":
        return 0

    def settled(rec):
        if rec.get("terminal") or rec.get("status") in TERMINAL:
            return True
        return action == "pause" and rec.get("status") == "paused"

    deadline = time.monotonic() + SETTLE_TIMEOUT_S
    while not settled(record):
        if time.monotonic() > deadline:
            print(
                f"still {record.get('status')} after {SETTLE_TIMEOUT_S} s: the step under way "
                f"has not finished. Check it with: iprep.py status {run_id}",
                file=sys.stderr,
            )
            return 2
        time.sleep(0.5)
        record = inst.data("GET", f"/runs/{run_id}")

    print(f"now {record['status']}: the instrument has stopped", file=sys.stderr)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--host", default=os.environ.get("IPREP_HOST"))
    parser.add_argument(
        "--key",
        default=os.environ.get("IPREP_KEY"),
        help="the access key paired with a locked instrument (default: $IPREP_KEY)",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("info")
    commands.add_parser("deck")
    for name in ("dry-run", "real-run"):
        run = commands.add_parser(name)
        run.add_argument("--script", required=True, help="the protocol script, a .py file")
        run.add_argument("--protocol", help="a protocol JSON file to run the script within")
        run.add_argument("--labware", action="append", metavar="ZONE=ID")
        run.add_argument("--name", help="protocol name; defaults to the protocol's or the file's")
        run.add_argument("--param", action="append", metavar="NAME=VALUE")
        run.add_argument("--timeout", type=float, default=1800, help="seconds to wait")
    commands.choices["real-run"].add_argument(
        "--confirm",
        action="store_true",
        required=True,
        help="the person at the instrument has agreed to this run",
    )
    commands.choices["real-run"].add_argument(
        "--full-racks",
        action="store_true",
        help="every tip rack this run assigns has been replaced with a full one",
    )
    for name in ("status", "logs", "pause", "resume", "abort"):
        commands.add_parser(name).add_argument("run_id")
    args = parser.parse_args()

    if not args.host:
        parser.error("give the instrument with --host or IPREP_HOST")
    inst = Instrument(args.host, args.key)

    if args.command == "info":
        return info(inst)
    if args.command == "deck":
        return deck(inst)
    if args.command in ("dry-run", "real-run"):
        return start_run(inst, args, dry=args.command == "dry-run")
    if args.command == "status":
        print(_pretty(inst.data("GET", f"/runs/{args.run_id}")))
        return 0
    if args.command == "logs":
        _print_logs(_logs(inst, args.run_id))
        return 0
    return control(inst, args.command, args.run_id)


if __name__ == "__main__":
    sys.exit(main())
