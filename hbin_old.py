import os
import time

HELP = """
HBin- commands (every char = 1 byte, x = one hex digit 0-F)
  0     A = 0                 7     print A as number
  1 x   A = x                 8     print A as character
  2 x   A += x                9     A += B
  3 x   A -= x                A     B = A
  4 x   A *= x                B     A = B
  5 x   A //= x               C     swap A and B
  6 x   A = A*16 + x          D x   repeat x times ... (until E)
                              E     end of loop
                              F     starts a 2-digit command (below)

F commands (F is always followed by a digit):
  F0          stop the program
  F1 c x      if    (c = condition, x = a digit)
  F2 c x      elif  (only checked if nothing above it was true)
  F3          else  (runs if nothing above it was true)
  F4          end of the if

Conditions (c):
  0: A == x   1: A != x   2: A > x   3: A < x   4: A >= x   5: A <= x
  6: A == B   7: A != B   8: A > B   9: A < B   A: A >= B   B: A <= B
  (for 6-B the x is ignored but still needed, just write 0)

M commands (M is not hex; it is always followed by a digit 0-3):
  M0          read the next number from memory into A
  M1          write A to memory (the first M1 of a run starts the memory fresh)
  M2          stop writing (the next M1 starts a fresh memory again)
  M3          memory test: writes and reads 16 values, shows the results, keeps your memory
  Memory is the file memhbin.mbin next to this script: plain text, one hex number per
  line (48 is H), so other programs (C, C++, Python...) can write text or colors into it.
  Reading past the end gives 0, so text works well with a 0 at the end.
  Example:  14 68 M1 16 69 M1 M2   then   M0 8 M0 8   prints Hi

W commands (W is not hex; it is always followed by a hex digit):
  W1 - WF     wait 1 to 15 tenths of a second
  W0          wait as long as the number in A says (in tenths of a second)
  Press Ctrl+C (or the Stop button in HBin Studio) to stop a program that is waiting.

Debug: put  -DEBUG-  on a line above your program (or above an r line) to show the
  DEBUG lines for that run. Debug text always starts on a new line.
  Inside a .hbin file -DEBUG- does nothing.
  Type  debug  on its own to turn the DEBUG lines on or off for every run.

Files (type the command on the first line, then press Enter twice):
  r <full path>   run a .hbin file,   e.g.  r /Users/you/hi.hbin
  w <full path>   save the lines you type after it as a .hbin file
                  e.g.  w /Users/you/hi.hbin
                        14688166981A8
                  (a blank line ends the typing, so no blank lines inside)

First line  'bittype = expanded'  -> 64-bit (default is 16-bit)
Comments: a line that starts with --  is ignored.
Spaces/newlines are ignored. Finish typing a program with an empty line.
Errors show the line number in hex (example: line 00f4).

Example:
  -- prints Y if A is 5, otherwise N
  15
  F1 0 5
  0 65 69 8
  F3
  0 64 6E 8
  F4
"""

HEX = "0123456789ABCDEF"
ONE_ARG = set("123456D")
ALLOWED = HEX + "MW"
MAX_STEPS = 10_000_000

MEMORY_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "memhbin.mbin")
DEBUG = False       # on for one run with a -DEBUG- line, or for every run with the debug command
HEXDIGITS = "0123456789abcdefABCDEF"


AT_LINE_START = True    # is the cursor at the start of a line? (so debug text can start on a new line)


def show(text: str) -> None:
    """Program output: no newline is added, but we remember where the cursor is."""
    global AT_LINE_START
    print(text, end="", flush=True)
    if text:
        AT_LINE_START = text.endswith("\n")


def say(text: str = "") -> None:
    """A whole line of text."""
    global AT_LINE_START
    print(text)
    AT_LINE_START = True


def debug_line(text: str) -> None:
    """Debug text always starts on a new line."""
    if not AT_LINE_START:
        say()
    say(text)


class Memory:
    """The one memory: the file memhbin.mbin, one hex number per line, any length."""

    def __init__(self, path=None, quiet=False):
        self.path = path or MEMORY_FILE
        self.quiet = quiet
        self.values = None      # loaded the first time memory is used
        self.cursor = 0         # which number m0 reads next
        self.writing = False

    def note(self, text: str) -> None:
        if DEBUG and not self.quiet:
            debug_line(f"[memory] {text}")

    def load(self) -> None:
        self.values = []
        if not os.path.exists(self.path):
            return
        try:
            with open(self.path, "r", encoding="utf-8-sig") as f:
                text = f.read()
        except OSError as e:
            raise HBinError(f'could not read the memory file "{self.path}": {e.strerror}.')
        except UnicodeDecodeError:
            raise HBinError(f'the memory file "{self.path}" is not a plain text file.')
        for n, raw in enumerate(text.splitlines(), 1):
            s = raw.strip()
            if s == "" or s.startswith("--"):
                continue
            if not all(c in HEXDIGITS for c in s):
                raise HBinError(
                    f'the memory file has "{s}" on line {ln(n)}, which is not a hex number '
                    f"(one hex number per line)."
                )
            self.values.append(int(s, 16))

    def put(self, mode: str, text: str) -> None:
        try:
            with open(self.path, mode, encoding="utf-8") as f:
                f.write(text)
        except OSError as e:
            raise HBinError(f'could not write the memory file "{self.path}": {e.strerror}.')

    def read(self) -> int:
        """m0: the next number in memory (0 once it has run out)."""
        if self.values is None:
            self.load()
        if self.cursor < len(self.values):
            v = self.values[self.cursor]
            self.cursor += 1
            self.note(f"m0 read {v:X}")
        else:
            v = 0
            self.note("m0 read past the end, got 0")
        return v

    def write(self, v: int) -> None:
        """m1: add a number to memory. The first m1 of a run starts the memory fresh."""
        if not self.writing:
            self.values = []
            self.cursor = 0
            self.writing = True
            self.put("w", "")
            self.note("m1 started a fresh memory")
        self.put("a", f"{v:X}\n")
        self.values.append(v)
        self.note(f"m1 wrote {v:X}")

    def stop(self) -> None:
        """m2: stop writing (the next m1 starts a fresh memory again)."""
        self.writing = False
        self.note("m2 stopped writing")

    def test(self) -> None:
        """m3: write and read 16 values, show the results, then put your memory back."""
        say()
        say(f"memory test ({os.path.basename(self.path)}): write and read 16 times")
        backup = None
        if os.path.exists(self.path):
            try:
                with open(self.path, "rb") as f:
                    backup = f.read()
            except OSError as e:
                raise HBinError(f'could not read the memory file "{self.path}": {e.strerror}.')
        passed, on_disk = 0, False
        try:
            probe = Memory(self.path, quiet=True)
            expected = [i * 0x11 for i in range(16)]
            for i, want in enumerate(expected, 1):
                probe.write(want)
                got = probe.read()
                passed += got == want
                say(f"  {i:2}/16  wrote {want:02X}  read {got:02X}  {'ok' if got == want else 'FAILED'}")
            check = Memory(self.path, quiet=True)
            check.load()
            on_disk = check.values == expected
            say(f"  file check: {'all 16 values are in the file' if on_disk else 'FAILED, the file does not match'}")
        finally:
            try:
                if backup is None:
                    if os.path.exists(self.path):
                        os.remove(self.path)
                else:
                    with open(self.path, "wb") as f:
                        f.write(backup)
            except OSError as e:
                raise HBinError(f'could not put the memory file back: {e.strerror}.')
        say(f"memory test: {'PASSED' if passed == 16 and on_disk else 'FAILED'} ({passed}/16). Your memory was put back.")


class HBinError(Exception):
    """Holds one or more error messages."""

    def __init__(self, messages):
        if isinstance(messages, str):
            messages = [messages]
        self.messages = messages
        super().__init__("; ".join(messages))


class HBinStopped(HBinError):
    """The run was stopped from outside (the Stop button in HBin Studio)."""


WAIT_UNIT = 0.1         # seconds per wait unit (tenths of a second)
STOP_REQUESTED = False


def request_stop() -> None:
    """Ask a running program to stop (used by the Stop button in HBin Studio)."""
    global STOP_REQUESTED
    STOP_REQUESTED = True


def wait(units: int) -> None:
    """Wait units * WAIT_UNIT seconds, while watching for a stop request."""
    if DEBUG:
        debug_line(f"[wait] {units} x {WAIT_UNIT} s")
    end = time.monotonic() + units * WAIT_UNIT
    while True:
        if STOP_REQUESTED:
            raise HBinStopped("the run was stopped.")
        left = end - time.monotonic()
        if left <= 0:
            return
        time.sleep(min(left, 0.05))


def ln(n: int) -> str:
    """Line number as 4-digit hex, e.g. 244 -> 00f4."""
    return f"{n:04x}"


def opener(block) -> str:
    """Describes an open block for error messages."""
    if block["kind"] == "D":
        return f'the "D" from line {ln(block["line"])} (needs "E")'
    return f'the "F1" from line {ln(block["line"])} (needs "F4")'


def check(c: int, a: int, b: int, x: int) -> bool:
    """Evaluate an if/elif condition."""
    other = x if c < 6 else b
    op = c % 6
    if op == 0: return a == other
    if op == 1: return a != other
    if op == 2: return a > other
    if op == 3: return a < other
    if op == 4: return a >= other
    return a <= other


def run(source: str) -> None:
    global STOP_REQUESTED
    STOP_REQUESTED = False
    bits = 16
    chars = []      # (character, line number)
    errors = []
    seen_code = False

    # ---------- 1. Read characters ----------
    for n, raw in enumerate(source.splitlines(), 1):
        s = raw.strip()
        if s == "" or s.startswith("--") or s.lower() == "-debug-":      # blank line or comment
            continue

        if not seen_code:
            seen_code = True
            compact = s.replace(" ", "").lower()
            if compact == "bittype=expanded":
                bits = 64
                continue
            if compact.startswith("bittype"):
                errors.append(
                    f'at line {ln(n)}, unknown bittype setting "{s}" '
                    f'(only "bittype = expanded" exists).'
                )
                continue

        bad = []
        for ch in s:
            if ch.isspace():
                continue
            if ch.upper() in ALLOWED:
                chars.append((ch.upper(), n))
            else:
                bad.append(ch)

        if bad:
            shown = " + ".join(f'"{c}"' for c in bad)
            if len(bad) == 1:
                errors.append(f"at line {ln(n)}, a non-hex character {shown} was found.")
            else:
                errors.append(f"at line {ln(n)}, non-hex characters {shown} were found.")

    if errors:
        raise HBinError(errors)

    # ---------- 2. Split into tokens: (command, x, y, line) ----------
    tokens, i, total = [], 0, len(chars)
    while i < total:
        cmd, line = chars[i]
        if cmd in ONE_ARG:
            if i + 1 >= total:
                raise HBinError(
                    f'at line {ln(line)}, command "{cmd}" needs a hex digit '
                    f"after it, but the program ended."
                )
            if chars[i + 1][0] in ("M", "W"):
                raise HBinError(
                    f'at line {ln(line)}, command "{cmd}" needs a hex digit after it, '
                    f'but found "{chars[i + 1][0]}".'
                )
            tokens.append((cmd, int(chars[i + 1][0], 16), 0, line))
            i += 2
        elif cmd == "W":
            if i + 1 >= total:
                raise HBinError(
                    f'at line {ln(line)}, "W" needs a hex digit after it '
                    f"(W0 waits as long as A says, W1 to WF wait 1 to 15 tenths of a second), "
                    f"but the program ended."
                )
            arg = chars[i + 1][0]
            if arg in ("M", "W"):
                raise HBinError(f'at line {ln(line)}, "W" needs a hex digit after it, but found "{arg}".')
            tokens.append(("WAIT", int(arg, 16), 0, line))
            i += 2
        elif cmd == "M":
            if i + 1 >= total:
                raise HBinError(
                    f'at line {ln(line)}, "M" needs a digit after it '
                    f"(M0 read, M1 write, M2 stop writing, M3 test), but the program ended."
                )
            sub = chars[i + 1][0]
            if sub not in "0123":
                raise HBinError(
                    f'at line {ln(line)}, "M{sub}" is not a memory command '
                    f"(M0 read, M1 write, M2 stop writing, M3 test)."
                )
            tokens.append(("MEM", int(sub), 0, line))
            i += 2
        elif cmd == "F":
            if i + 1 >= total:
                raise HBinError(
                    f'at line {ln(line)}, "F" needs a digit after it '
                    f"(F0 stop, F1 if, F2 elif, F3 else, F4 end-if), but the program ended."
                )
            sub = chars[i + 1][0]
            if sub == "0":
                tokens.append(("STOP", 0, 0, line))
                i += 2
            elif sub in "12":
                if i + 3 >= total:
                    raise HBinError(
                        f'at line {ln(line)}, "F{sub}" needs two digits after it '
                        f"(condition and value), but the program ended."
                    )
                letters = [ch for ch in (chars[i + 2][0], chars[i + 3][0]) if ch in ("M", "W")]
                if letters:
                    raise HBinError(
                        f'at line {ln(line)}, "F{sub}" needs two hex digits after it, but found "{letters[0]}".'
                    )
                c = int(chars[i + 2][0], 16)
                x = int(chars[i + 3][0], 16)
                if c > 0xB:
                    raise HBinError(
                        f'at line {ln(line)}, "F{sub}" has the condition "{chars[i + 2][0]}", '
                        f"but conditions only go from 0 to B."
                    )
                tokens.append(("IF" if sub == "1" else "ELIF", c, x, line))
                i += 4
            elif sub == "3":
                tokens.append(("ELSE", 0, 0, line))
                i += 2
            elif sub == "4":
                tokens.append(("ENDIF", 0, 0, line))
                i += 2
            else:
                raise HBinError(
                    f'at line {ln(line)}, "F{sub}" is not a command '
                    f"(only F0, F1, F2, F3 and F4 exist)."
                )
        else:
            tokens.append((cmd, 0, 0, line))
            i += 1

    # ---------- 3. Match blocks (D...E and F1...F2...F3...F4) ----------
    partner = {}   # D <-> E
    nxt = {}       # IF/ELIF/ELSE -> next branch (or the F4)
    endof = {}     # IF/ELIF/ELSE -> the F4
    stack = []

    for idx, (cmd, _, _, line) in enumerate(tokens):
        if cmd == "D":
            stack.append({"kind": "D", "idx": idx, "line": line})

        elif cmd == "IF":
            stack.append({"kind": "IF", "line": line, "branches": [idx], "else": False})

        elif cmd in ("ELIF", "ELSE"):
            name = "F2" if cmd == "ELIF" else "F3"
            if not stack:
                raise HBinError(f'at line {ln(line)}, "{name}" has no matching "F1" before it.')
            top = stack[-1]
            if top["kind"] != "IF":
                raise HBinError(
                    f'at line {ln(line)}, "{name}" found, but the innermost open block is {opener(top)}.'
                )
            if top["else"]:
                raise HBinError(f'at line {ln(line)}, "{name}" cannot come after "F3" (else) in the same if.')
            top["branches"].append(idx)
            if cmd == "ELSE":
                top["else"] = True

        elif cmd == "ENDIF":
            if not stack:
                raise HBinError(f'at line {ln(line)}, "F4" has no matching "F1" before it.')
            top = stack[-1]
            if top["kind"] != "IF":
                raise HBinError(
                    f'at line {ln(line)}, "F4" found, but the innermost open block is {opener(top)}.'
                )
            branches = top["branches"]
            for k, br in enumerate(branches):
                nxt[br] = branches[k + 1] if k + 1 < len(branches) else idx
                endof[br] = idx
            stack.pop()

        elif cmd == "E":
            if not stack:
                raise HBinError(f'at line {ln(line)}, "E" has no matching "D" before it.')
            top = stack[-1]
            if top["kind"] != "D":
                raise HBinError(
                    f'at line {ln(line)}, "E" found, but the innermost open block is {opener(top)}.'
                )
            partner[top["idx"]] = idx
            partner[idx] = top["idx"]
            stack.pop()

    if stack:
        raise HBinError([f"at line {ln(b['line'])}, {opener(b)} was never closed." for b in stack])

    # ---------- 4. Run ----------
    mask = (1 << bits) - 1
    mem = Memory()
    a = b = pc = steps = 0
    loops = []          # [start_index, remaining]
    arrived = False     # True if we got to this token by jumping from a false branch

    while pc < len(tokens):
        steps += 1
        if STOP_REQUESTED:
            raise HBinStopped("the run was stopped.")
        cmd, x, y, line = tokens[pc]
        came_by_jump = arrived
        arrived = False

        if steps > MAX_STEPS:
            raise HBinError(
                f"at line {ln(line)}, too many steps ({MAX_STEPS:,}); "
                f"the program was stopped (infinite loop?)."
            )

        if cmd == "0": a = 0
        elif cmd == "1": a = x
        elif cmd == "2": a = (a + x) & mask
        elif cmd == "3": a = (a - x) & mask
        elif cmd == "4": a = (a * x) & mask
        elif cmd == "5":
            if x == 0:
                raise HBinError(f'at line {ln(line)}, command "5" tried to divide A ({a}) by 0.')
            a //= x
        elif cmd == "6": a = (a * 16 + x) & mask
        elif cmd == "7": show(str(a))
        elif cmd == "8": show(chr(a) if a < 0x110000 else "?")
        elif cmd == "9": a = (a + b) & mask
        elif cmd == "A": b = a
        elif cmd == "B": a = b
        elif cmd == "C": a, b = b, a
        elif cmd == "WAIT":
            wait(x if x != 0 else a)
        elif cmd == "MEM":
            try:
                if x == 0: a = mem.read() & mask
                elif x == 1: mem.write(a)
                elif x == 2: mem.stop()
                else: mem.test()
            except HBinError as e:
                raise HBinError([f'at line {ln(line)}, "M{x}": {msg}' for msg in e.messages])
        elif cmd == "D":
            if x == 0:
                pc = partner[pc]  # skip the loop entirely
            else:
                loops.append([pc, x])
        elif cmd == "E":
            loops[-1][1] -= 1
            if loops[-1][1] > 0:
                pc = loops[-1][0]
            else:
                loops.pop()
        elif cmd == "IF":
            if not check(x, a, b, y):
                pc = nxt[pc]        # go to the next elif / else / end
                arrived = True
                continue
        elif cmd == "ELIF":
            if came_by_jump:
                if not check(x, a, b, y):
                    pc = nxt[pc]
                    arrived = True
                    continue
            else:                   # the branch above already ran
                pc = endof[pc]
                continue
        elif cmd == "ELSE":
            if not came_by_jump:    # the branch above already ran
                pc = endof[pc]
                continue
        elif cmd == "ENDIF":
            pass
        elif cmd == "STOP":
            break
        pc += 1
    say()


# ---------- Files ----------

def clean_path(raw: str) -> str:
    path = raw.strip().strip('"').strip("'")   # allow pasted "quoted" paths
    return path.replace("\\ ", " ")            # macOS Terminal escapes spaces as "\ "


def check_path(path: str, cmd: str) -> None:
    """Checks shared by r and w: full path and .hbin extension."""
    if not path:
        raise HBinError(f'"{cmd}" needs a full file path, example: {cmd} /Users/you/hi.hbin')
    if not os.path.isabs(path):
        raise HBinError(f'"{cmd}" needs the full path, but "{path}" is not one.')
    if not path.lower().endswith(".hbin"):
        raise HBinError(f'"{cmd}" only works with .hbin files, but "{os.path.basename(path)}" is not one.')


def read_file(raw_path: str) -> str:
    path = clean_path(raw_path)
    check_path(path, "r")
    if not os.path.exists(path):
        raise HBinError(f'file "{path}" was not found.')
    if not os.path.isfile(path):
        raise HBinError(f'"{path}" is a folder, not a file.')
    try:
        with open(path, "r", encoding="utf-8-sig") as f:   # utf-8-sig skips hidden BOM
            text = f.read()
    except OSError as e:
        raise HBinError(f'could not read "{path}": {e.strerror}.')
    except UnicodeDecodeError:
        raise HBinError(f'"{os.path.basename(path)}" is not a plain text file.')

    if text.lstrip().startswith("{\\rtf"):
        raise HBinError(
            f'"{os.path.basename(path)}" is a rich text (RTF) file, not plain text. '
            f"In TextEdit use Format > Make Plain Text (Shift+Cmd+T), then save it again."
        )
    return text


def write_file(raw_path: str, lines) -> None:
    path = clean_path(raw_path)
    check_path(path, "w")
    program = "\n".join(lines)
    if not program.strip():
        raise HBinError('nothing to save. Type the program on the lines after the "w" line.')
    if os.path.isdir(path):
        raise HBinError(f'"{path}" is a folder, not a file.')
    folder = os.path.dirname(path)
    if not os.path.isdir(folder):
        raise HBinError(f'the folder "{folder}" does not exist.')
    if os.path.exists(path):
        answer = input(f'"{path}" already exists. Overwrite? (y/n) ').strip().lower()
        if answer != "y":
            print("Not saved.")
            return
    try:
        with open(path, "w", encoding="utf-8") as f:
            f.write(program + "\n")
    except OSError as e:
        raise HBinError(f'could not write "{path}": {e.strerror}.')
    print(f'Saved {len(lines)} line(s) to "{path}".')


# ---------- Main ----------

def is_write_command(line: str) -> bool:
    """'w <path>' saves a file. A program line like 'W 5' is a wait command, so the rest must look like a path."""
    s = line.strip()
    if len(s) < 2 or s[0].lower() != "w" or not s[1].isspace():
        return False
    rest = s[1:].strip().strip('"').strip("'")
    return "/" in rest or "\\" in rest or rest.lower().endswith(".hbin")


def split_debug(lines):
    """Pull the -DEBUG- marker lines out of what was typed.
    Lines after a w command are kept exactly as typed (they are going into a file)."""
    kept, found, saving = [], False, False
    for line in lines:
        if line.strip().lower() == "-debug-" and not saving:
            found = True
            continue
        kept.append(line)
        if len(kept) == 1:
            saving = is_write_command(line)
    return kept, found


def main() -> None:
    global DEBUG, AT_LINE_START
    print("HBin-  |  type 'help' or 'quit'")
    while True:
        print("\n> (empty line to run)")
        AT_LINE_START = True
        lines = []
        while True:
            line = input()
            if line == "":
                break
            lines.append(line)

        lines, marker = split_debug(lines)
        if not lines:
            if marker:
                print("-DEBUG- needs a program (or an r line) under it.")
            continue

        text = "\n".join(lines).strip().lower()
        if text == "quit":
            break
        if text == "help":
            print(HELP)
            continue
        if text == "debug":
            DEBUG = not DEBUG
            print(f"Debug is now {'ON' if DEBUG else 'OFF'}.")
            continue

        saved = DEBUG
        if marker:
            DEBUG = True
        try:
            first = lines[0].strip()
            low = first.lower()
            if is_write_command(first):
                write_file(first[1:], lines[1:])
                continue
            if low == "r" or low.startswith("r "):
                source = read_file(first[1:])
            else:
                source = "\n".join(lines)
            if DEBUG:
                debug_line("DEBUG: " + repr(source))
            run(source)
        except KeyboardInterrupt:
            print("\nStopped.")
        except HBinError as e:
            print()
            for msg in e.messages:
                print(f"Error: {msg}")
        except Exception as e:
            print(f"\nError: {e}")
        finally:
            DEBUG = saved


if __name__ == "__main__":
    main()
